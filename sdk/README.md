# QuotaGuard SDK

A small TypeScript client for teams sponsoring gas through QuotaGuard on
Pharos. One rule shapes it: **never reimplement the policy.** Every
verdict comes from the deployed contract's own `preview()`, which shares
a single decision function with `willPay()`, so an app built on this SDK
cannot drift from the contract that will actually judge its sponsored
transactions.

It holds no key and signs nothing. A browser wallet cannot sign a raw
type 0x53 digest through the standard provider API, and no library
should ask for a key to work around that. What you get back is the exact
envelope and the exact 32 bytes your sender signs offline.

## Run it first

```sh
forge build                 # repository root, once
npm --prefix sdk ci
npm --prefix sdk test       # digest vectors, planner, real contract on Anvil
npm --prefix sdk run example
npm --prefix sdk run test:fairshare      # 28 FairShare checks, real contract
npm --prefix sdk run example:fairshare   # a second team, campaign start to finish
npm --prefix sdk run example:second-team # your own numbers, timed, to ALLOW
```

The example is a second team adopting the policy start to finish: a game
studio sponsoring quest claims and marketplace listings, on a disposable
local chain. It sizes budgets against a lock, configures the real
compiled contract through the SDK's unsigned plan, previews, prepares an
envelope, surfaces five declines with their fixes, meters the contract's
own logs, and turns an epoch. It asserts as it goes and exits non-zero on
any failure, and it labels the one place Anvil cannot follow Pharos: the
native 0x53 envelope itself.

## FairShare: the campaign path, and the deployed address

FairSharePolicy is deployed on Atlantic at
`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, source verified, funded with
45 PROS locked at a 2 gwei registry cap, two campaigns configured: one
product-sized by this SDK's own planner (100 users) and one sized so every
boundary is reachable exactly, and proven through its own sponsor in
fifteen verified evidence steps and a forty-six-step campaign 1 draw by
five disclosed team test wallets and one independent outside tester, Maskur, on
campaign 1 from a wallet of his own, locked 44.994981624 PROS,
campaign 1 enrolled 6 of 100 in epoch 1, Counter 50. It is the contract this entry
stands on; the
earlier QuotaPolicy below stays as predecessor and fallback, paused with
0 locked.

```ts
import { JsonRpcProvider } from "ethers";
import { ATLANTIC } from "quotaguard-sdk";
import { ATLANTIC_FAIR_SHARE, FairShareClient, issueVoucher, planCampaign, planLock }
  from "quotaguard-sdk/fairshare";

const provider = new JsonRpcProvider(ATLANTIC.rpcUrl);
const fair = new FairShareClient(ATLANTIC_FAIR_SHARE, provider);
const campaign = await fair.campaign(1n);        // amounts, slots, commitment
const standing = await fair.standing(1n, sender); // floor left, surplus, bucket

// Sizing, before anyone asks for money: 40 PROS of water level at a 2 gwei
// cap, 41 with the organizers' own margin, against about 410 at 20 gwei.
const plan = planCampaign({ users: 100n, guaranteedActionsEach: 5n,
  surplusActionsEach: 5n, surplusActionsTotal: 200n,
  upfrontPerActionWei: 250_000n * 1_200_000_000n, maxTransactionsPerSender: 20n });
const lock = planLock({ maxGasPriceWei: 2_000_000_000n,
  expectedTransactions: 500n, settledFeePerTransactionWei: 60_000n * 1_000_000_000n });

// One backend signature per user per epoch. issueVoucher takes your own
// signer object and asks it for one EIP-712 signature; this library never
// sees a key. The 384 bytes it returns ride in payerData and stand for the
// epoch, so nobody is onboarded on chain and your backend is never in the
// hot path.
const { payerData } = await issueVoucher(backendSigner, ATLANTIC_FAIR_SHARE, voucher);
const verdict = await fair.preview({ sender, to, data, gasLimit: 250_000n,
  maxFeePerGas: 1_200_000_000n, payerData });
// verdict names the floor and surplus split to the wei, and every one of
// the 28 reason codes carries the fix and who can act on it.
```

The five standing vouchers for the deployed evidence campaign were issued
with exactly this `issueVoucher`, and the deployed bytecode judges them in
`scripts/preview-fairshare-live.py`. That is the SDK and the chain agreeing
in public, not a sample that only runs on a laptop.

## The app path (the earlier QuotaPolicy)

```ts
import { JsonRpcProvider } from "ethers";
import { ATLANTIC, QuotaGuardClient } from "quotaguard-sdk" // npm install file:../sdk, or import sdk/dist/quotaguard.js;

