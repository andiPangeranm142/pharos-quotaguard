// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {Counter} from "../src/Counter.sol";
import {ISponsor} from "../src/ISponsor.sol";
import {MockSponsorRegistry} from "./QuotaPolicy.t.sol";

/// @notice The two Pharos fee rules, pinned against the deterministic
///         policy design.
/// @dev Rule 1: an application-level revert still consumes sponsor quota.
///      The reservation happens inside `willPay` itself and Pharos keeps
///      that write when the target later reverts, so no operator
///      bookkeeping step can forget it. This test models the node order
///      (approve first, target call second) and checks the spend stays.
///      Rule 2: a declined transaction reserves nothing. The decline is a
///      plain `false`, no slot is written, and the sender pays for the
///      included rejection itself (evidence case E7 shows that receipt).
contract FeeRulesTest is Test {
    uint256 internal constant CHAIN_ID = 688689;
    uint256 internal constant FEE = 10 gwei;
    uint64 internal constant GAS = 200_000;

    QuotaPolicy internal policy;
    Counter internal counter;
    address internal alice = makeAddr("alice");
    address internal stranger = makeAddr("stranger");

    function setUp() public {
        policy = new QuotaPolicy(address(new MockSponsorRegistry()), CHAIN_ID, 300_000, 0.006 ether);
        counter = new Counter();
        policy.setSenderRule(alice, true, 0.02 ether, 25);
        policy.setTargetAllowed(address(counter), true);
        policy.setSelectorAllowed(address(counter), Counter.ping.selector, true);
        policy.setSelectorAllowed(address(counter), Counter.pingOrRevert.selector, true);
        policy.setPaused(false);
    }

    function _ctx(address sender, bytes memory data) internal view returns (ISponsor.PaymentContext memory ctx) {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: address(counter), value: 0, data: data});
        ctx = ISponsor.PaymentContext({
            chainId: CHAIN_ID,
            sender: sender,
            nonce: 0,
            gasLimit: GAS,
            maxFeePerGas: FEE,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: ""
        });
    }

    function testNativeWillPaySelectorIs0x1e0cf379() public pure {
        assertEq(ISponsor.willPay.selector, bytes4(0x1e0cf379));
    }

    function testRevertStillConsumesQuota() public {
        ISponsor.PaymentContext memory ctx = _ctx(alice, abi.encodeCall(Counter.pingOrRevert, (true)));
        vm.prank(alice);
        assertTrue(policy.willPay(ctx), "the node approves before the target runs");

        // The target then reverts. Pharos keeps the approved willPay write,
        // so the reservation must still be on the books afterwards.
        vm.expectRevert("Counter: deliberate revert for fee-rule evidence");
        counter.pingOrRevert(true);

        (, uint256 spent, uint256 remaining, uint256 transactions) = policy.usageOf(alice);
        assertEq(spent, uint256(GAS) * FEE, "a reverting sponsored call still consumes quota");
        assertEq(remaining, 0.02 ether - uint256(GAS) * FEE);
        assertEq(transactions, 1);
        assertEq(counter.count(), 0, "the reverted target changed no state");
    }

    function testDeclineReservesNothing() public {
        ISponsor.PaymentContext memory ctx = _ctx(stranger, abi.encodeCall(Counter.ping, ()));
        vm.prank(stranger);
        assertFalse(policy.willPay(ctx), "an unlisted sender is declined, not reverted on");

        (, uint256 spent,, uint256 transactions) = policy.usageOf(stranger);
        assertEq(spent, 0, "a decline writes no spend");
        assertEq(transactions, 0, "a decline writes no transaction count");
        assertEq(counter.count(), 0);
    }
}
