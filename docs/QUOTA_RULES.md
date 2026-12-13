# QuotaGuard: the rules, one by one

This is the contract a developer reusing QuotaGuard actually needs: what
each rule checks, why it exists, what happens exactly at the boundary,
which test pins it, and what breaks if the rule is removed. Every rule
lives in `src/QuotaPolicy.sol` and is decided in one internal function,
`_evaluate`, shared by the stateful `willPay` the node calls and the
read-only, reason-coded `preview` the guard and the app call. The two
entry points cannot disagree, and `testPreviewDoesNotWriteAndMatchesWillPay`
pins that.

All amounts are in wei unless stated otherwise. The Atlantic deployment
(`deployments/atlantic-2026-12-11.json`) uses a gas cap of 300,000 per
transaction, a worst-case fee cap of 0.006 per transaction, sender
budgets of 0.02 (A) and 0.01 (B) with 25 transactions per epoch each,
and a registry gas-price cap of 20 gwei.

## Determinism first

The decision reads only the signed 8-field `PaymentContext`,
`msg.sender`, two immutables, and this contract's own storage. It reads
no clock, no block number or hash, no native balance, and makes no
external call, so every node reaches the same answer for the same state
and context, at validation time and at execution time. That is checked
two ways:

- `testDecisionIgnoresClockBlockAndBalances`: the same context gets the
  same answer after warping 365 days, rolling a million blocks, and
  changing balances.
- `scripts/check-determinism.py`: disassembles the compiled runtime,
  decodes the solc source map, and rejects any clock, block, balance,
  gas-environment, or external-call opcode whose source range lies in
  `willPay`, `preview`, or their helpers. It also checks that clock and
  block opcodes are absent from the whole runtime. Honest scope: the
  mapping follows the solc source map, so it proves the compiled code
  of the decision functions is clean; the shared dispatcher and ABI
  decoder belong to no single function, but clock and block opcodes do
  not exist anywhere in the runtime at all.

## Reservation inside the decision

An approval immediately reserves the whole worst case,
`gasLimit * maxFeePerGas`, in slots keyed by the sender only. Two
consequences matter:

- Two approvals can never collectively pass a budget, because the spend
  is written by the decision itself, not booked later by an operator.
  There is no check-then-book gap to race.
- Pharos keeps the approved `willPay` write when the target later
  reverts, so a reverting sponsored call still consumes quota
  (`testRevertStillConsumesQuota`). A decline is a plain `false` and
  writes nothing (`testDeclineReservesNothing`).

Only the sender's own slots are written and there is no global counter,
so transactions from different senders stay parallel. Worst-case
reservation is deliberate: the sponsor's exposure is bounded by what
was approved, never by what a call happens to burn. The trade-off is
that a cheap call with a generous gas limit reserves more than it used,
which is why the guard reports the exact reservation before signing.

## Check order

Rules run in this order and the first failing rule wins; its reason code
is what `preview` returns. `willPay` returns `false` for every decline
and never reverts on a policy answer, including a cost overflow.

1. `PAUSED`
2. `SENDER_MISMATCH` (context sender is not `msg.sender`)
3. `WRONG_CHAIN`
4. `NOT_SINGLE_CALL` (zero calls or more than one)
5. `NONZERO_VALUE`
6. `SENDER_NOT_ALLOWED`
7. `TARGET_NOT_ALLOWED`
8. `DATA_TOO_SHORT` (fewer than 4 calldata bytes)
9. `SELECTOR_NOT_ALLOWED`
10. `GAS_LIMIT_ZERO`, then `GAS_CAP_EXCEEDED`
11. `ZERO_MAX_FEE`, then `COST_OVERFLOW`, then `TX_COST_CAP_EXCEEDED`
12. `TX_COUNT_EXCEEDED`
13. `QUOTA_EXCEEDED`

Boundaries are inclusive everywhere: equality passes, one unit more
fails.

## Pause

- **Check:** a paused policy declines everything, before any other rule.
- **Why:** the contract deploys paused. Rules are configured, the
  registry cap is set, the lock is secured, and only then does the owner
  unpause, the same order the organizer runbook uses. It is also the
  emergency stop.
- **Boundary:** boolean, immediate. A paused decline writes nothing.
- **If removed:** a half-configured or unfunded sponsor could start
  approving, and an incident would have no stop short of draining rules
  one sender at a time.
- **Tests:** `testDeploysPausedAndPauseDeclinesWithoutWriting`.

## Structural rules (sender, chain, single call, zero value)

