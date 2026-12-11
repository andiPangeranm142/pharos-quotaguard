// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {Counter} from "../src/Counter.sol";
import {ISponsor} from "../src/ISponsor.sol";
import {MockSponsorRegistry} from "./QuotaPolicy.t.sol";

/// @notice Stateful campaign against the deployed policy source, plus
///         storage write-set proofs. The unit suite pins each boundary
///         once; this file asks whether the guarantees survive arbitrary
///         sequences of approvals, declines, pauses, and epoch turns,
///         and whether an approval really writes nothing beyond the
///         sender's own three usage slots. That write set is the
///         parallelism claim: two senders can be judged at the same time
///         only if their approvals touch disjoint storage.
contract QuotaHandler is Test {
    uint256 internal constant CHAIN_ID = 688689;

    QuotaPolicy public policy;
    Counter public counter;
    Counter public secondTarget;
    address[4] public actors;

    // Ghost ledger for the current epoch, maintained only from observed
    // willPay return values. If the contract and this ledger ever
    // disagree, an invariant below fails.
    mapping(address => uint256) public ghostSpent;
    mapping(address => uint256) public ghostTransactions;
    mapping(address => uint256) public ghostEpoch;
    uint256 public approvals;
    uint256 public declines;
    uint256 public epochTurns;

    constructor(QuotaPolicy policy_, Counter counter_, Counter secondTarget_, address[4] memory actors_) {
        policy = policy_;
        counter = counter_;
        secondTarget = secondTarget_;
        actors = actors_;
    }

    function _context(address sender, address to, bytes memory data, uint64 gasLimit, uint256 maxFee, uint256 value)
        internal
        pure
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: to, value: value, data: data});
        ctx = ISponsor.PaymentContext({
            chainId: CHAIN_ID,
            sender: sender,
            nonce: 0,
            gasLimit: gasLimit,
            maxFeePerGas: maxFee,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: ""
        });
    }

    /// @dev One sponsorship attempt, honest or hostile. The variant byte
    ///      mixes clean calls with a foreign selector, one wei of value,
    ///      a foreign target, and a second listed target, so declines
    ///      interleave with approvals in every campaign. Before the real
    ///      call, preview must give the same verdict willPay then gives:
    ///      the dry answer and the live answer share one decision
    ///      function, and this asserts that on every single step.
    /// Clean traffic against the two listed targets, so budgets and
    /// counts are actually pressed instead of mostly declined.
    function attemptClean(uint256 actorSeed, uint64 gasLimit, uint256 maxFee, bool second) public {
        attempt(actorSeed, gasLimit, maxFee, second ? 4 : 0);
    }

    /// Envelopes clustered on the caps: gas at or one past 300000, fees
    /// that put the worst case near the per-transaction ceiling.
    function attemptBoundary(uint256 actorSeed, uint8 gasDice, uint256 maxFee) public {
        uint64 gasLimit = gasDice % 3 == 0 ? 300_000 : gasDice % 3 == 1 ? 300_001 : 299_999;
        attempt(actorSeed, gasLimit, bound(maxFee, 15 gwei, 25 gwei), 0);
    }

    function attempt(uint256 actorSeed, uint64 gasLimit, uint256 maxFee, uint8 variant) public {
        address sender = actors[bound(actorSeed, 0, 3)];
        gasLimit = uint64(bound(uint256(gasLimit), 1, 400_000));
        maxFee = bound(maxFee, 1, 40 gwei);

        address to = address(counter);
        bytes memory data = abi.encodeCall(Counter.ping, ());
        uint256 value = 0;
        uint256 shape = variant % 6;
        if (shape == 1) data = hex"deadbeef";
        if (shape == 2) value = 1;
        if (shape == 3) to = address(policy);
        if (shape == 4) to = address(secondTarget);
        if (shape == 5) data = abi.encodeCall(Counter.pingOrRevert, (true));

        ISponsor.PaymentContext memory ctx = _context(sender, to, data, gasLimit, maxFee, value);

        vm.prank(sender);
        (bool previewAllowed,, uint256 upfront,,,) = policy.preview(ctx);
        vm.prank(sender);
        bool approved = policy.willPay(ctx);
        assertEq(approved, previewAllowed, "preview and willPay disagreed");

        if (approved) {
            uint256 epoch = policy.currentEpoch();
            if (ghostEpoch[sender] != epoch) {
                ghostEpoch[sender] = epoch;
                ghostSpent[sender] = 0;
                ghostTransactions[sender] = 0;
            }
            // The reservation preview quoted is the reservation taken.
            assertEq(upfront, uint256(gasLimit) * maxFee, "reservation is not the worst case");
            ghostSpent[sender] += upfront;
            ghostTransactions[sender] += 1;
            approvals += 1;
        } else {
            declines += 1;
        }
    }

    // Administration is rare next to traffic, the way a real sponsor
    // runs: most dice rolls leave the epoch and the switch alone, so
    // budgets have time to fill before a reset can save them.
    function advanceEpoch(uint8 dice) public {
        if (dice % 8 != 0) return;
        policy.advanceEpoch();
        epochTurns += 1;
    }

    function togglePause(uint8 dice) public {
        if (dice % 8 == 0) policy.setPaused(true);
        else if (dice % 8 <= 2) policy.setPaused(false);
    }
}

