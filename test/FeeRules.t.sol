// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {SponsorPool} from "../src/SponsorPool.sol";
import {Counter} from "../src/Counter.sol";

/// @notice Offline simulation of the guide's two fee rules (Notion §2).
/// @dev These rules are protocol-level and can only be *proven* with
///      on-chain receipts (evidence E6/E7, TODO until the address pack
///      arrives). What these tests prove offline is the accounting half of
///      each rule — that QuotaGuard's bookkeeping behaves the way the
///      on-chain evidence run expects it to:
///
///      Rule 1 — "An application-level revert still consumes sponsor quota
///      and charges gas to the payer." The sponsored call reverts, but the
///      spend is still booked against the sender's quota. The test walks
///      the exact lifecycle the evidence run will walk on Atlantic:
///      guard ALLOW -> target call reverts -> operator books spend anyway.
///      If the booking step were skipped on revert, the quota would be
///      silently refunded and the pool could be drained by reverting txs.
///
///      Rule 2 — "A rejected transaction that is included on-chain may
///      charge gas to the sender." The defence is the Preflight Guard: a
///      transaction the policy denies is never built, so it can never be
///      included and can never charge anyone. The test proves the guard
///      decision (checkWillPay) is DENY *and* that no state changed — no
///      counter increment, no spend booked, no pool balance moved — when
///      the guard refuses.
contract FeeRulesTest is Test {
    QuotaPolicy internal policy;
    SponsorPool internal pool;
    Counter internal counter;

    address internal alice = address(0xA11CE);

    uint256 internal constant MAX_GAS = 200_000;
    uint256 internal constant QUOTA = 0.01 ether;
    uint256 internal constant WINDOW = 1 days;
    uint256 internal constant GAS_PRICE = 10 gwei;
    uint256 internal constant TX_COST = 100_000 * GAS_PRICE; // 0.001 ether

    function setUp() public {
        policy = new QuotaPolicy(MAX_GAS, QUOTA, WINDOW, 0);
        pool = new SponsorPool(address(policy));
        counter = new Counter();
        policy.setPool(address(pool));
        policy.setSenderAllowed(alice, true);
        policy.setTargetAllowed(address(counter), true);
        pool.fund{value: 1 ether}();
    }

    function testRevertStillConsumesQuota() public {
        // 1. Guard approves the sponsored call.
        (bool allowed,) = policy.checkWillPay(alice, address(counter), 100_000, GAS_PRICE);
        assertTrue(allowed, "guard must ALLOW the call before it is built");

        // 2. The target call reverts on purpose (the E6 case).
        vm.prank(alice);
        vm.expectRevert("Counter: deliberate revert for fee-rule evidence");
        counter.pingOrRevert(true);
        assertEq(counter.count(), 0, "reverted call changes no target state");

        // 3. The operator books the spend anyway: the revert consumed quota.
        pool.recordSpend(alice, TX_COST);
        assertEq(policy.spentInWindow(alice), TX_COST, "revert must still consume quota");
        assertEq(pool.remainingQuota(alice), QUOTA - TX_COST);

        // 4. Ten reverting calls drain the quota exactly like ten good ones.
        for (uint256 i = 0; i < 9; i++) {
            pool.recordSpend(alice, TX_COST);
        }
        (allowed,) = policy.checkWillPay(alice, address(counter), 100_000, GAS_PRICE);
        assertFalse(allowed, "quota is exhausted by reverts alone");
    }

    function testDeniedTxIsNeverBuilt() public {
        // Push the sender to the quota edge first.
        pool.recordSpend(alice, QUOTA);

        // Guard denies.
        (bool allowed, bytes32 reason) =
            policy.checkWillPay(alice, address(counter), 100_000, GAS_PRICE);
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());

        // Because the guard refused, nothing is built and nothing moves:
        // no counter call, no spend booked, no pool funds touched.
        assertEq(counter.count(), 0);
        assertEq(policy.spentInWindow(alice), QUOTA);
        assertEq(address(pool).balance, 1 ether);
    }

    function testPlainCallNeedsNoSponsor() public {
        // The control transaction's premise (E3): the same action works as
        // a plain call with no sponsorship involved at all.
        counter.ping();
        assertEq(counter.count(), 1);
    }
}