- **Check:** `ctx.sender` must equal `msg.sender`; the chain ID must
  equal the immutable expected chain; exactly one call; zero native
  value. `payerData` is ignored entirely, so encoding somebody else's
  address in it buys nothing.
- **Why:** the node calls `willPay` with `msg.sender` equal to the
  recovered transaction sender, so a direct caller can only ever
  describe itself. That one equality stops sender spoofing. Zero value
  stops a sponsored transaction from also moving the sponsor's funds.
  One call keeps the allowlist meaningful: a batch could smuggle a
  second, unlisted call behind an approved first one.
- **If removed:** spoofed senders spend other people's budgets, and a
  value-carrying call turns gas sponsorship into a transfer.
- **Tests:** `testSenderSpoofAndPayerDataSpoofFail`,
  `testStructuralDeclines`, `testNativeWillPaySelectorIs0x1e0cf379`.

## Sender allowlist with per-sender rules

- **Check:** the sender needs a rule with `allowed` true, its own
  `budgetWei`, and its own `maxTransactions` per epoch.
- **Why:** only activated accounts may spend sponsor funds, and real
  apps do not give every user the same allowance. A power user and a
  trial account get different budgets without touching code.
- **Boundary:** boolean for membership, immediate effect. Rule and
  usage live in separate slots, so repeating a configuration call can
  never hand used quota back, and lowering a budget below current spend
  simply declines the next transaction instead of underflowing.
- **If removed:** anyone could drain the locked funds. This rule is
  what makes the contract a sponsorship policy instead of a faucet.
- **Tests:** `testPerSenderRulesAndUsageAreIndependent`,
  `testReconfigurationCannotRestoreSpend`, `testAdminGuardsAndInvalidRules`.

## Targets and selectors

- **Check:** the call target must be allowlisted, the calldata must
  carry at least a selector, and that selector must be allowlisted for
  that specific target.
- **Why:** the sponsor pays for one application's actions, not for
  arbitrary calls, and not even for every function of an approved
  contract. Multiple targets each keep their own selector list, so
  approving `ping()` on one contract approves nothing anywhere else.
- **Boundary:** boolean, immediate. Three bytes of calldata is
  `DATA_TOO_SHORT`, never a panic.
- **If removed:** sponsored gas could run a token transfer or an admin
  function the sponsor never agreed to pay for.
- **Tests:** `testTargetSelectorAndShortDataDeclines`,
  `testMultipleTargetsHaveIndependentSelectors`.

## Gas cap and worst-case fee cap

- **Check:** `gasLimit` must be nonzero and at most `maxGasLimitPerTx`;
  `maxFeePerGas` must be nonzero; `gasLimit * maxFeePerGas` must not
  overflow and must be at most `maxUpfrontCostPerTx`.
- **Why:** the gas cap bounds one transaction's work, and the fee cap
  bounds its price. A small gas limit at an absurd fee is still a large
  reservation, so capping only gas would leave a hole. The overflow
  case declines cleanly instead of reverting, because a reverting
  `willPay` and a declining one are different signals to the node.
- **Boundary:** exactly 300,000 gas passes, 300,001 fails. A worst case
  exactly at the cap passes, one wei more fails.
- **If removed:** one transaction could reserve a sender's whole epoch
  budget, or worse, wrap the multiplication into a tiny reservation.
- **Tests:** `testGasCapBoundaryExactPassesOneMoreFails`,
  `testZeroOverflowAndUpfrontCapBoundaries`.

## Transaction count per epoch

- **Check:** approvals already used this epoch must be below the
  sender's `maxTransactions`.
- **Why:** budget alone does not bound burst volume when each call is
  cheap. A count does, without reading any clock.
- **Boundary:** the 25th approval passes, the 26th is
  `TX_COUNT_EXCEEDED` even with budget left.
- **If removed:** a scripted sender could fire thousands of dust
  transactions inside one epoch.
- **Tests:** `testTransactionCountReplacesCooldown`.

## Budget

- **Check:** the worst case must fit in `budgetWei - spentWei`, written
  as a subtraction so a lowered budget or a huge reservation can never
  overflow into an approval.
- **Why:** this is the quota itself, the graded claim of the project.
- **Boundary:** spend plus cost exactly equal to the budget passes; one
  wei more is `QUOTA_EXCEEDED`. Cumulative reservations are checked
  against the running total, so splitting a drain into many small calls
  changes nothing.
- **If removed:** the first active sender spends until the registry
  lock is gone.
- **Tests:** `testBudgetBoundaryExactReservesOneWeiMoreFails`,
  `testCumulativeReservationsCannotPassBudget`,
  `testFuzzInclusiveBudget` (256 fuzz runs over budget and gas limit).

