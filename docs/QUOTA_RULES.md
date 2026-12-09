# QuotaGuard — quota rules, one by one

This is the contract a developer reusing QuotaGuard actually needs: what
each rule checks, why it exists, what happens exactly at the boundary, how
to test it, and what breaks if the rule is removed. All six rules live in
`src/QuotaPolicy.sol` and are decided in one function, `_decide`, so the
emitting `willPay` and the read-only `checkWillPay` (used by the Preflight
Guard) can never disagree — see `testWillPayAndCheckAgree`.

All amounts are in wei unless stated otherwise. The challenge defaults
(see `script/Deploy.s.sol`) are: `maxGasPerTx = 200,000`,
`quotaPerSender = 0.01 ether` (0.01 PHRS) per window,
`windowSeconds = 86,400` (1 day), `cooldownSeconds = 0` (no cooldown).

## Check order

Rules are evaluated in this order and the first failing rule wins; its
reason code is returned and emitted in the `Decision` event. The order
matters: a sender who is both cooling down and at quota gets
`COOLDOWN_ACTIVE`, not `QUOTA_EXCEEDED` (see `testCooldownCheckOrder`).

1. Sender allowlist — `SENDER_NOT_ALLOWED`
2. Target allowlist — `TARGET_NOT_ALLOWED`
3. Per-transaction gas cap — `GAS_CAP_EXCEEDED`
4. Per-sender cooldown — `COOLDOWN_ACTIVE`
5. Per-sender quota in the current window — `QUOTA_EXCEEDED`
6. Pool balance — `POOL_INSUFFICIENT`

## Rule 1 — Sender allowlist

- **Check:** `allowedSender[sender]` must be true.
- **Why:** only activated accounts may spend sponsor funds. In the
  challenge these are the A/B/C accounts from the address pack; a random
  address must never get a free transaction.
- **Boundary:** there is no partial state — a sender is either allowed or
  not. Removing a sender (`setSenderAllowed(addr, false)`) takes effect
  immediately for the next decision.
- **If removed:** anyone could drain the pool. This is the rule that makes
  the tool a sponsorship policy instead of a public faucet.
- **Tests:** `testDenySenderNotAllowed`, `testOnlyOwnerCanAllowSender`.

## Rule 2 — Target allowlist

