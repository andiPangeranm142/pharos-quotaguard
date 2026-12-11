// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {Counter} from "../src/Counter.sol";
import {ISponsor, ISponsorRegistry} from "../src/ISponsor.sol";

contract MockSponsorRegistry is ISponsorRegistry {
    mapping(address => uint256) public locked;
    mapping(address => uint256) public caps;
    mapping(address => uint256) public pending;
    mapping(address => uint256) public readyAt;

    function lock() external payable {
        locked[msg.sender] += msg.value;
    }

    function lockFor(address sponsor) external payable {
        locked[sponsor] += msg.value;
    }

    function lockedBalanceOf(address sponsor) external view returns (uint256) {
        return locked[sponsor];
    }

    function setMaxGasPrice(uint256 maxGasPrice) external {
        caps[msg.sender] = maxGasPrice;
    }

    function maxGasPriceOf(address sponsor) external view returns (uint256) {
        return caps[sponsor];
    }

    function withdraw(uint256 amount) external {
        require(amount == locked[msg.sender] && amount != 0, "full exit only");
        locked[msg.sender] = 0;
        pending[msg.sender] = amount;
        readyAt[msg.sender] = block.number + 256;
    }

    function claim() external {
        uint256 amount = pending[msg.sender];
        require(amount != 0, "nothing pending");
        require(block.number >= readyAt[msg.sender], "Withdrawal not ready");
        pending[msg.sender] = 0;
        readyAt[msg.sender] = 0;
        (bool ok,) = msg.sender.call{value: amount}("");
        require(ok, "claim transfer failed");
    }

    function withdrawalOf(address sponsor) external view returns (uint256, uint256) {
        return (pending[sponsor], readyAt[sponsor]);
    }

    function getWithdrawDelayBlocks() external pure returns (uint256) {
        return 256;
    }
}