contract QuotaPolicyInvariantTest is Test {
    uint256 internal constant CHAIN_ID = 688689;

    QuotaPolicy internal policy;
    Counter internal counter;
    Counter internal secondTarget;
    QuotaHandler internal handler;
    address[4] internal actors;

    function setUp() public {
        MockSponsorRegistry registry = new MockSponsorRegistry();
        counter = new Counter();
        secondTarget = new Counter();
        policy = new QuotaPolicy(address(registry), CHAIN_ID, 300_000, 0.006 ether);

        actors = [makeAddr("alice"), makeAddr("bob"), makeAddr("carol"), makeAddr("mallory")];
        // Three listed senders with different shapes, one never listed.
        policy.setSenderRule(actors[0], true, 0.02 ether, 25);
        policy.setSenderRule(actors[1], true, 0.01 ether, 5);
        policy.setSenderRule(actors[2], true, 0.003 ether, 2);
        policy.setTargetAllowed(address(counter), true);
        policy.setSelectorAllowed(address(counter), Counter.ping.selector, true);
        policy.setSelectorAllowed(address(counter), Counter.pingOrRevert.selector, true);
        policy.setTargetAllowed(address(secondTarget), true);
        policy.setSelectorAllowed(address(secondTarget), Counter.ping.selector, true);
        policy.setPaused(false);

        handler = new QuotaHandler(policy, counter, secondTarget, actors);
        // The handler drives epochs and the pause switch as owner, so the
        // campaign covers administration interleaved with traffic.
        policy.transferOwnership(address(handler));
        vm.prank(address(handler));
        policy.acceptOwnership();

        targetContract(address(handler));
    }

    function _ghost(address sender) internal view returns (uint256 spent, uint256 transactions) {
        if (handler.ghostEpoch(sender) != policy.currentEpoch()) return (0, 0);
        return (handler.ghostSpent(sender), handler.ghostTransactions(sender));
    }

    /// No sequence of approvals, declines, pauses, or epoch turns ever
    /// reserves one wei beyond a sender's budget.
    function invariant_budgetNeverExceeded() public view {
        for (uint256 i = 0; i < 4; i++) {
            (, uint256 budget,) = policy.senderRules(actors[i]);
            (, uint256 spent,,) = policy.usageOf(actors[i]);
            assertLe(spent, budget, "budget exceeded");
        }
    }

    /// The same for the transaction count, the burst ceiling.
    function invariant_countNeverExceeded() public view {
        for (uint256 i = 0; i < 4; i++) {
            (,, uint256 maxTransactions) = policy.senderRules(actors[i]);
            (,,, uint256 transactions) = policy.usageOf(actors[i]);
            assertLe(transactions, maxTransactions, "count exceeded");
        }
    }

    /// On-chain usage is exactly the sum of observed approvals in the
    /// current epoch: nothing leaks in from declines, pauses, or other
    /// senders, and an epoch turn resets every sender at once. Spend can
    /// therefore only grow inside an epoch, one quoted reservation at a
    /// time.
    function invariant_usageEqualsObservedApprovals() public view {
        for (uint256 i = 0; i < 4; i++) {
            (, uint256 spent,, uint256 transactions) = policy.usageOf(actors[i]);
            (uint256 ghostSpent, uint256 ghostTransactions) = _ghost(actors[i]);
            assertEq(spent, ghostSpent, "spend drifted from observed approvals");
            assertEq(transactions, ghostTransactions, "count drifted from observed approvals");
        }
    }

    /// The unlisted sender is never sponsored, whatever the sequence.
    function invariant_unlistedSenderNeverSponsored() public view {
        (, uint256 spent,, uint256 transactions) = policy.usageOf(actors[3]);
        assertEq(spent, 0, "unlisted sender spent quota");
        assertEq(transactions, 0, "unlisted sender was approved");
    }
}