const sdk = new QuotaGuardClient(new JsonRpcProvider(ATLANTIC.rpcUrl));

const verdict = await sdk.preview({
  sender, to: yourContract, data: encodedCall,
  gasLimit: 200_000n, maxFeePerGas: 10_000_000_000n,
});
if (!verdict.allowed) show(verdict.reason, verdict.meaning, verdict.fix);

// Or in one step: an envelope exists only on ALLOW, and a decline
// throws with the reason and the fix instead of building a transaction
// the sponsor already refused.
const { envelope, digest } = await sdk.prepareSponsored(call);
```

Re-preview right before signing. The decision is deterministic for a
given state, but the state can move: another approval, an epoch turn, a
pause.

Every reason code carries a meaning, a fix, and a retry class (`now`,
`next-epoch`, `after-config`, `never-this-shape`), so a user interface
can say "your epoch budget is spent, it refills when the operator turns
the epoch" instead of showing a raw failure. The test suite checks the
table against all 17 contract constants, so a code can never ship
unexplained.

## The operator path

- `planBudgets(...)` sizes one epoch of sender budgets against the
  registry lock before anyone signs anything. The contract has no
  aggregate cap, on purpose and stated in `docs/QUOTA_RULES.md`; this is
  where that trust assumption becomes arithmetic. It reports epoch
  exposure, headroom, whether money or count binds first for each
  sender, and it says so loudly when budgets exceed the lock, when a
  budget cannot afford one typical call, or when the per-transaction cap
  could drain a whole epoch in one envelope.
- `sdk.planConfiguration(...)` returns configuration as unsigned
  transactions in safe order, limits, targets, selectors, then sender
  rules, for the operator's own signer. It never touches the pause
  switch: unpausing belongs after the registry lock is read back, as its
  own deliberate step.
- `sdk.state()`, `sdk.senderStatus(address)` (including whole typical
  calls left, by money and by count), `sdk.reservations(fromBlock)` for
  metering from `QuotaReserved` logs, and `sdk.advanceEpochCall()` for
  the one cheap call that refills everyone at once.

Metering honesty: reservations are worst cases, `gasLimit *
maxFeePerGas`, because that is what the budget must hold. Settled fees
live in receipts. If your budgets feel tight, that gap is why, and
`planBudgets` is where you see it before your users do.

## The digest, and why you can trust it

`senderDigest()` builds keccak256 of `0x53` and the RLP envelope in the
starter kit's field order with canonical integer encoding. The tests pin
it to vectors produced by the Pharos starter kit encoder itself,
including a tip, a nonzero nonce, and nonempty payerData, so the SDK
cannot quietly drift from the envelope the node accepts. Access lists
are empty: the policy decision never reads one.

## Limits, stated plainly

Trust limits, the same three the main README states. A campaign signer can
call `advanceCampaignEpoch` itself, so a commitment is a per-epoch ceiling,
not a campaign total: a leaked signer can spend it, advance the epoch, and
repeat, and on the Atlantic deployment one signer serves both campaigns, so
a leaked key reaches both. The owner is fully custodial over organizer
funds, since exit and sweep are owner-only and claim proceeds go to the
owner whoever funded through `lockFor`, so the security of the lock is the
security of one owner key. The floor guarantee is accounting, not
solvability: `willPay` reserves inside the per-epoch commitment without
reading the locked balance, so solvency holds only while the operator sums
every campaign and every epoch the signer may open against that balance,
with `campaignCommitment` publishing the per-epoch worst case to sum from.

- No signing, no broadcast, no key handling, by design.
- `preview()` is the policy's answer, not the registry's. A real
  sponsored transaction also needs a lock that satisfies
  SponsorRegistry admission, which is the registry's to state. Check
  `sdk.state().vault` before promising users anything.
- FairShare is live and funded at a 2 gwei cap, so a live preview answers
  from real state, voucher and epoch included; the earlier QuotaPolicy
  stays paused with 0 locked at 20 gwei and answers PAUSED. Point a client
  at your own deployment, as the examples do, and nothing else changes.
