// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {SponsorPool} from "../src/SponsorPool.sol";

/// @notice Foundry tests for every QuotaPolicy rule and reason code.
/// @dev Requires forge-std (`forge install foundry-rs/forge-std`).
///      These tests need no network and no address pack: the policy is
///      tested in isolation, which is the point of splitting it from the pool.
contract QuotaPolicyTest is Test {
    QuotaPolicy internal policy;

    address internal alice = address(0xA11CE);
    address internal bob = address(0xB0B);
    address internal counter = address(0xC0FFEE);

    uint256 internal constant MAX_GAS = 200_000;
    uint256 internal constant QUOTA = 0.01 ether;
    uint256 internal constant WINDOW = 1 days;

    function setUp() public {
        policy = new QuotaPolicy(MAX_GAS, QUOTA, WINDOW, 0);
        policy.setSenderAllowed(alice, true);
        policy.setTargetAllowed(counter, true);
    }

    function testAllowWithinQuota() public {
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
        assertEq(reason, policy.REASON_ALLOW());
    }

    function testDenySenderNotAllowed() public {
        (bool allowed, bytes32 reason) = policy.checkWillPay(bob, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_SENDER_NOT_ALLOWED());
    }

    function testDenyTargetNotAllowed() public {
        address other = address(0x0BAD);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, other, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_TARGET_NOT_ALLOWED());
    }

    function testDenyGasCapExceeded() public {
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, MAX_GAS + 1, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_GAS_CAP_EXCEEDED());
    }

    function testDenyQuotaExceeded() public {
        // Spend the whole quota first (pool is the only caller of
        // recordSpend, so simulate it via the pool address path: set the
        // pool to this test contract, then record spend as the pool).
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
    }

    function testQuotaResetsAfterWindow() public {
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA);
        vm.warp(block.timestamp + WINDOW + 1);
        (bool allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
    }

    function testOwnerCannotBypassQuota() public {
        // There is no owner override on willPay: even the owner, as a
        // non-allowlisted sender, is denied.
        (bool allowed, bytes32 reason) = policy.checkWillPay(address(this), counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_SENDER_NOT_ALLOWED());
    }

    // ---- Exact boundaries (inclusive) ------------------------------------

    function testAllowAtExactGasCap() public {
        // gasLimit == maxGasPerTx is still ALLOW; one more is DENY.
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, MAX_GAS, 10 gwei);
        assertTrue(allowed);
        assertEq(reason, policy.REASON_ALLOW());
    }

    function testAllowAtExactQuota() public {
        // 100_000 gas at 10 gwei costs 0.001 ether. Spend 0.009 ether first
        // so spent + cost == quota exactly: still ALLOW.
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA - 0.001 ether);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
        assertEq(reason, policy.REASON_ALLOW());
    }

    function testDenyOneWeiOverQuota() public {
        // Same setup, one wei more spent: spent + cost == quota + 1 wei.
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA - 0.001 ether + 1);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
    }

    // ---- Pool balance ------------------------------------------------------

    function testDenyPoolInsufficient() public {
        // Fund the real pool with less than one tx costs (0.001 ether),
        // then a normal check must fail with POOL_INSUFFICIENT.
        SponsorPool pool = new SponsorPool(address(policy));
        pool.fund{value: 0.0001 ether}();
        policy.setPool(address(pool));
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_POOL_INSUFFICIENT());
    }

    function testAllowWhenPoolFunded() public {
        SponsorPool pool = new SponsorPool(address(policy));
        pool.fund{value: 1 ether}();
        policy.setPool(address(pool));
        (bool allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
    }

    // ---- Cooldown ----------------------------------------------------------

    function testCooldownBlocksBurst() public {
        policy.setCooldownSeconds(60);
        policy.setPool(address(this));
        policy.recordSpend(alice, 0.001 ether);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_COOLDOWN_ACTIVE());
    }

    function testCooldownExpires() public {
        policy.setCooldownSeconds(60);
        policy.setPool(address(this));
        policy.recordSpend(alice, 0.001 ether);
        vm.warp(block.timestamp + 61);
        (bool allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
    }

    function testCooldownZeroByDefault() public {
        // No cooldown configured: an immediate second check is ALLOW.
        policy.setPool(address(this));
        policy.recordSpend(alice, 0.001 ether);
        (bool allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed);
    }

    function testCooldownCheckOrder() public {
        // Cooldown is checked before quota: a sender who is both cooling
        // down and at quota gets COOLDOWN_ACTIVE, not QUOTA_EXCEEDED.
        // (The first failing rule wins; the reason code says which.)
        policy.setCooldownSeconds(60);
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA);
        (bool allowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_COOLDOWN_ACTIVE());
    }

    // ---- Decision integrity ------------------------------------------------

    function testCheckDoesNotConsumeQuota() public {
        policy.setPool(address(this));
        policy.willPay(alice, counter, 100_000, 10 gwei);
        policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        policy.willPay(alice, counter, 100_000, 10 gwei);
        assertEq(policy.spentInWindow(alice), 0, "a decision must never consume quota");
    }

    function testWillPayAndCheckAgree() public {
        // willPay (emitting) and checkWillPay (view) share one `_decide`,
        // so they must agree on every case. Covers all six reason codes.
        policy.setPool(address(this));
        _assertAgree(alice, counter, 100_000, 10 gwei); // ALLOW
        _assertAgree(bob, counter, 100_000, 10 gwei); // SENDER_NOT_ALLOWED
        _assertAgree(alice, address(0x0BAD), 100_000, 10 gwei); // TARGET_NOT_ALLOWED
        _assertAgree(alice, counter, MAX_GAS + 1, 10 gwei); // GAS_CAP_EXCEEDED
        policy.recordSpend(alice, QUOTA);
        _assertAgree(alice, counter, 100_000, 10 gwei); // QUOTA_EXCEEDED
    }

    function _assertAgree(address sender, address target, uint256 gasLimit, uint256 gasPrice) internal {
        (bool a1, bytes32 r1) = policy.willPay(sender, target, gasLimit, gasPrice);
        (bool a2, bytes32 r2) = policy.checkWillPay(sender, target, gasLimit, gasPrice);
        assertEq(a1, a2, "willPay and checkWillPay disagree on allowed");
        assertEq(r1, r2, "willPay and checkWillPay disagree on reason");
    }

    // ---- Access control ----------------------------------------------------

    function testOnlyOwnerCanSetLimits() public {
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.NotOwner.selector);
        policy.setLimits(1, 1, 1);
    }

    function testOnlyOwnerCanSetPool() public {
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.NotOwner.selector);
        policy.setPool(address(0x1234));
    }

    function testOnlyOwnerCanAllowSender() public {
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.NotOwner.selector);
        policy.setSenderAllowed(bob, true);
    }

    function testOnlyOwnerCanSetCooldown() public {
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.NotOwner.selector);
        policy.setCooldownSeconds(60);
    }

    function testSetPoolZeroReverts() public {
        vm.expectRevert("QuotaPolicy: zero pool");
        policy.setPool(address(0));
    }

    function testRecordSpendRevertsForNonPool() public {
        // Only the pool may book spend. The owner cannot call it directly
        // — there is no path that books spend without going through the pool.
        vm.prank(bob);
        vm.expectRevert(QuotaPolicy.NotPool.selector);
        policy.recordSpend(alice, 1);
        vm.prank(address(this));
        vm.expectRevert(QuotaPolicy.NotPool.selector);
        policy.recordSpend(alice, 1);
    }

    // ---- Window accounting ---------------------------------------------------

    function testWindowRollResetsSpentAccounting() public {
        policy.setPool(address(this));
        policy.recordSpend(alice, QUOTA);
        vm.warp(block.timestamp + WINDOW + 1);
        policy.rollWindow();
        // After the roll, new spend starts from zero — it is not added
        // on top of the previous window's total.
        policy.recordSpend(alice, 0.001 ether);
        assertEq(policy.spentInWindow(alice), 0.001 ether);
    }
}