contract QuotaPolicyTest is Test {
    uint256 internal constant CHAIN_ID = 688689;
    uint256 internal constant MAX_GAS = 200_000;
    uint256 internal constant MAX_UPFRONT = 0.01 ether;
    uint256 internal constant ALICE_BUDGET = 0.002 ether;
    uint256 internal constant FEE = 10 gwei;

    MockSponsorRegistry internal registry;
    QuotaPolicy internal policy;
    Counter internal counter;
    Counter internal secondCounter;
    address internal alice = makeAddr("alice");
    address internal bob = makeAddr("bob");
    address internal mallory = makeAddr("mallory");

    receive() external payable {}

    function setUp() public {
        registry = new MockSponsorRegistry();
        counter = new Counter();
        secondCounter = new Counter();
        policy = new QuotaPolicy(address(registry), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        policy.setSenderRule(alice, true, ALICE_BUDGET, 3);
        policy.setSenderRule(bob, true, 0.001 ether, 1);
        policy.setTargetAllowed(address(counter), true);
        policy.setSelectorAllowed(address(counter), Counter.ping.selector, true);
        policy.setSelectorAllowed(address(counter), Counter.pingOrRevert.selector, true);
        policy.setPaused(false);
    }

    function _ctx(address sender, address target, bytes memory data, uint64 gasLimit, uint256 maxFee)
        internal
        pure
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: target, value: 0, data: data});
        ctx = ISponsor.PaymentContext({
            chainId: CHAIN_ID,
            sender: sender,
            nonce: 7,
            gasLimit: gasLimit,
            maxFeePerGas: maxFee,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: ""
        });
    }

    function _ping(address sender, uint64 gasLimit, uint256 maxFee)
        internal
        view
        returns (ISponsor.PaymentContext memory)
    {
        return _ctx(sender, address(counter), abi.encodeCall(Counter.ping, ()), gasLimit, maxFee);
    }

    function _previewAs(address caller, ISponsor.PaymentContext memory ctx)
        internal
        returns (bool allowed, bytes32 reason, uint256 cost)
    {
        vm.prank(caller);
        (allowed, reason, cost,,,) = policy.preview(ctx);
    }

    function testDeploysPausedAndPauseDeclinesWithoutWriting() public {
        QuotaPolicy fresh = new QuotaPolicy(address(registry), CHAIN_ID, MAX_GAS, MAX_UPFRONT);
        assertTrue(fresh.paused());
        assertEq(fresh.currentEpoch(), 1);

        policy.setPaused(true);
        ISponsor.PaymentContext memory ctx = _ping(alice, 100_000, FEE);
        (bool allowed, bytes32 reason,) = _previewAs(alice, ctx);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_PAUSED());
        vm.prank(alice);
        assertFalse(policy.willPay(ctx));
        (, uint256 spent,, uint256 txs) = policy.usageOf(alice);
        assertEq(spent, 0);
        assertEq(txs, 0);
    }

    function testGasCapBoundaryExactPassesOneMoreFails() public {
        ISponsor.PaymentContext memory exact = _ping(alice, uint64(MAX_GAS), 1 gwei);
        (bool allowed, bytes32 reason, uint256 cost) = _previewAs(alice, exact);
        assertTrue(allowed);
        assertEq(reason, policy.REASON_ALLOW());
        assertEq(cost, MAX_GAS * 1 gwei);

        ISponsor.PaymentContext memory over = _ping(alice, uint64(MAX_GAS + 1), 1 gwei);
        (allowed, reason,) = _previewAs(alice, over);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_GAS_CAP_EXCEEDED());
    }

    function testBudgetBoundaryExactReservesOneWeiMoreFails() public {
        // 200,000 gas at 10 gwei is exactly Alice's 0.002 ether budget.
        ISponsor.PaymentContext memory exact = _ping(alice, uint64(MAX_GAS), FEE);
        vm.prank(alice);
        assertTrue(policy.willPay(exact));
        (, uint256 spent, uint256 remaining, uint256 txs) = policy.usageOf(alice);
        assertEq(spent, ALICE_BUDGET);
        assertEq(remaining, 0);
        assertEq(txs, 1);

        policy.advanceEpoch();
        // One gas unit makes the worst case expressible to the wei.
        ISponsor.PaymentContext memory over = _ping(alice, 1, ALICE_BUDGET + 1);
        (bool allowed, bytes32 reason, uint256 cost) = _previewAs(alice, over);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
        assertEq(cost, ALICE_BUDGET + 1);
    }

    function testCumulativeReservationsCannotPassBudget() public {
        ISponsor.PaymentContext memory half = _ping(alice, 100_000, FEE); // 0.001 ether
        vm.startPrank(alice);
        assertTrue(policy.willPay(half));
        assertTrue(policy.willPay(half));
        assertFalse(policy.willPay(_ping(alice, 1, 1)));
        vm.stopPrank();
        (, uint256 spent,, uint256 txs) = policy.usageOf(alice);
        assertEq(spent, ALICE_BUDGET);
        assertEq(txs, 2, "declined third call must not write");
    }

    function testTransactionCountReplacesCooldown() public {
        policy.setSenderRule(alice, true, ALICE_BUDGET, 2);
        ISponsor.PaymentContext memory cheap = _ping(alice, 1, 1);
        vm.startPrank(alice);
        assertTrue(policy.willPay(cheap));
        assertTrue(policy.willPay(cheap));
        vm.stopPrank();
        (bool allowed, bytes32 reason,) = _previewAs(alice, cheap);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_TX_COUNT_EXCEEDED());
    }

    function testEpochRotationLazilyResetsEverySender() public {
        vm.prank(alice);
        assertTrue(policy.willPay(_ping(alice, 100_000, FEE)));
        vm.prank(bob);
        assertTrue(policy.willPay(_ping(bob, 50_000, FEE)));

        assertEq(policy.advanceEpoch(), 2);
        (uint256 epoch, uint256 spent, uint256 remaining, uint256 txs) = policy.usageOf(alice);
        assertEq(epoch, 2);
        assertEq(spent, 0);
        assertEq(remaining, ALICE_BUDGET);
        assertEq(txs, 0);
        (, spent,, txs) = policy.usageOf(bob);
        assertEq(spent, 0);
        assertEq(txs, 0);

        vm.prank(alice);
        assertTrue(policy.willPay(_ping(alice, 1, 123)));
        (, spent,, txs) = policy.usageOf(alice);
        assertEq(spent, 123, "new epoch must not inherit old spend");
        assertEq(txs, 1);
    }

    function testSenderSpoofAndPayerDataSpoofFail() public {
        ISponsor.PaymentContext memory aliceCtx = _ping(alice, 100_000, FEE);
        (bool allowed, bytes32 reason,) = _previewAs(mallory, aliceCtx);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_SENDER_MISMATCH());

        ISponsor.PaymentContext memory malloryCtx = _ping(mallory, 100_000, FEE);
        malloryCtx.payerData = abi.encode(alice);
        (allowed, reason,) = _previewAs(mallory, malloryCtx);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_SENDER_NOT_ALLOWED());
    }

    function testStructuralDeclines() public {
        ISponsor.PaymentContext memory ctx = _ping(alice, 100_000, FEE);
        ctx.chainId = 1;
        (, bytes32 reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_WRONG_CHAIN());

        ctx = _ping(alice, 100_000, FEE);
        ctx.calls = new ISponsor.Call[](0);
        (, reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_NOT_SINGLE_CALL());

        ctx = _ping(alice, 100_000, FEE);
        ISponsor.Call[] memory two = new ISponsor.Call[](2);
        two[0] = ctx.calls[0];
        two[1] = ctx.calls[0];
        ctx.calls = two;
        (, reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_NOT_SINGLE_CALL());

        ctx = _ping(alice, 100_000, FEE);
        ctx.calls[0].value = 1;
        (, reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_NONZERO_VALUE());
    }

    function testTargetSelectorAndShortDataDeclines() public {
        ISponsor.PaymentContext memory ctx =
            _ctx(alice, address(secondCounter), abi.encodeCall(Counter.ping, ()), 100_000, FEE);
        (, bytes32 reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_TARGET_NOT_ALLOWED());

        ctx = _ctx(alice, address(counter), abi.encodeWithSelector(bytes4(0xdeadbeef)), 100_000, FEE);
        (, reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_SELECTOR_NOT_ALLOWED());

        ctx = _ctx(alice, address(counter), hex"123456", 100_000, FEE);
        (, reason,) = _previewAs(alice, ctx);
        assertEq(reason, policy.REASON_DATA_TOO_SHORT());
    }

    function testMultipleTargetsHaveIndependentSelectors() public {
        policy.setTargetAllowed(address(secondCounter), true);
        policy.setSelectorAllowed(address(secondCounter), Counter.pingOrRevert.selector, true);

        ISponsor.PaymentContext memory allowedCtx =
            _ctx(alice, address(secondCounter), abi.encodeCall(Counter.pingOrRevert, (true)), 100_000, FEE);
        (bool allowed,,) = _previewAs(alice, allowedCtx);
        assertTrue(allowed);

        ISponsor.PaymentContext memory pingCtx =
            _ctx(alice, address(secondCounter), abi.encodeCall(Counter.ping, ()), 100_000, FEE);
        bytes32 reason;
        (allowed, reason,) = _previewAs(alice, pingCtx);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_SELECTOR_NOT_ALLOWED());
    }

    function testZeroOverflowAndUpfrontCapBoundaries() public {
        (, bytes32 reason,) = _previewAs(alice, _ping(alice, 0, FEE));
        assertEq(reason, policy.REASON_GAS_LIMIT_ZERO());

        (, reason,) = _previewAs(alice, _ping(alice, 100_000, 0));
        assertEq(reason, policy.REASON_ZERO_MAX_FEE());

        (, reason,) = _previewAs(alice, _ping(alice, 2, type(uint256).max / 2 + 1));
        assertEq(reason, policy.REASON_COST_OVERFLOW());

        policy.setLimits(MAX_GAS, 0.001 ether);
        (bool allowed,, uint256 cost) = _previewAs(alice, _ping(alice, 1, 0.001 ether));
        assertTrue(allowed);
        assertEq(cost, 0.001 ether);
        (allowed, reason,) = _previewAs(alice, _ping(alice, 1, 0.001 ether + 1));
        assertFalse(allowed);
        assertEq(reason, policy.REASON_TX_COST_CAP_EXCEEDED());
    }

    function testPerSenderRulesAndUsageAreIndependent() public {
        vm.prank(alice);
        assertTrue(policy.willPay(_ping(alice, 100_000, FEE)));
        (, uint256 bobSpent,, uint256 bobTxs) = policy.usageOf(bob);
        assertEq(bobSpent, 0);
        assertEq(bobTxs, 0);

        // Bob has half Alice's budget and only one transaction.
        vm.prank(bob);
        assertTrue(policy.willPay(_ping(bob, 1, 1)));
        (bool allowed, bytes32 reason,) = _previewAs(bob, _ping(bob, 1, 1));
        assertFalse(allowed);
        assertEq(reason, policy.REASON_TX_COUNT_EXCEEDED());
    }

    function testReconfigurationCannotRestoreSpend() public {
        vm.prank(alice);
        assertTrue(policy.willPay(_ping(alice, 100_000, FEE)));
        policy.setSenderRule(alice, true, ALICE_BUDGET, 3);
        (, uint256 spent, uint256 remaining, uint256 txs) = policy.usageOf(alice);
        assertEq(spent, 0.001 ether);
        assertEq(remaining, 0.001 ether);
        assertEq(txs, 1);

        policy.setSenderRule(alice, true, 0.0005 ether, 3);
        (bool allowed, bytes32 reason,) = _previewAs(alice, _ping(alice, 1, 1));
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
    }

    function testPreviewDoesNotWriteAndMatchesWillPay() public {
        ISponsor.PaymentContext memory ctx = _ping(alice, 100_000, FEE);
        (bool allowed, bytes32 reason, uint256 cost) = _previewAs(alice, ctx);
        assertTrue(allowed);
        assertEq(reason, policy.REASON_ALLOW());
        assertEq(cost, 0.001 ether);
        (, uint256 spent,, uint256 txs) = policy.usageOf(alice);
        assertEq(spent, 0);
        assertEq(txs, 0);

        vm.prank(alice);
        assertTrue(policy.willPay(ctx));
        (, spent,, txs) = policy.usageOf(alice);
        assertEq(spent, cost);
        assertEq(txs, 1);
    }

    function testDecisionIgnoresClockBlockAndBalances() public {
        ISponsor.PaymentContext memory ctx = _ping(alice, 100_000, FEE);
        (bool first, bytes32 firstReason, uint256 firstCost) = _previewAs(alice, ctx);
        vm.warp(block.timestamp + 365 days);
        vm.roll(block.number + 1_000_000);
        vm.deal(address(policy), 123 ether);
        vm.deal(alice, 0);
        (bool second, bytes32 secondReason, uint256 secondCost) = _previewAs(alice, ctx);
        assertEq(second, first);
        assertEq(secondReason, firstReason);
        assertEq(secondCost, firstCost);
    }

    function testAdminGuardsAndInvalidRules() public {
        vm.startPrank(mallory);
        vm.expectRevert(QuotaPolicy.OnlyOwner.selector);
        policy.advanceEpoch();
        vm.expectRevert(QuotaPolicy.OnlyOwner.selector);
        policy.setPaused(true);
        vm.expectRevert(QuotaPolicy.OnlyOwner.selector);
        policy.setVaultMaxGasPrice(20 gwei);
        vm.stopPrank();

        vm.expectRevert(QuotaPolicy.InvalidSenderRule.selector);
        policy.setSenderRule(mallory, true, 0, 1);
        vm.expectRevert(QuotaPolicy.InvalidLimits.selector);
        policy.setLimits(0, MAX_UPFRONT);
        vm.expectRevert(QuotaPolicy.ZeroAddress.selector);
        policy.setTargetAllowed(address(0), true);
    }

    function testTwoStepOwnership() public {
        policy.transferOwnership(alice);
        assertEq(policy.owner(), address(this));
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.OnlyPendingOwner.selector);
        policy.acceptOwnership();
        vm.prank(alice);
        policy.acceptOwnership();
        assertEq(policy.owner(), alice);
        assertEq(policy.pendingOwner(), address(0));
    }

    function testRegistryCapLockStatusFullExitAndClaim() public {
        vm.deal(address(this), 500 ether);
        policy.setVaultMaxGasPrice(20 gwei);
        policy.fundAndLock{value: 410 ether}();

        assertEq(policy.lockedBalance(), 410 ether);
        (uint256 locked, uint256 cap, uint256 pending, uint256 ready, uint256 delay) = policy.vaultStatus();
        assertEq(locked, 410 ether);
        assertEq(cap, 20 gwei);
        assertEq(pending, 0);
        assertEq(ready, 0);
        assertEq(delay, 256);

        uint256 ownerBefore = address(this).balance;
        policy.requestVaultExit();
        assertEq(policy.lockedBalance(), 0);
        (locked,, pending, ready,) = policy.vaultStatus();
        assertEq(locked, 0);
        assertEq(pending, 410 ether);
        assertEq(ready, block.number + 256);

        vm.expectRevert(bytes("Withdrawal not ready"));
        policy.claimVaultExit();

        vm.roll(ready);
        policy.claimVaultExit();
        assertEq(address(this).balance, ownerBefore + 410 ether);
        assertEq(address(policy).balance, 0);
        (,, pending,,) = policy.vaultStatus();
        assertEq(pending, 0);
    }

    function testOrganizerCanLockDirectlyAndFundsStillExit() public {
        vm.deal(mallory, 10 ether);
        policy.setVaultMaxGasPrice(20 gwei);
        vm.prank(mallory);
        registry.lockFor{value: 5 ether}(address(policy));
        assertEq(policy.lockedBalance(), 5 ether);

        uint256 before = address(this).balance;
        policy.requestVaultExit();
        (,,, uint256 ready,) = policy.vaultStatus();
        vm.roll(ready);
        policy.claimVaultExit();
        assertEq(address(this).balance, before + 5 ether);
    }

    function testReceiveAndSweepPreventDirectFundsBeingTrapped() public {
        vm.deal(mallory, 2 ether);
        vm.prank(mallory);
        (bool ok,) = address(policy).call{value: 1.25 ether}("");
        assertTrue(ok);
        uint256 before = bob.balance;
        policy.sweep(payable(bob));
        assertEq(bob.balance, before + 1.25 ether);
        assertEq(address(policy).balance, 0);
    }

    function testExitWithNothingLockedReverts() public {
        vm.expectRevert(QuotaPolicy.NothingLocked.selector);
        policy.requestVaultExit();
    }

    function testFuzzInclusiveBudget(uint96 budget, uint64 gasLimit) public {
        budget = uint96(bound(budget, 1, 1 ether));
        gasLimit = uint64(bound(gasLimit, 1, MAX_GAS));
        policy.setLimits(MAX_GAS, type(uint256).max);
        policy.setSenderRule(alice, true, budget, 10);

        // Fee of 1 wei and one gas unit isolates the budget comparison;
        // the fuzzed gas limit also proves every in-cap limit is accepted
        // when its one-wei-per-gas worst case fits.
        if (uint256(gasLimit) <= budget) {
            (bool allowed,,) = _previewAs(alice, _ping(alice, gasLimit, 1));
            assertTrue(allowed);
        }
        (bool exactAllowed,,) = _previewAs(alice, _ping(alice, 1, budget));
        assertTrue(exactAllowed);
        (bool overAllowed, bytes32 reason,) = _previewAs(alice, _ping(alice, 1, uint256(budget) + 1));
        assertFalse(overAllowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
    }
}