/// @notice Storage write-set and never-reverts proofs, measured with
///         Foundry's access recorder against the real contract.
contract QuotaPolicyWriteSetTest is Test {
    uint256 internal constant CHAIN_ID = 688689;
    // _usage is storage slot 6 in the deployed layout; the live scripts
    // derive the same slots and confirm them against Atlantic on every
    // run (scripts/preview-live.py).
    uint256 internal constant USAGE_SLOT = 6;

    QuotaPolicy internal policy;
    Counter internal counter;
    address internal alice = makeAddr("alice");
    address internal bob = makeAddr("bob");

    function setUp() public {
        MockSponsorRegistry registry = new MockSponsorRegistry();
        counter = new Counter();
        policy = new QuotaPolicy(address(registry), CHAIN_ID, 300_000, 0.006 ether);
        policy.setSenderRule(alice, true, 0.02 ether, 25);
        policy.setSenderRule(bob, true, 0.01 ether, 25);
        policy.setTargetAllowed(address(counter), true);
        policy.setSelectorAllowed(address(counter), Counter.ping.selector, true);
        policy.setPaused(false);
    }

    function _ctx(address sender, uint64 gasLimit, uint256 maxFee)
        internal
        view
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: address(counter), value: 0, data: abi.encodeCall(Counter.ping, ())});
        ctx = ISponsor.PaymentContext({
            chainId: CHAIN_ID,
            sender: sender,
            nonce: 0,
            gasLimit: gasLimit,
            maxFeePerGas: maxFee,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: ""
        });
    }

    function _usageSlots(address sender) internal pure returns (bytes32[3] memory slots) {
        uint256 base = uint256(keccak256(abi.encode(sender, USAGE_SLOT)));
        slots = [bytes32(base), bytes32(base + 1), bytes32(base + 2)];
    }

    function _writesOf(address sender, ISponsor.PaymentContext memory ctx)
        internal
        returns (bool approved, bytes32[] memory writes)
    {
        vm.record();
        vm.prank(sender);
        approved = policy.willPay(ctx);
        (, writes) = vm.accesses(address(policy));
    }

    /// An approval writes the sender's three usage slots and nothing
    /// else in the policy: no global counter, no target bookkeeping, no
    /// other sender. This is the parallelism claim, measured.
    function testApprovalWritesOnlyTheSenderUsageSlots() public {
        (bool approved, bytes32[] memory writes) = _writesOf(alice, _ctx(alice, 200_000, 10 gwei));
        assertTrue(approved);
        bytes32[3] memory mine = _usageSlots(alice);
        assertGt(writes.length, 0, "approval wrote nothing");
        for (uint256 i = 0; i < writes.length; i++) {
            assertTrue(
                writes[i] == mine[0] || writes[i] == mine[1] || writes[i] == mine[2],
                "approval wrote outside the sender usage slots"
            );
        }
    }

    /// Two senders, disjoint write sets. Judged in either order, or at
    /// the same time, neither approval can see or block the other.
    function testDifferentSendersHaveDisjointWriteSets() public {
        (, bytes32[] memory aliceWrites) = _writesOf(alice, _ctx(alice, 200_000, 10 gwei));
        (, bytes32[] memory bobWrites) = _writesOf(bob, _ctx(bob, 200_000, 10 gwei));
        for (uint256 i = 0; i < aliceWrites.length; i++) {
            for (uint256 j = 0; j < bobWrites.length; j++) {
                assertTrue(aliceWrites[i] != bobWrites[j], "senders share a storage slot");
            }
        }
    }

    /// A decline is an answer with no side effects: zero storage writes
    /// for an over-cap call, an unlisted sender, and a paused policy.
    function testDeclinesWriteNothing() public {
        (bool approved, bytes32[] memory writes) = _writesOf(alice, _ctx(alice, 300_001, 10 gwei));
        assertFalse(approved);
        assertEq(writes.length, 0, "gas-cap decline wrote storage");

        address mallory = makeAddr("mallory");
        (approved, writes) = _writesOf(mallory, _ctx(mallory, 200_000, 10 gwei));
        assertFalse(approved);
        assertEq(writes.length, 0, "unlisted decline wrote storage");

        policy.setPaused(true);
        (approved, writes) = _writesOf(alice, _ctx(alice, 200_000, 10 gwei));
        assertFalse(approved);
        assertEq(writes.length, 0, "paused decline wrote storage");
    }

    /// Lowering a budget below what is already spent stops approvals
    /// cleanly instead of overflowing into one, and raising it again
    /// resumes from the real spend, never from zero.
    function testFuzz_LoweredBudgetNeverApprovesPastSpend(uint256 lowered) public {
        vm.prank(alice);
        assertTrue(policy.willPay(_ctx(alice, 200_000, 10 gwei))); // 0.002 spent
        lowered = bound(lowered, 1, 0.002 ether);
        policy.setSenderRule(alice, true, lowered, 25);
        vm.prank(alice);
        (bool allowed, bytes32 reason,,,,) = policy.preview(_ctx(alice, 100_000, 10 gwei));
        assertFalse(allowed);
        assertEq(reason, policy.REASON_QUOTA_EXCEEDED());
        policy.setSenderRule(alice, true, 0.02 ether, 25);
        (, uint256 spent,,) = policy.usageOf(alice);
        assertEq(spent, 0.002 ether, "reconfiguration restored used quota");
    }

    /// Every decline is a return value, never a revert, for arbitrary
    /// envelopes: any gas limit, any fee including overflow shapes, any
    /// value, any calldata, any target, any chain. A node asking this
    /// policy always gets an answer it can act on.
    function testFuzz_WillPayNeverReverts(
        uint64 gasLimit,
        uint256 maxFee,
        uint256 value,
        bytes calldata data,
        address to,
        uint256 chainId,
        uint8 callCount
    ) public {
        uint256 n = bound(uint256(callCount), 0, 3);
        ISponsor.Call[] memory calls = new ISponsor.Call[](n);
        for (uint256 i = 0; i < n; i++) {
            calls[i] = ISponsor.Call({to: to, value: value, data: data});
        }
        ISponsor.PaymentContext memory ctx = ISponsor.PaymentContext({
            chainId: chainId,
            sender: alice,
            nonce: 0,
            gasLimit: gasLimit,
            maxFeePerGas: maxFee,
            effectivePriorityFeePerGas: maxFee,
            calls: calls,
            payerData: data
        });
        vm.prank(alice);
        bool answer = policy.willPay(ctx); // reaching the next line is the proof
        if (answer) {
            // An approval under fuzz still respects every cap.
            (, uint256 spent,, uint256 transactions) = policy.usageOf(alice);
            assertLe(spent, 0.02 ether);
            assertLe(transactions, 25);
            assertEq(chainId, CHAIN_ID);
            assertEq(n, 1);
            assertEq(value, 0);
        }
    }
}
