// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {FairSharePolicy} from "../src/FairSharePolicy.sol";
import {Counter} from "../src/Counter.sol";
import {ISponsor} from "../src/ISponsor.sol";
import {MockSponsorRegistry} from "./QuotaPolicy.t.sol";

/// @notice Boundary, attack, and fairness proofs for FairSharePolicy.
/// @dev Amounts are small wei numbers on purpose and the default fee is
///      1 wei per gas, so a gas limit reads as an exact reservation and
///      every boundary below is checkable by eye: equality passes, one
///      wei more fails. The campaign under test promises a 100,000 wei
///      floor to at most 3 senders, plus sixteen 80,000 wei surplus
///      buckets no sender may take more than 40,000 wei of.
contract FairSharePolicyTest is Test {
    uint256 internal constant CHAIN_ID = 688689;
    uint256 internal constant MAX_GAS = 300_000;
    uint256 internal constant MAX_UPFRONT = 1 ether;
    uint256 internal constant FLOOR = 100_000;
    uint256 internal constant BUCKET = 80_000;
    uint256 internal constant SURPLUS_SENDER = 40_000;
    uint256 internal constant GROUP_ORDER =
        0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141;

    MockSponsorRegistry internal registry;
    FairSharePolicy internal policy;
    Counter internal counter;
    Counter internal otherCounter;
    uint256 internal signerKey = 0xBACC;
    uint256 internal rogueKey = 0xBAD;
    address internal signer;
    address internal alice = makeAddr("alice");
    address internal bob = makeAddr("bob");
    address internal carol = makeAddr("carol");
    address internal dave = makeAddr("dave");
    uint256 internal campaignId;

    receive() external payable {}

    function setUp() public {
        registry = new MockSponsorRegistry();
        counter = new Counter();
        otherCounter = new Counter();
        signer = vm.addr(signerKey);
        policy = new FairSharePolicy(address(registry), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        campaignId = policy.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        policy.setPaused(false);
    }

    // ------------------------------------------------------------- helpers

    struct V {
        uint256 campaignId;
        address sender;
        address target;
        bytes4 selector;
        uint256 epoch;
        uint256 generation;
        uint256 voucherId;
        uint256 maxGasLimit;
        uint256 maxFeePerGas;
    }

    function _voucher(address sender) internal view returns (V memory) {
        return V(campaignId, sender, address(counter), Counter.ping.selector, 1, 1, 1, MAX_GAS, 10 gwei);
    }

    function _sign(V memory v, uint256 key) internal view returns (bytes memory) {
        bytes32 digest = policy.voucherDigest(
            v.campaignId, v.sender, v.target, v.selector, v.epoch, v.generation, v.voucherId, v.maxGasLimit, v.maxFeePerGas
        );
        (uint8 vv, bytes32 r, bytes32 s) = vm.sign(key, digest);
        return _encode(v, uint256(r), uint256(s), vv);
    }

    function _encode(V memory v, uint256 r, uint256 s, uint256 vv) internal pure returns (bytes memory) {
        return abi.encode(
            v.campaignId, v.sender, v.target, v.selector, v.epoch, v.generation, v.voucherId, v.maxGasLimit,
            v.maxFeePerGas, r, s, vv
        );
    }

    function _ctx(address sender, uint64 gasLimit, uint256 maxFee, bytes memory payerData)
        internal
        view
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: address(counter), value: 0, data: abi.encodeCall(Counter.ping, ())});
        ctx = ISponsor.PaymentContext({
            chainId: CHAIN_ID,
            sender: sender,
            nonce: 7,
            gasLimit: gasLimit,
            maxFeePerGas: maxFee,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: payerData
        });
    }

    /// @dev Fee of 1 wei per gas, so `cost` is the exact reservation.
    function _spend(address sender, uint256 cost) internal view returns (ISponsor.PaymentContext memory) {
        return _ctx(sender, uint64(cost), 1, _sign(_voucher(sender), signerKey));
    }

    function _pay(address sender, ISponsor.PaymentContext memory ctx) internal returns (bool) {
        vm.prank(sender);
        return policy.willPay(ctx);
    }

    function _reason(address sender, ISponsor.PaymentContext memory ctx) internal returns (bytes32 reason) {
        vm.prank(sender);
        (, reason,,,,,,,,) = policy.preview(ctx);
    }

    function _floorLeft(address sender) internal view returns (uint256 left) {
        (,,, left,,,,) = policy.usageOf(campaignId, sender);
    }

    function _sameBucketAs(address who, uint256 seed) internal view returns (address found) {
        uint256 want = policy.bucketOf(campaignId, who);
        for (uint256 i = seed; i < seed + 10_000; i++) {
            address candidate = address(uint160(uint256(keccak256(abi.encode("sender", i)))));
            if (candidate != who && policy.bucketOf(campaignId, candidate) == want) return candidate;
        }
        revert("no same-bucket sender found");
    }

    // ------------------------------------------------- the core promise

    function test_OneSignatureCoversTheWholeEpoch() public {
        bytes memory voucher = _sign(_voucher(alice), signerKey);
        assertEq(voucher.length, 384);
        for (uint256 i = 0; i < 5; i++) {
            assertTrue(_pay(alice, _ctx(alice, 10_000, 1, voucher)), "standing voucher refused");
        }
        (uint256 epoch, bool enrolled, uint256 floorSpent, uint256 floorLeft,, uint256 txs,,) =
            policy.usageOf(campaignId, alice);
        assertEq(epoch, 1);
        assertTrue(enrolled);
        assertEq(floorSpent, 50_000);
        assertEq(floorLeft, 50_000);
        assertEq(txs, 5);
    }

    function test_NoStarvation_OtherSendersCannotTouchAnEnrolledFloor() public {
        // Alice enrolls with a single wei, then goes quiet.
        assertTrue(_pay(alice, _spend(alice, 1)));
        // Everyone else takes everything the campaign will give them:
        // full floor plus full personal surplus, in one call each.
        assertTrue(_pay(bob, _spend(bob, FLOOR + SURPLUS_SENDER)));
        assertTrue(_pay(carol, _spend(carol, FLOOR + SURPLUS_SENDER)));
        // The campaign is now full and the surplus is heavily drawn, and
        // alice's floor is still hers to the last wei.
        assertEq(_floorLeft(alice), FLOOR - 1);
        assertTrue(_pay(alice, _spend(alice, FLOOR - 1)));
        assertEq(_floorLeft(alice), 0);
    }

    function test_NoStarvation_EvenInsideOneBucket() public {
        address rival = _sameBucketAs(alice, 1);
        address rival2 = _sameBucketAs(alice, 5000);
        assertTrue(_pay(alice, _spend(alice, 1)));
        // Two senders in alice's own bucket empty it completely.
        assertTrue(_pay(rival, _spend(rival, FLOOR + SURPLUS_SENDER)));
        assertTrue(_pay(rival2, _spend(rival2, FLOOR + SURPLUS_SENDER)));
        (,,,,,,, uint256 bucketLeft) = policy.usageOf(campaignId, alice);
        assertEq(bucketLeft, 0, "bucket should be empty");
        // Surplus gone, guarantee intact.
        assertEq(_floorLeft(alice), FLOOR - 1);
        assertTrue(_pay(alice, _spend(alice, FLOOR - 1)));
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_SURPLUS_BUCKET_EMPTY());
    }

    function test_OneSenderCanNeverDrainABucketAlone() public {
        assertTrue(_pay(alice, _spend(alice, FLOOR + SURPLUS_SENDER)));
        (,,,,,,, uint256 bucketLeft) = policy.usageOf(campaignId, alice);
        assertEq(bucketLeft, BUCKET - SURPLUS_SENDER);
        assertGe(bucketLeft, BUCKET / 2);
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_SURPLUS_SENDER_CAP());
        assertFalse(_pay(alice, _spend(alice, 1)));
    }

    function test_CommitmentIsExactAndBounded() public view {
        (uint256 guaranteed, uint256 surplus, uint256 total) = policy.campaignCommitment(campaignId);
        assertEq(guaranteed, FLOOR * 3);
        assertEq(surplus, BUCKET * 16);
        assertEq(total, FLOOR * 3 + BUCKET * 16);
    }

    function test_CampaignRefusesUnfairOrEmptyShapes() public {
        // More than half a bucket per sender: the drain-alone shape.
        vm.expectRevert(FairSharePolicy.InvalidCampaign.selector);
        policy.createCampaign(signer, FLOOR, BUCKET, BUCKET / 2 + 1, 3, 10, 16);
        vm.expectRevert(FairSharePolicy.InvalidCampaign.selector);
        policy.createCampaign(signer, 0, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        vm.expectRevert(FairSharePolicy.InvalidCampaign.selector);
        policy.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 0, 10, 16);
        vm.expectRevert(FairSharePolicy.InvalidCampaign.selector);
        policy.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 3, 0, 16);
        vm.expectRevert(FairSharePolicy.ZeroAddress.selector);
        policy.createCampaign(address(0), FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        // Exactly half a bucket is the inclusive edge and is accepted.
        uint256 id = policy.createCampaign(signer, FLOOR, BUCKET, BUCKET / 2, 3, 10, 16);
        assertEq(id, campaignId + 1);
        // A floor-only campaign with no surplus at all is legitimate.
        policy.createCampaign(signer, FLOOR, 0, 0, 3, 10, 16);
    }

    // -------------------------------------------------------- boundaries

    function test_Boundary_FloorExactThenStraddleExactThenOneWeiMore() public {
        // One call for the whole floor plus the whole personal surplus.
        ISponsor.PaymentContext memory ctx = _spend(alice, FLOOR + SURPLUS_SENDER);
        vm.prank(alice);
        (bool ok, bytes32 reason, uint256 cost, uint256 fromFloor, uint256 fromSurplus,,,,,) = policy.preview(ctx);
        assertTrue(ok);
        assertEq(reason, policy.REASON_ALLOW());
        assertEq(cost, FLOOR + SURPLUS_SENDER);
        assertEq(fromFloor, FLOOR);
        assertEq(fromSurplus, SURPLUS_SENDER);
        // One wei more in a single call is refused, and refused whole.
        assertEq(_reason(alice, _spend(alice, FLOOR + SURPLUS_SENDER + 1)), policy.REASON_SURPLUS_SENDER_CAP());
        assertFalse(_pay(alice, _spend(alice, FLOOR + SURPLUS_SENDER + 1)));
        assertEq(_floorLeft(alice), FLOOR, "a refused call reserved something");
        assertTrue(_pay(alice, ctx));
    }

    function test_Boundary_StraddleSplitIsExactToTheWei() public {
        assertTrue(_pay(alice, _spend(alice, FLOOR - 7)));
        ISponsor.PaymentContext memory ctx = _spend(alice, 100);
        vm.prank(alice);
        (, , uint256 cost, uint256 fromFloor, uint256 fromSurplus,,,,,) = policy.preview(ctx);
        assertEq(cost, 100);
        assertEq(fromFloor, 7);
        assertEq(fromSurplus, 93);
        assertTrue(_pay(alice, ctx));
        (,, uint256 floorSpent,, uint256 surplusSpent,,,) = policy.usageOf(campaignId, alice);
        assertEq(floorSpent, FLOOR);
        assertEq(surplusSpent, 93);
    }

    function test_Boundary_BucketLastWeiAndTheWeiAfter() public {
        address rival = _sameBucketAs(alice, 1);
        address rival2 = _sameBucketAs(alice, 5000);
        assertTrue(_pay(rival, _spend(rival, FLOOR + SURPLUS_SENDER)));
        // Second sender leaves exactly one surplus wei in the bucket.
        assertTrue(_pay(rival2, _spend(rival2, FLOOR + SURPLUS_SENDER - 1)));
        assertTrue(_pay(alice, _spend(alice, FLOOR)));
        assertEq(_reason(alice, _spend(alice, 2)), policy.REASON_SURPLUS_BUCKET_EMPTY());
        assertTrue(_pay(alice, _spend(alice, 1)), "the last bucket wei should pass");
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_SURPLUS_BUCKET_EMPTY());
    }

    function test_Boundary_LastEnrollmentSlotThenCampaignFull() public {
        assertTrue(_pay(alice, _spend(alice, 1)));
        assertTrue(_pay(bob, _spend(bob, 1)));
        assertTrue(_pay(carol, _spend(carol, 1)), "third of three slots");
        assertEq(_reason(dave, _spend(dave, 1)), policy.REASON_CAMPAIGN_FULL());
        assertFalse(_pay(dave, _spend(dave, 1)));
        // Full never locks out the enrolled.
        assertTrue(_pay(alice, _spend(alice, 1)));
    }

    function test_Boundary_TransactionCount() public {
        for (uint256 i = 0; i < 10; i++) assertTrue(_pay(alice, _spend(alice, 1)));
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_TX_COUNT_EXCEEDED());
    }

    function test_Boundary_VoucherCeilingsAndPolicyCaps() public {
        V memory v = _voucher(alice);
        v.maxGasLimit = 50_000;
        v.maxFeePerGas = 3;
        bytes memory signed = _sign(v, signerKey);
        assertEq(_reason(alice, _ctx(alice, 50_001, 1, signed)), policy.REASON_VOUCHER_GAS_CEILING());
        assertEq(_reason(alice, _ctx(alice, 1_000, 4, signed)), policy.REASON_VOUCHER_FEE_CEILING());
        vm.prank(alice);
        (bool ok,,,,,,,,,) = policy.preview(_ctx(alice, 50_000, 1, signed));
        assertTrue(ok, "ceiling equality must pass");
        // Policy caps bind even when the voucher is generous.
        bytes memory generous = _sign(_voucher(alice), signerKey);
        assertEq(_reason(alice, _ctx(alice, uint64(MAX_GAS + 1), 1, generous)), policy.REASON_GAS_CAP_EXCEEDED());
        assertEq(_reason(alice, _ctx(alice, 0, 1, generous)), policy.REASON_GAS_LIMIT_ZERO());
        assertEq(_reason(alice, _ctx(alice, 1_000, 0, generous)), policy.REASON_ZERO_MAX_FEE());
        policy.setLimits(MAX_GAS, 5_000);
        assertEq(_reason(alice, _ctx(alice, 5_001, 1, generous)), policy.REASON_TX_COST_CAP_EXCEEDED());
        vm.prank(alice);
        (bool okExact,,,,,,,,,) = policy.preview(_ctx(alice, 5_000, 1, generous));
        assertTrue(okExact);
    }

    function test_Boundary_CostOverflowDeclinesInsteadOfWrapping() public {
        V memory v = _voucher(alice);
        v.maxFeePerGas = type(uint256).max;
        bytes memory signed = _sign(v, signerKey);
        assertEq(
            _reason(alice, _ctx(alice, 2, type(uint256).max / 2 + 1, signed)), policy.REASON_COST_OVERFLOW()
        );
    }

    function test_WorstCaseReservationIsGasLimitTimesMaxFee() public {
        ISponsor.PaymentContext memory ctx = _ctx(alice, 200_000, 1, _sign(_voucher(alice), signerKey));
        ctx.maxFeePerGas = 1 gwei;
        ctx.gasLimit = 50; // 50 gas at 1 gwei is far above this tiny floor
        vm.prank(alice);
        (, bytes32 reason, uint256 cost,,,,,,,) = policy.preview(ctx);
        assertEq(cost, 50 * 1 gwei);
        assertEq(reason, policy.REASON_SURPLUS_SENDER_CAP());
    }

    // ----------------------------------------------------------- attacks

    function test_Attack_ForgedAndRogueSignatures() public {
        assertEq(
            _reason(alice, _ctx(alice, 1_000, 1, _sign(_voucher(alice), rogueKey))),
            policy.REASON_VOUCHER_SIGNATURE()
        );
        // A real signature with one flipped bit in r.
        V memory v = _voucher(alice);
        bytes32 digest = policy.voucherDigest(
            v.campaignId, v.sender, v.target, v.selector, v.epoch, v.generation, v.voucherId, v.maxGasLimit, v.maxFeePerGas
        );
        (uint8 vv, bytes32 r, bytes32 s) = vm.sign(signerKey, digest);
        bytes memory flipped = _encode(v, uint256(r) ^ 1, uint256(s), vv);
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, flipped)), policy.REASON_VOUCHER_SIGNATURE());
        // Zero signature, non-canonical v.
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, _encode(v, 0, 0, 27))), policy.REASON_VOUCHER_SIGNATURE());
        assertEq(
            _reason(alice, _ctx(alice, 1_000, 1, _encode(v, uint256(r), uint256(s), 29))),
            policy.REASON_VOUCHER_SIGNATURE()
        );
    }

    function test_Attack_SignatureMalleabilityTwinIsRefused() public {
        V memory v = _voucher(alice);
        bytes32 digest = policy.voucherDigest(
            v.campaignId, v.sender, v.target, v.selector, v.epoch, v.generation, v.voucherId, v.maxGasLimit, v.maxFeePerGas
        );
        (uint8 vv, bytes32 r, bytes32 s) = vm.sign(signerKey, digest);
        // The malleable twin: same r, s reflected in the group order, v flipped.
        bytes memory twin = _encode(v, uint256(r), GROUP_ORDER - uint256(s), vv == 27 ? 28 : 27);
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, twin)), policy.REASON_VOUCHER_SIGNATURE());
        assertFalse(_pay(alice, _ctx(alice, 1_000, 1, twin)));
    }

    function test_Attack_SomeoneElsesVoucherAndSenderSpoofing() public {
        bytes memory alices = _sign(_voucher(alice), signerKey);
        // Bob presents alice's voucher as bob.
        assertEq(_reason(bob, _ctx(bob, 1_000, 1, alices)), policy.REASON_VOUCHER_SENDER());
        // Bob claims to be alice in the context while calling as bob.
        ISponsor.PaymentContext memory spoof = _ctx(alice, 1_000, 1, alices);
        assertEq(_reason(bob, spoof), policy.REASON_SENDER_MISMATCH());
    }

    function test_Attack_VoucherBoundToTargetAndSelector() public {
        bytes memory signed = _sign(_voucher(alice), signerKey);
        ISponsor.PaymentContext memory ctx = _ctx(alice, 1_000, 1, signed);
        ctx.calls[0].to = address(otherCounter);
        assertEq(_reason(alice, ctx), policy.REASON_VOUCHER_TARGET());
        ctx = _ctx(alice, 1_000, 1, signed);
        ctx.calls[0].data = abi.encodeCall(Counter.pingOrRevert, (false));
        assertEq(_reason(alice, ctx), policy.REASON_VOUCHER_SELECTOR());
        // Editing the voucher to match the new target breaks the signature.
        V memory edited = _voucher(alice);
        edited.target = address(otherCounter);
        bytes32 digest = policy.voucherDigest(
            campaignId, alice, address(counter), Counter.ping.selector, 1, 1, 1, MAX_GAS, 10 gwei
        );
        (uint8 vv, bytes32 r, bytes32 s) = vm.sign(signerKey, digest);
        ctx = _ctx(alice, 1_000, 1, _encode(edited, uint256(r), uint256(s), vv));
        ctx.calls[0].to = address(otherCounter);
        assertEq(_reason(alice, ctx), policy.REASON_VOUCHER_SIGNATURE());
    }

    function test_Attack_VoucherFromAnotherCampaignOrDeployment() public {
        uint256 second = policy.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        V memory v = _voucher(alice);
        v.campaignId = second;
        // Signed correctly for campaign two: it spends campaign two, and
        // campaign one never hears about it.
        assertTrue(_pay(alice, _ctx(alice, 5_000, 1, _sign(v, signerKey))));
        assertEq(_floorLeft(alice), FLOOR);
        // The same voucher relabelled as campaign one fails the signature.
        bytes32 digest = policy.voucherDigest(
            second, alice, address(counter), Counter.ping.selector, 1, 1, 1, MAX_GAS, 10 gwei
        );
        (uint8 vv, bytes32 r, bytes32 s) = vm.sign(signerKey, digest);
        assertEq(
            _reason(alice, _ctx(alice, 1_000, 1, _encode(_voucher(alice), uint256(r), uint256(s), vv))),
            policy.REASON_VOUCHER_SIGNATURE()
        );
        // A second deployment has a different domain, so a voucher minted
        // there is a forgery here even from the same key.
        FairSharePolicy twin = new FairSharePolicy(address(registry), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        twin.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        bytes32 twinDigest = twin.voucherDigest(
            campaignId, alice, address(counter), Counter.ping.selector, 1, 1, 1, MAX_GAS, 10 gwei
        );
        (uint8 tv, bytes32 tr, bytes32 ts) = vm.sign(signerKey, twinDigest);
        assertEq(
            _reason(alice, _ctx(alice, 1_000, 1, _encode(_voucher(alice), uint256(tr), uint256(ts), tv))),
            policy.REASON_VOUCHER_SIGNATURE()
        );
    }

    function test_Attack_ReplayAcrossEpochsAndGenerations() public {
        bytes memory signed = _sign(_voucher(alice), signerKey);
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, signed)));
        policy.advanceCampaignEpoch(campaignId);
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, signed)), policy.REASON_VOUCHER_EPOCH());
        // Fresh epoch, fresh voucher, floor restored in full.
        V memory v = _voucher(alice);
        v.epoch = 2;
        bytes memory fresh = _sign(v, signerKey);
        assertEq(_floorLeft(alice), FLOOR);
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, fresh)));
        // One generation bump kills every outstanding voucher at once.
        policy.bumpCampaignGeneration(campaignId);
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, fresh)), policy.REASON_VOUCHER_GENERATION());
        v.generation = 2;
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, _sign(v, signerKey))));
        // Usage survived the revocation: mass revocation is not a refill.
        assertEq(_floorLeft(alice), FLOOR - 2_000);
    }

    function test_Attack_RevokedVoucherAndReplacementKeepsSpentSpent() public {
        assertTrue(_pay(alice, _spend(alice, 30_000)));
        vm.prank(signer); // the campaign backend can revoke its own voucher
        policy.revokeVoucher(campaignId, alice, 1);
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_VOUCHER_REVOKED());
        V memory v = _voucher(alice);
        v.voucherId = 2;
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, _sign(v, signerKey))));
        assertEq(_floorLeft(alice), FLOOR - 31_000, "a replacement voucher refilled the floor");
        // A stranger cannot revoke anything.
        vm.prank(dave);
        vm.expectRevert(FairSharePolicy.OnlyOwnerOrCampaignSigner.selector);
        policy.revokeVoucher(campaignId, alice, 2);
    }

    function test_Attack_SignerRotationKillsTheOldKeysVouchers() public {
        bytes memory signed = _sign(_voucher(alice), signerKey);
        uint256 newKey = 0xC0FFEE;
        policy.setCampaignSigner(campaignId, vm.addr(newKey));
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, signed)), policy.REASON_VOUCHER_GENERATION());
        // Even re-signing the new generation with the old key fails.
        V memory v = _voucher(alice);
        v.generation = 2;
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, _sign(v, signerKey))), policy.REASON_VOUCHER_SIGNATURE());
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, _sign(v, newKey))));
    }

    function test_Attack_MalformedPayerDataDeclinesNeverReverts() public {
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, "")), policy.REASON_VOUCHER_MALFORMED());
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, new bytes(383))), policy.REASON_VOUCHER_MALFORMED());
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, new bytes(385))), policy.REASON_VOUCHER_MALFORMED());
        // 384 bytes of ones: every word hostile, still a clean false.
        bytes memory hostile = new bytes(384);
        for (uint256 i = 0; i < 384; i++) hostile[i] = 0xFF;
        assertFalse(_pay(alice, _ctx(alice, 1_000, 1, hostile)));
        // Garbage in an address word's padding changes nothing that helps:
        // the masked voucher is the signed one or the signature fails.
        bytes memory signed = _sign(_voucher(alice), signerKey);
        signed[32] = 0xFF; // padding above the sender address
        assertTrue(_pay(alice, _ctx(alice, 1_000, 1, signed)), "padding should be masked, not fatal");
    }

    function testFuzz_Attack_ArbitraryPayerDataNeverRevertsAndNeverPays(bytes calldata junk, uint64 gasLimit) public {
        ISponsor.PaymentContext memory ctx = _ctx(alice, gasLimit, 1, junk);
        vm.prank(alice);
        bool paid = policy.willPay(ctx);
        assertFalse(paid);
    }

    function test_Attack_ContextShape() public {
        bytes memory signed = _sign(_voucher(alice), signerKey);
        ISponsor.PaymentContext memory ctx = _ctx(alice, 1_000, 1, signed);
        ctx.chainId = 1;
        assertEq(_reason(alice, ctx), policy.REASON_WRONG_CHAIN());
        ctx = _ctx(alice, 1_000, 1, signed);
        ctx.calls[0].value = 1;
        assertEq(_reason(alice, ctx), policy.REASON_NONZERO_VALUE());
        ctx = _ctx(alice, 1_000, 1, signed);
        ctx.calls[0].data = hex"aabb";
        assertEq(_reason(alice, ctx), policy.REASON_DATA_TOO_SHORT());
        ctx = _ctx(alice, 1_000, 1, signed);
        ISponsor.Call[] memory two = new ISponsor.Call[](2);
        two[0] = ctx.calls[0];
        two[1] = ctx.calls[0];
        ctx.calls = two;
        assertEq(_reason(alice, ctx), policy.REASON_NOT_SINGLE_CALL());
        ctx.calls = new ISponsor.Call[](0);
        assertEq(_reason(alice, ctx), policy.REASON_NOT_SINGLE_CALL());
        V memory unknown = _voucher(alice);
        unknown.campaignId = 99;
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, _sign(unknown, signerKey))), policy.REASON_CAMPAIGN_UNKNOWN());
        unknown.campaignId = 0;
        assertEq(_reason(alice, _ctx(alice, 1_000, 1, _sign(unknown, signerKey))), policy.REASON_CAMPAIGN_UNKNOWN());
    }

    function test_RevertingTargetStillConsumesTheReservation() public {
        // Pharos keeps the willPay frame when the target reverts. Locally
        // that is two calls in the same order the node makes them, labelled
        // as exactly that.
        V memory v = _voucher(alice);
        v.selector = Counter.pingOrRevert.selector;
        ISponsor.PaymentContext memory ctx = _ctx(alice, 25_000, 1, _sign(v, signerKey));
        ctx.calls[0].data = abi.encodeCall(Counter.pingOrRevert, (true));
        assertTrue(_pay(alice, ctx));
        vm.expectRevert();
        counter.pingOrRevert(true);
        assertEq(_floorLeft(alice), FLOOR - 25_000, "a revert refunded the floor");
    }

    function test_PauseAndInactiveCampaignAreSeparateSwitches() public {
        policy.setCampaignActive(campaignId, false);
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_CAMPAIGN_INACTIVE());
        policy.setCampaignActive(campaignId, true);
        policy.setPaused(true);
        assertEq(_reason(alice, _spend(alice, 1)), policy.REASON_PAUSED());
        policy.setPaused(false);
        assertTrue(_pay(alice, _spend(alice, 1)));
    }

    function test_SignerPowersStopAtItsOwnCampaign() public {
        uint256 second = policy.createCampaign(vm.addr(rogueKey), FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        vm.startPrank(signer);
        vm.expectRevert(FairSharePolicy.OnlyOwnerOrCampaignSigner.selector);
        policy.advanceCampaignEpoch(second);
        vm.expectRevert(FairSharePolicy.OnlyOwner.selector);
        policy.createCampaign(signer, FLOOR, BUCKET, SURPLUS_SENDER, 3, 10, 16);
        vm.expectRevert(FairSharePolicy.OnlyOwner.selector);
        policy.setCampaignActive(campaignId, false);
        vm.expectRevert(FairSharePolicy.OnlyOwner.selector);
        policy.setPaused(true);
        vm.expectRevert(FairSharePolicy.OnlyOwner.selector);
        policy.requestVaultExit();
        vm.stopPrank();
        // Its own campaign, it may run day to day.
        vm.prank(signer);
        assertEq(policy.advanceCampaignEpoch(campaignId), 2);
    }

    // --------------------------------------------------------- write set

    function test_WriteSet_FloorApprovalTouchesOnlyTheSenderAndEnrollment() public {
        assertTrue(_pay(alice, _spend(alice, 1))); // enroll first
        vm.record();
        assertTrue(_pay(alice, _spend(alice, 1_000)));
        (, bytes32[] memory writes) = vm.accesses(address(policy));
        // Usage is two packed slots, and no bucket or campaign slot may appear.
        assertLe(writes.length, 2, "floor approval wrote outside the sender");
        bytes32 usageBase = keccak256(abi.encode(alice, keccak256(abi.encode(campaignId, uint256(6)))));
        for (uint256 i = 0; i < writes.length; i++) {
            uint256 slot = uint256(writes[i]);
            assertGe(slot, uint256(usageBase));
            assertLt(slot, uint256(usageBase) + 2);
        }
    }

    function test_WriteSet_DeclineWritesNothing() public {
        vm.record();
        assertFalse(_pay(alice, _ctx(alice, 1_000, 1, _sign(_voucher(alice), rogueKey))));
        (, bytes32[] memory writes) = vm.accesses(address(policy));
        assertEq(writes.length, 0);
        vm.record();
        assertFalse(_pay(alice, _spend(alice, FLOOR + SURPLUS_SENDER + 1)));
        (, writes) = vm.accesses(address(policy));
        assertEq(writes.length, 0, "an over-budget decline enrolled or reserved");
    }

    function test_PreviewWritesNothingAndAgreesWithWillPay() public {
        ISponsor.PaymentContext memory ctx = _spend(alice, FLOOR + 5_000);
        vm.record();
        vm.prank(alice);
        (bool ok,,,,,,,,,) = policy.preview(ctx);
        (, bytes32[] memory writes) = vm.accesses(address(policy));
        assertTrue(ok);
        assertEq(writes.length, 0);
        assertEq(_pay(alice, ctx), ok);
    }

    // -------------------------------------------------------------- fuzz

    function testFuzz_SplitIsExactAndCapsHold(uint256 first, uint256 second) public {
        first = bound(first, 1, FLOOR + SURPLUS_SENDER);
        second = bound(second, 1, MAX_GAS);
        assertTrue(_pay(alice, _spend(alice, first)));
        ISponsor.PaymentContext memory ctx = _spend(alice, second);
        vm.prank(alice);
        (bool ok,, uint256 cost, uint256 fromFloor, uint256 fromSurplus,,,,,) = policy.preview(ctx);
        if (ok) {
            assertEq(fromFloor + fromSurplus, cost);
            assertEq(cost, second);
        }
        assertEq(_pay(alice, ctx), ok, "preview and willPay disagreed");
        (,, uint256 floorSpent,, uint256 surplusSpent,,,) = policy.usageOf(campaignId, alice);
        assertLe(floorSpent, FLOOR);
        assertLe(surplusSpent, SURPLUS_SENDER);
    }

    function testFuzz_NoSenderSequenceStarvesAlice(uint256 bobSpend, uint256 carolSpend) public {
        bobSpend = bound(bobSpend, 1, MAX_GAS);
        carolSpend = bound(carolSpend, 1, MAX_GAS);
        assertTrue(_pay(alice, _spend(alice, 1)));
        _pay(bob, _spend(bob, bobSpend));
        _pay(carol, _spend(carol, carolSpend));
        assertEq(_floorLeft(alice), FLOOR - 1);
        assertTrue(_pay(alice, _spend(alice, FLOOR - 1)), "the guaranteed floor was not there");
    }

    // ------------------------------------------------- registry lifecycle

    function test_RegistryLifecycle_CapLockExitClaim() public {
        vm.deal(address(this), 10 ether);
        policy.setVaultMaxGasPrice(1.5 gwei);
        policy.fundAndLock{value: 2 ether}();
        (uint256 locked, uint256 cap,,, uint256 delay) = policy.vaultStatus();
        assertEq(locked, 2 ether);
        assertEq(cap, 1.5 gwei);
        assertEq(delay, 256);
        assertEq(policy.lockedBalance(), 2 ether);
        policy.requestVaultExit();
        (uint256 lockedAfter,, uint256 pending,,) = policy.vaultStatus();
        assertEq(lockedAfter, 0);
        assertEq(pending, 2 ether);
        vm.roll(block.number + 256);
        uint256 before = address(this).balance;
        policy.claimVaultExit();
        assertEq(address(this).balance, before + 2 ether);
        vm.expectRevert(FairSharePolicy.NothingLocked.selector);
        policy.requestVaultExit();
    }

    function test_OwnershipIsTwoStep() public {
        policy.transferOwnership(bob);
        assertEq(policy.owner(), address(this));
        vm.prank(carol);
        vm.expectRevert(FairSharePolicy.OnlyPendingOwner.selector);
        policy.acceptOwnership();
        vm.prank(bob);
        policy.acceptOwnership();
        assertEq(policy.owner(), bob);
        vm.expectRevert(FairSharePolicy.OnlyOwner.selector);
        policy.setPaused(true);
    }

    function test_DeploysPausedAndRejectsEmptyConfiguration() public {
        FairSharePolicy fresh = new FairSharePolicy(address(registry), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        assertTrue(fresh.paused());
        vm.expectRevert(FairSharePolicy.ZeroAddress.selector);
        new FairSharePolicy(address(0), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        vm.expectRevert(FairSharePolicy.InvalidLimits.selector);
        new FairSharePolicy(address(registry), 0, MAX_GAS, MAX_UPFRONT);
    }
}