## Epochs instead of time windows

`advanceEpoch()` is one owner call, O(1) for any number of senders. Old
usage stays in storage but is ignored because its epoch differs, and
the next approval overwrites only that sender's slots (lazy reset).
`usageOf` reads the current epoch without forcing a storage write.

Honest trade-offs versus a wall-clock design, accepted on purpose:

- Quotas no longer refill by themselves. The owner advances an epoch
  when a new allowance period should begin, which is one cheap
  transaction and can be automated off-chain on any schedule.
- There is no time spacing between transactions, only the per-epoch
  count.
- `willPay` does not recheck solvency. SponsorRegistry owns the locked
  balance and the water-level admission before inclusion; reading it in
  the policy would add an external, balance-dependent input to a
  decision that must be deterministic. Budgets here, and floors in
  FairShare, are accounting bounds, not a solvency proof: the operator
  must sum every sender budget, or every campaign commitment across
  every epoch that may run, and keep that total inside the lock.

Tests: `testEpochRotationLazilyResetsEverySender`.

## SponsorRegistry lifecycle

The registry is the pot; there is no separate pool contract. The full
cycle lives in the policy, so funds locked for this sponsor can never
be trapped:

- `setVaultMaxGasPrice(priceWei)`: sets this sponsor's registry cap.
  Call it before any lock; raising the cap also raises the water level.
  The Atlantic cap is 20 gwei, double the live 10 gwei price, so a price
  move does not start rejecting honest transactions.
- `fundAndLock()`: the owner locks native funds for this sponsor. An
  organizer can fund the same payer directly through
  `SponsorRegistry.lockFor(policy)`, and those funds exit through the
  same path (`testOrganizerCanLockDirectlyAndFundsStillExit`).
- `lockedBalance()` and `vaultStatus()`: locked amount, cap, pending
  exit, exit-ready block, and the withdraw delay (256 blocks on
  Atlantic), in one read. This is what the monitor and the app show.
- `requestVaultExit()`: starts the registry full-exit path with the
  exact locked amount read at call time, leaving no remainder behind.
  Sponsorship stops while an exit is pending, which is registry
  behaviour, so pause first if the exit is planned.
- `claimVaultExit()`: after the delay, claims and immediately forwards
  every native wei the contract holds to the owner.
- `sweep(to)` and a payable `receive()`: direct transfers and claim
  payouts always have a way out.

Tests: `testRegistryCapLockStatusFullExitAndClaim` (cap, lock, status,
full exit, claim before the delay reverts, claim after 256 blocks
returns everything), `testReceiveAndSweepPreventDirectFundsBeingTrapped`,
`testExitWithNothingLockedReverts`.

## Trust assumptions (stated, not hidden)

- The owner is the sponsor. The owner can set rules, targets, selectors,
  and limits, advance epochs, pause, and run the registry lifecycle.
  Every one of those emits an event, and none of them can approve a
  single transaction that breaks the rules: there is no override path
  in `_evaluate`. Ownership itself moves in two steps
  (`testTwoStepOwnership`), so a typo cannot hand the policy to a dead
  address.
- The owner decides when epochs advance in this policy. A sponsor who
  never advances one has a lifetime quota, which is a legitimate
  configuration, but users should know which one they are under.
  FairShare differs: a campaign signer can advance its campaign epoch
  without the owner, so a FairShare commitment bounds reservations per
  epoch, not a lifetime total across epochs.
- The owner is custodial over locked funds. Exit and sweep are owner
  calls, and claim proceeds go to the owner even when an organizer or
  another account funded the payer through `lockFor`. The safety of a
  lock therefore rests on the owner key, not on the account that paid
  for the lock.
- Worst-case reservation means the sum of budgets can exceed what a
  lock would pay out in actual gas. Size the lock for the registry
  water level first, then keep total budgets sane against it.
- Testnet only. The parameters here are sized for the challenge pack
  wallets and the Counter target, not for mainnet money.

## Tuning for your own app

Every parameter is an environment variable in `script/Deploy.s.sol`
(see `.env.example`), so tuning never means editing contract code. A
starting point: set the gas cap to the most expensive legitimate call
plus the `willPay` frame (a standalone live estimate of 146,521 gas
for a sender's first approval in an epoch, recorded in the
`live-evidence/` dry run), the fee cap to that gas cap times
your registry cap, each budget to the transactions one user should get
per epoch times their typical worst case, and the count to the burst
you are willing to absorb. Advance epochs from a small scheduled job if
you want daily allowances without putting a clock in the contract.