- **Check:** `allowedTarget[target]` must be true.
- **Why:** the sponsor pays for one application's transactions, not for
  arbitrary calls. In this project the only allowed target is the Counter
  (the gasless app's contract). A sponsored transaction to any other
  contract — a token transfer, a DEX swap — is denied even if the sender
  has quota left.
- **Boundary:** same as Rule 1, boolean, immediate effect.
- **If removed:** sponsored gas could be spent on anything, including
  moving the sponsor's own funds out through an unrelated contract.
- **Tests:** `testDenyTargetNotAllowed`.

## Rule 3 — Per-transaction gas cap

- **Check:** `gasLimit <= maxGasPerTx`.
- **Why:** quota is measured in worst-case cost (`gasLimit * gasPrice`),
  so one transaction with an absurd gas limit could reserve the whole
  quota — or, if the pool is large, burn it in a single call. The cap
  bounds the damage of any single transaction.
- **Boundary:** inclusive. `gasLimit == maxGasPerTx` is ALLOW;
  `maxGasPerTx + 1` is DENY with `GAS_CAP_EXCEEDED`.
- **If removed:** a single heavy transaction could consume a sender's
  whole window quota, or exhaust a small pool in one go.
- **Tests:** `testDenyGasCapExceeded`, `testAllowAtExactGasCap`.

## Rule 4 — Per-sender cooldown

- **Check:** when `cooldownSeconds > 0`, a sender whose last sponsored
  transaction was less than `cooldownSeconds` ago is denied with
  `COOLDOWN_ACTIVE`. `lastSponsoredAt` is set by `recordSpend`, so it
  tracks paid transactions, not mere checks.
- **Why:** quota alone does not stop bursts. A sender with a large quota
  could still fire many transactions in seconds and empty the pool before
  the monitor (or a human) notices. The cooldown spaces transactions out.
- **Boundary:** `cooldownSeconds = 0` disables the rule (the challenge
  default, so a single honest user is never blocked). With cooldown 60:
  a second transaction at +59s is DENY, at +61s is ALLOW.
- **If removed:** burst draining becomes possible inside one window.
- **Tests:** `testCooldownBlocksBurst`, `testCooldownExpires`,
  `testCooldownZeroByDefault`, `testCooldownCheckOrder`.

## Rule 5 — Per-sender quota in the current window

- **Check:** `spentInWindow[sender] + gasLimit * gasPrice <= quotaPerSender`.
  Cost is worst-case: the gas limit, not the gas actually used. A cheap
  transaction never reserves more than its worst case, and an expensive
  one can never exceed what was checked.
- **Why:** this is the quota itself — the graded claim of the project.
  Without it, an allowlisted sender could spend without limit until the
  pool is empty.
- **Boundary:** inclusive. `spent + cost == quota` is ALLOW; one wei more
  is DENY with `QUOTA_EXCEEDED`.
- **Window:** `windowSeconds` long, starting at `windowStart`. Anyone may
  call `rollWindow()` when the window has expired; it only moves the
  window, it never grants quota. Spend from a previous window never leaks
  into the next one: `recordSpend` resets a sender's total when it lands
  in a new window (see `spentWindow`), and `currentSpent` reads zero for
  an expired window even before anyone calls `rollWindow`. This was a real
  bug once — a rolled window inherited the old spend — and
  `testWindowRollResetsSpentAccounting` pins the fix.
- **If removed:** the pool is drained by the first active sender.
- **Tests:** `testDenyQuotaExceeded`, `testAllowAtExactQuota`,
  `testDenyOneWeiOverQuota`, `testQuotaResetsAfterWindow`,
  `testWindowRollResetsSpentAccounting`.

## Rule 6 — Pool balance

- **Check:** when a pool is set, `address(pool).balance >= gasLimit * gasPrice`.
  When no pool is set yet (`pool == address(0)`), this rule is skipped so
  the policy can be tested before deployment.
- **Why:** a policy that says ALLOW while the pool cannot pay is a lie —
  the sponsored transaction would fail on-chain. The check makes ALLOW
  mean "the money is actually there".
- **Boundary:** `balance == cost` is ALLOW; `cost - 1` wei in the pool is
  DENY with `POOL_INSUFFICIENT`.
- **If removed:** the guard would approve transactions the sponsor cannot
  pay for, and users would see failed sponsored transactions.
- **Tests:** `testDenyPoolInsufficient`, `testAllowWhenPoolFunded`.

## Native entry point — `willPay(PaymentContext)` (selector `0x1e0cf379`)

The policy implements the Pharos-native sponsorship interface
(`src/ISponsor.sol`, verified against ChallengeSponsor on Atlantic).
The node calls this function during `0x53` execution with `msg.sender`
equal to the recovered transaction sender. It is `view`: the policy
records spend only after payment, via the pool's `recordSpend`, so the
decision has no side effects and stays deterministic within a block.

Structural rules enforced before the policy decision (any violation
returns `false`, a decline — not a revert — so an `eth_call` preview
shows it): `ctx.sender` must equal `msg.sender` (a direct caller can
only describe itself — this is what stops the C-spoof in evidence E1);
the chain must match; exactly one call; zero native value (the E2
tamper). The decision itself is `_decide`, shared with the 4-argument
`willPay` and `checkWillPay`, so all three entry points agree — see
`testNativeWillPayAgreesWithCheckWillPay`.

Caveat, documented honestly: the window/cooldown rules read
`block.timestamp`, so a preview taken just before a window rolls can
disagree with the decision at execution time. The Preflight Guard
re-checks immediately before signing, and a deployment that needs
strict preview stability should use cooldown 0 and a long window.
The Atlantic deployment uses cooldown 0 and a 1-day window.

Tests: `test/NativeWillPay.t.sol` (12 tests) — selector, ALLOW, sender
mismatch, wrong chain, multi-call, non-zero value, gas cap, pool
insufficient, quota boundary inclusive, agreement with `checkWillPay`,
adapter alignment + validation.

## What the policy does NOT do

- **It never spends.** `willPay` and `checkWillPay` only decide. A check
  can never consume quota (`testCheckDoesNotConsumeQuota`). The pool
  records spend separately, after payment.
- **The owner cannot approve a single transaction.** There is no override
  path: `setLimits` changes the limits for everyone (emitting
  `LimitsUpdated`), but no function lets the owner approve one transaction
  that breaks the quota. A quota an owner can override per-transaction is
  not a quota (`testOwnerCannotBypassQuota`,
  `testRecordSpendRevertsForNonPool`).
- **Spend is booked even when the sponsored call reverts.** The guide's
  fee rule says an application-level revert still consumes sponsor quota,
  so the operator books the spend after payment regardless of the target
  call's outcome. See `test/FeeRules.t.sol` and evidence case E6.

## Trust assumptions (stated, not hidden)

- The pool owner is the sponsor. The owner can change limits, allowlist
  senders/targets, and withdraw test funds (`SponsorPool.withdraw`, for
  testnet cleanup). Those powers are all events on-chain, and none of them
  can approve a single over-quota transaction.
- Spend is booked by the pool (called by the operator after the protocol
  confirms payment). Booking only *adds* to a sender's spent total — it
  can never grant allowance — so a compromised booker can deny service,
  but cannot mint free gas.
- `block.timestamp` sets the window. On a testnet this is fine; on a
  mainnet deployment a sponsor wanting stricter time would replace it
  with block numbers.
- The `windowInfo` / `remainingQuota` views on `SponsorPool` are what the
  monitor and the app read. They use the policy's live `currentSpent`,
  never the raw ledger, for exactly the window-roll reason above.

## Tuning for your own app

Change the four parameters in `script/Deploy.s.sol` (or their env vars
`MAX_GAS_PER_TX`, `QUOTA_PER_SENDER_WEI`, `WINDOW_SECONDS`,
`COOLDOWN_SECONDS`) and redeploy. A starting point for a real app: set
the quota to the cost of the number of transactions one user should get
per day (`quota = txCount * typicalGas * gasPrice`), the gas cap to the
most expensive legitimate call your app makes, and a cooldown of a few
seconds to stop bursts. Do not raise the quota above what the pool holds:
`pool balance >= quota * number of active senders` is the funding rule
that keeps ALLOW honest.
