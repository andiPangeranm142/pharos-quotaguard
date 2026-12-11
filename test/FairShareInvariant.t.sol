// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {FairSharePolicy} from "../src/FairSharePolicy.sol";
import {Counter} from "../src/Counter.sol";
import {ISponsor} from "../src/ISponsor.sol";
import {MockSponsorRegistry} from "./QuotaPolicy.t.sol";

/// @notice Stateful campaign over FairSharePolicy: six senders with real
///         signed vouchers fight over a campaign that admits four, in any
///         order the fuzzer likes, with forged vouchers mixed in. After
///         every single step the promises are checked again: no floor
///         above its promise, no surplus above its cap, no fifth sender,
///         total reservation inside the published commitment, preview and
///         willPay in agreement, and the no-starvation property itself,
///         that an enrolled sender's remaining floor depends only on what
///         that sender personally spent.
contract FairShareHandler is Test {
    FairSharePolicy public policy;
    Counter public counter;
    uint256 public campaignId;
    uint256 internal signerKey;
    address[] public senders;

    uint256 public ghostReserved;
    uint256 public ghostApprovals;
    uint256 public ghostDeclines;
    mapping(address => uint256) public ghostFloorSpent;
    mapping(address => uint256) public ghostSurplusSpent;
    mapping(address => bool) public ghostEnrolled;

    constructor(FairSharePolicy policy_, Counter counter_, uint256 campaignId_, uint256 signerKey_) {
        policy = policy_;
        counter = counter_;
        campaignId = campaignId_;
        signerKey = signerKey_;
        for (uint256 i = 0; i < 6; i++) {
            senders.push(address(uint160(uint256(keccak256(abi.encode("fairshare sender", i))))));
        }
    }

    function senderCount() external view returns (uint256) {
        return senders.length;
    }

    function _payerData(address sender, uint256 key) internal view returns (bytes memory) {
        bytes32 digest = policy.voucherDigest(
            campaignId, sender, address(counter), Counter.ping.selector, 1, 1, 1, 300_000, 10 gwei
        );
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, digest);
        return abi.encode(
            campaignId, sender, address(counter), Counter.ping.selector, uint256(1), uint256(1), uint256(1),
            uint256(300_000), uint256(10 gwei), uint256(r), uint256(s), uint256(v)
        );
    }

    function _ctx(address sender, uint256 cost, bytes memory payerData)
        internal
        view
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: address(counter), value: 0, data: abi.encodeCall(Counter.ping, ())});
        ctx = ISponsor.PaymentContext(688689, sender, 1, uint64(cost), 1, 0, calls, payerData);
    }

    function spend(uint256 who, uint256 cost) public {
        address sender = senders[who % senders.length];
        cost = bound(cost, 1, 300_000);
        ISponsor.PaymentContext memory ctx = _ctx(sender, cost, _payerData(sender, signerKey));
        vm.prank(sender);
        (bool ok,, uint256 upfront, uint256 fromFloor, uint256 fromSurplus,,,,,) = policy.preview(ctx);
        vm.prank(sender);
        bool paid = policy.willPay(ctx);
        assertEq(paid, ok, "preview and willPay disagreed mid-campaign");
        if (paid) {
            assertEq(fromFloor + fromSurplus, upfront);
            ghostReserved += upfront;
            ghostFloorSpent[sender] += fromFloor;
            ghostSurplusSpent[sender] += fromSurplus;
            ghostEnrolled[sender] = true;
            ghostApprovals++;
        } else {
            ghostDeclines++;
        }
    }

    function spendForged(uint256 who, uint256 cost) public {
        address sender = senders[who % senders.length];
        cost = bound(cost, 1, 300_000);
        ISponsor.PaymentContext memory ctx = _ctx(sender, cost, _payerData(sender, 0xBAD));
        vm.prank(sender);
        assertFalse(policy.willPay(ctx), "a forged voucher paid");
        ghostDeclines++;
    }

    function spendSomeoneElses(uint256 who, uint256 whose, uint256 cost) public {
        address sender = senders[who % senders.length];
        address victim = senders[whose % senders.length];
        if (sender == victim) return;
        cost = bound(cost, 1, 300_000);
        ISponsor.PaymentContext memory ctx = _ctx(sender, cost, _payerData(victim, signerKey));
        vm.prank(sender);
        assertFalse(policy.willPay(ctx), "another sender's voucher paid");
        ghostDeclines++;
    }
}

contract FairShareInvariantTest is Test {
    uint256 internal constant FLOOR = 100_000;
    uint256 internal constant BUCKET = 80_000;
    uint256 internal constant SURPLUS_SENDER = 40_000;
    uint256 internal constant MAX_SENDERS = 4;

    FairSharePolicy internal policy;
    FairShareHandler internal handler;
    uint256 internal campaignId;

    function setUp() public {
        MockSponsorRegistry registry = new MockSponsorRegistry();
        Counter counter = new Counter();
        policy = new FairSharePolicy(address(registry), 688689, 300_000, 1 ether);
        campaignId = policy.createCampaign(vm.addr(0xBACC), FLOOR, BUCKET, SURPLUS_SENDER, MAX_SENDERS, 1_000, 16);
        policy.setPaused(false);
        handler = new FairShareHandler(policy, counter, campaignId, 0xBACC);
        targetContract(address(handler));
    }

    function invariant_PromisesHoldAfterEveryStep() public view {
        (,,,,,,,, uint256 enrolled,,) = policy.campaigns(campaignId);
        assertLe(enrolled, MAX_SENDERS, "campaign admitted too many senders");
        (,, uint256 total) = policy.campaignCommitment(campaignId);
        assertLe(handler.ghostReserved(), total, "reservation escaped the published commitment");

        uint256 enrolledSeen;
        for (uint256 i = 0; i < handler.senderCount(); i++) {
            address sender = handler.senders(i);
            (, bool isEnrolled, uint256 floorSpent, uint256 floorLeft, uint256 surplusSpent,,,
                uint256 bucketLeft) = policy.usageOf(campaignId, sender);
            assertLe(floorSpent, FLOOR);
            assertLe(surplusSpent, SURPLUS_SENDER);
            assertLe(BUCKET - bucketLeft, BUCKET);
            assertEq(floorSpent, handler.ghostFloorSpent(sender));
            assertEq(surplusSpent, handler.ghostSurplusSpent(sender));
            if (isEnrolled) {
                enrolledSeen++;
                // No-starvation, as an equation: what is left of this
                // sender's floor is a function of this sender alone.
                assertEq(floorLeft, FLOOR - handler.ghostFloorSpent(sender));
            } else {
                assertEq(floorSpent + surplusSpent, 0, "an unenrolled sender reserved budget");
            }
        }
        assertEq(enrolledSeen, enrolled);
    }
}
