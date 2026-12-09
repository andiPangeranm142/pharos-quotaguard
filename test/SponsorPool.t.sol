// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {SponsorPool} from "../src/SponsorPool.sol";

/// @notice Foundry tests for SponsorPool accounting and access control.
/// @dev No network needed. The pool is the money; its tests prove that
///      funds move only where the policy and the owner allow, and that the
///      quota accounting the monitor reads is exact.
contract SponsorPoolTest is Test {
    QuotaPolicy internal policy;
    SponsorPool internal pool;

    address internal alice = address(0xA11CE);
    address internal bob = address(0xB0B);
    address internal counter = address(0xC0FFEE);

    uint256 internal constant MAX_GAS = 200_000;
    uint256 internal constant QUOTA = 0.01 ether;
    uint256 internal constant WINDOW = 1 days;

    function setUp() public {
        policy = new QuotaPolicy(MAX_GAS, QUOTA, WINDOW, 0);
        pool = new SponsorPool(address(policy));
        policy.setPool(address(pool));
        policy.setSenderAllowed(alice, true);
        policy.setTargetAllowed(counter, true);
        pool.fund{value: 1 ether}();
    }

    receive() external payable {}

    function testRemainingQuotaFullAtStart() public view {
        assertEq(pool.remainingQuota(alice), QUOTA);
    }

    function testRemainingQuotaDecreasesWithSpend() public {
        pool.recordSpend(alice, 0.004 ether);
        assertEq(pool.remainingQuota(alice), QUOTA - 0.004 ether);
    }

    function testRemainingQuotaZeroWhenSpent() public {
        pool.recordSpend(alice, QUOTA);
        assertEq(pool.remainingQuota(alice), 0);
    }

    function testRemainingQuotaFullAfterWindow() public {
        pool.recordSpend(alice, QUOTA);
        vm.warp(block.timestamp + WINDOW + 1);
        assertEq(pool.remainingQuota(alice), QUOTA);
    }

    function testSpentInWindowPassthrough() public {
        assertEq(pool.spentInWindow(alice), 0);
        pool.recordSpend(alice, 0.002 ether);
        assertEq(pool.spentInWindow(alice), 0.002 ether);
        vm.warp(block.timestamp + WINDOW + 1);
        assertEq(pool.spentInWindow(alice), 0, "spent reads as 0 after window expiry");
    }

    function testWindowInfoMatchesPolicy() public view {
        (uint256 start, uint256 window, uint256 quota, uint256 maxGas, uint256 cooldown) =
            pool.windowInfo();
        assertEq(start, policy.windowStart());
        assertEq(window, WINDOW);
        assertEq(quota, QUOTA);
        assertEq(maxGas, MAX_GAS);
        assertEq(cooldown, 0);
    }

    function testWithdrawOnlyOwner() public {
        vm.prank(bob);
        vm.expectRevert(SponsorPool.NotOwner.selector);
        pool.withdraw(bob, 0.1 ether);
    }

    function testWithdrawMovesFunds() public {
        uint256 before = address(this).balance;
        pool.withdraw(address(this), 0.4 ether);
        assertEq(address(pool).balance, 0.6 ether);
        assertEq(address(this).balance, before + 0.4 ether);
    }

    function testWithdrawMoreThanBalanceReverts() public {
        vm.expectRevert("SponsorPool: insufficient balance");
        pool.withdraw(address(this), 2 ether);
    }

    function testRecordSpendOnlyPolicyOrOwner() public {
        // Anyone else calling recordSpend reverts: spend can only be
        // booked by the pool's policy or by the sponsor (owner).
        vm.prank(bob);
        vm.expectRevert(SponsorPool.NotPolicy.selector);
        pool.recordSpend(alice, 0.001 ether);
    }

    function testRecordSpendFlowsIntoPolicy() public {
        pool.recordSpend(alice, 0.003 ether);
        assertEq(policy.spentInWindow(alice), 0.003 ether);
        (bool allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertTrue(allowed, "0.003 spent of 0.01 quota still allows a 0.001 tx");
        pool.recordSpend(alice, 0.007 ether);
        (allowed,) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(allowed, "quota fully spent after booking 0.01 total");
    }

    function testFundOnlyOwner() public {
        // bob needs a balance first: without one the call fails with
        // OutOfFunds before the contract's access control is even reached.
        vm.deal(bob, 1 ether);
        vm.prank(bob);
        vm.expectRevert(SponsorPool.NotOwner.selector);
        pool.fund{value: 0.1 ether}();
    }
}
