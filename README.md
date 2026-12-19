# QuotaGuard FairShare: nobody starves

A starvation-proof campaign gas policy deployed on Atlantic, the earlier
quota policy beside it as predecessor and fallback, a preflight guard, a
monitor, an SDK, a 0x53 signer, a
scripted live evidence run, and a minimal gasless app. Built for the
Build Gasless on Pharos Developer Challenge, custom `willPay` policy
track, on Atlantic Testnet (chain ID 688689).

**Author: Andi Pangeran Maulana, cohort_88.** Solo entry. MIT, with the
chain-dictated `src/ISponsor.sol` interface under Apache-2.0; see
`LICENSE`.

## Start here: criteria, evidence, and the read-only check

FairShare is funded and live. The organizer locked 45 PROS for
[`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`](https://atlantic.pharosscan.xyz/address/0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD)
in
[`0x3d828efc82c135e14e3ee8a6a9ea00a328b6071aec3ad9e244b5b9d87312cff0`](https://atlantic.pharosscan.xyz/tx/0x3d828efc82c135e14e3ee8a6a9ea00a328b6071aec3ad9e244b5b9d87312cff0).
The contract is unpaused, the locked balance after sponsor fees is
44.994981624 PROS, campaign 1 stands in epoch 1 with 6 of 100 slots
enrolled, the evidence campaign stands in epoch 2, and the Counter
count is 50.

The Counter is also allowlisted on the organizer's TargetedSponsor at
[`0x78e4F60a08118F57b63f063bAC296cC38a4adA66`](https://atlantic.pharosscan.xyz/address/0x78e4F60a08118F57b63f063bAC296cC38a4adA66), in
[`0x5d99a363dbf77d1d9f92ad6984288b6a21fd4a7c3fffd622308f8f4568c66504`](https://atlantic.pharosscan.xyz/tx/0x5d99a363dbf77d1d9f92ad6984288b6a21fd4a7c3fffd622308f8f4568c66504).
Two type 0x53 transactions from sender C through that payer, predictions
written first in `evidence/targeted-sponsor.json`, prove the per-target
gate both ways: to the allowlisted Counter, status `0x1`, sender delta
exactly 0 wei, Counter 7 to 8, in
[`0x7114102613a0c8f17d4e1f00950f5aac78b269e9132cb90b8c41f31bf876cf11`](https://atlantic.pharosscan.xyz/tx/0x7114102613a0c8f17d4e1f00950f5aac78b269e9132cb90b8c41f31bf876cf11);
to account B as a target outside the allowlist, status `0x0`, Counter and
B unchanged, C bearing the included decline fee, in
[`0x10a87c8410720ea18a25bbb08fe25c1bd87a384bb9789fe457080d1199f44f15`](https://atlantic.pharosscan.xyz/tx/0x10a87c8410720ea18a25bbb08fe25c1bd87a384bb9789fe457080d1199f44f15).
TargetedSponsor ignores selector, value, and `payerData`, so this is
per-target sponsorship only. FairShare's locked balance and epoch did not
move in either transaction.

Campaign 1, the product-sized campaign beside the evidence campaign,
carries its own sponsored draw on Atlantic: forty-six steps, predictions
written before the first transaction, every receipt checked before the
next. Five fresh test wallets were created for the run and selected to
share one surplus bucket, the worst case for a late sender, and that is
stated plainly: team test wallets funded with dust by account B, not
outside users, and the draw itself makes no outside-tester claim. Four
grinder-shaped
senders drained the shared bucket to exactly 0 wei, and a fifth calm
sender arriving after that still received her full guaranteed floor,
five of five actions at sender delta exactly 0 with no surplus spent.
The locked balance fell from 44.999204033 to 44.995096516 PROS by
exactly the sponsor fees and the Counter rose from 8 to 49. Records:
`evidence/campaign1-predictions.json` and `evidence/campaign1-draw.json`;
runner: `signer/campaign1-draw.mjs`.

One independent outside tester, Maskur, a friend of the author and not
a team member, then drew on campaign 1 from a wallet of his own. He
claimed faucet PHRS into that wallet, received a voucher issued for
that exact address, ran the dry run from the signer in this repository,
and broadcast from his own machine with his own key, which never
reached the team:
[`0x19e6f47c0b00d710ad9b027724fe40907e019c327e8d40cce25313b11b65644d`](https://atlantic.pharosscan.xyz/tx/0x19e6f47c0b00d710ad9b027724fe40907e019c327e8d40cce25313b11b65644d),
block 35,032,410, status `0x1`, type `0x53`, 114,892 gas at the 1 gwei
base fee. The chain enrolled him as the sixth campaign 1 sender, the
full upfront reservation came from his own floor with no surplus
spent, the Counter rose from 49 to 50, his balance stayed at 0.04 PHRS
with delta exactly 0, and the locked balance fell from 44.995096516 to
44.994981624 PROS by exactly the sponsor fee. That is one outside tester, Maskur,
and one transaction, not adoption or a user base, and no larger claim is
made. Record: `evidence/outside-user.json`.

Auditing the four official sponsors against the starter kit's own rules
found the contrast in one transaction. TargetedSponsor approved and paid
for a call guaranteed to revert, with non-zero value, the
`pingOrRevert(true)` selector, arbitrary `payerData`, and a tip chosen
by the sender, and no per-sender quota recorded the spend:
[`0xc52a3ab2db5c37afa9784f2f1c15afdc96b9f72834288938c0dd68454c95f782`](https://atlantic.pharosscan.xyz/tx/0xc52a3ab2db5c37afa9784f2f1c15afdc96b9f72834288938c0dd68454c95f782),
sender delta exactly 0, Counter unchanged at 8 in that transaction.
That is not value theft and not privilege escalation, and the claim
stops there. The FaucetSponsor `TIMESTAMP` finding belongs to
pharos-lanes and is credited to them, not claimed here. FairShare
closes the four gaps that transaction exposes: voucher-bound target and
selector, non-zero value declined, gas and fee ceilings, and a
per-sender budget reserved before the target runs.

**Judge view, live in the browser, no wallet:**
[andipangeranm142.github.io/pharos-quotaguard/fairshare.html](https://andipangeranm142.github.io/pharos-quotaguard/fairshare.html)
reads the deployed FairShare from Atlantic on load, pause flag, locked
balance, both campaigns, A, B, and C standing, and the contract's own
preview for a real standing voucher, LIVE beside a labelled
SIMULATION, with a one-click bench under it: eight buttons, each one
read-only `eth_call` to the deployed `preview()` with one named change
to that voucher, printing the ALLOW or decline reason the bytecode
returns. No wallet, no signature, no transaction. The predecessor page sits beside it at
[andipangeranm142.github.io/pharos-quotaguard](https://andipangeranm142.github.io/pharos-quotaguard/).
Both are static, ask for no key, and say so plainly if the public RPC
does not answer.

| Criterion | Concrete evidence | Check it |
| --- | --- | --- |
| Practical usefulness | A guaranteed floor per enrolled sender that no other sender can spend, plus a bucketed shared surplus, admitted by one standing EIP-712 voucher per user per epoch with no on-chain onboarding transaction and no backend in the hot path. Two campaigns stand on Atlantic at the address above, campaign 1 product-sized with a 0.2124 PROS per-epoch commitment and campaign 2 sized for exact boundaries at 0.0021 PROS per epoch, funded by the 45 PROS lock above and proven through FairShare itself as payer in fifteen evidence steps and a forty-six-step campaign 1 draw where four grinder test wallets drained one shared bucket to zero and a calm test sender still received her full floor, and one independent outside tester, Maskur, then drew on a campaign 1 voucher from a wallet of his own at sender delta exactly 0. Final state: unpaused, locked 44.994981624 PROS, campaign 1 enrolled 6 of 100 in epoch 1, evidence campaign epoch 2, Counter 50 | [`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md), own-sponsor section |
| Boundary verification | Predictions for all fifteen steps were written before the first transaction and every receipt was checked before the next step was sent: voucher success with sender delta exactly 0, clean control, floor and surplus straddle to the wei, the smallest step above the exact remaining surplus declined whole before the exact remainder passed, exhausted decline, B drawing the floor nobody else could spend, a genuine voucher arriving to a full campaign, an approved revert keeping its reservation, a revoked voucher, a stale epoch, and a sponsored call in the fresh epoch. Campaign 1 adds the product-scale boundary on chain: four grinder test wallets sharing one bucket drained it to exactly 0 wei and the calm sender floor still delivered five of five, and the official sponsor audit adds one predicted TargetedSponsor transaction paying for a guaranteed revert at a sender-chosen tip. Locally, 71 Foundry tests include fuzz tests and two stateful invariant campaigns asserting the no-starvation equation after every step | `python3 scripts/preview-fairshare-live.py` for the deployed bytecode in labelled simulation, `forge test --match-contract FairShare` for the local suite |
| Independent reproducibility | The fifteen receipts and the funded state landed in commit `340e318`. [`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md) is generated from the evidence files, predictions sit in `live-evidence/fairshare-predictions.json`, receipts in `live-evidence/fairshare-evidence-live.json`, campaign 1 predictions and receipts in `evidence/campaign1-predictions.json` and `evidence/campaign1-draw.json` with the runner in `signer/campaign1-draw.mjs`, the outside tester, Maskur, record in `evidence/outside-user.json`, the audit receipt in `evidence/targeted-sponsor-revert.json`, and the deployment record with every hash is `deployments/atlantic-2026-12-12.json`. The judge view bench interrogates the deployed preview() in eight clicks and `bash scripts/second-team-local.sh` redeploys with a second team's own numbers, timed. Read-only scripts need no key and broadcast nothing, and one command reproduces the local suite, determinism proofs, SDK, guard, and deploy-your-own paths from a bare clone | `python3 scripts/verify-claims.py`, then `bash scripts/local-verify.sh` |

The read-only check needs Python 3 only, no key, and broadcasts
nothing. Run the two read-only scripts one at a time:

```sh
python3 scripts/verify-claims.py
python3 scripts/preview-fairshare-live.py
```

Look for the live-state lines reading unpaused, locked
44.994981624 PROS, campaign 1 enrolled 6 of 100 in epoch 1, evidence
campaign epoch 2, and Counter count 50,
then read the fifteen-step and campaign 1 tables in
[`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md). The clock belongs to the
public RPC: it is rate limited and answered slowly on 14 Dec 2026, when
`verify-claims.py` alone took 6 minutes 47 seconds for its 183 checks,
so run the scripts one at a time and let a slow answer stretch. The
full local reproduction is `bash scripts/local-verify.sh`.

**One sentence:** one backend signature gives a user a guaranteed
share of a campaign gas budget, with no on-chain onboarding
transaction, no fresh voucher per transaction, and no other user able
to spend that user's floor.

**Where each contract honestly stands. FairShare is the contract this
entry asks to have judged, and it is funded.** `src/FairSharePolicy.sol` is
deployed on Atlantic at
[`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`](https://atlantic.pharosscan.xyz/address/0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD),
source verified on the explorer with the served source compared byte for
byte against this repository, wired to SponsorRegistry at a **2 gwei
registry cap set before any lock**, two campaigns configured against the
verified Counter, **funded by the organizer with 45 PROS locked through
`lockFor`**, unpaused, and **proven through its own sponsor in a
fifteen-step evidence run**, predictions written before the first
transaction and every receipt checked before the next, final locked
balance 44.999204033 PROS after exactly 795,967,000,000,000 wei of sponsor
fees, and then through the forty-six-step campaign 1 draw above, locked
44.994981624 PROS and Counter 50 after one independent outside tester, Maskur,
drew on campaign 1. The hashes are in
[`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md). The earlier
`src/QuotaPolicy.sol` at `0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05`
stays deployed and paused as the **predecessor and fallback**, the plainer
policy the organizer has already read, with its own record and scripted
run. One entry, one contract in front. The official proof file is
[`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md), generated from the evidence
files rather than written from memory. Everything below labels local,
simulated, and on-chain evidence as what it is.

## FairShare: the scarce budget problem caps do not solve

A shared pool with per-user caps is first-come first-served. When a
campaign budget is smaller than the sum of every cap, which is the
normal state of a real campaign, fast users and bots drain it and the
users the campaign was meant to reach arrive to an empty sponsor. A
per-user allowlist has the opposite failure: somebody sends an
on-chain transaction for every user first, and budget parked on users
who never show up is budget nobody can use. FairShare splits the same
money into two promises, both stated in wei on chain:

1. **A guaranteed floor per enrolled sender**, tracked only in that
   sender's slots, with a bounded number of senders, so
   `floorWei * maxSenders` is the most every floor can reserve
   together. Nothing another sender does can reduce an enrolled
   sender's remaining floor. That is a no-starvation guarantee, not
   another cap.
2. **A shared surplus for the users who actually show up**, in 1 to 64
   sender-keyed buckets so the common pool does not serialize the
   campaign into one slot. A campaign whose per-sender surplus cap is
   above half a bucket is refused at creation, so no configuration
   lets one sender drain a bucket alone.

Admission is a **standing budget voucher**: the campaign backend signs
one EIP-712 voucher per user per epoch, carried in `payerData` as
exactly 384 bytes and binding campaign, sender, one target, one
selector, epoch, revocation generation, voucher id, and gas and fee
ceilings. It stays valid until the budget, the transaction count, a
revocation, or the epoch ends it, so the backend is never in the hot
path and nobody is onboarded on chain. There is no clock anywhere in
the contract: expiry is the campaign epoch, mass revocation is one
generation counter, a single voucher dies by its own flag, and
rotating the signer bumps the generation. One decision function backs
`willPay` and `preview()` with 28 reason codes, floor first and
surplus for the rest, so one call can straddle both layers exactly
and a call the surplus cannot cover is declined whole, never partly
reserved. Declines return `false` and write nothing, hostile
`payerData` included. The full SponsorRegistry cap, lock, status,
exact full exit, delayed claim, sweep, and receive lifecycle is in
the contract, and it deploys paused.

What is proven, with the commands in the table below. On chain: the
deployment and configuration receipts, the runtime code hash, both
campaigns and their commitments read back to the wei, the five standing
vouchers the SDK issued judged by the deployed bytecode in labelled
state-override simulation, every boundary case matching the plan arithmetic
exactly, and then the same cases on chain through this policy as payer:
a standing voucher enrolling a sender nobody onboarded on chain, the clean
control from B, one call straddling floor and surplus exactly, the smallest
step above the exact remaining surplus declined whole before the exact
remainder passed, the exhausted decline, B drawing the floor nobody else
could spend, a genuine voucher arriving to a full campaign, an approved
revert keeping its reservation, a revoked voucher, a stale epoch, and a
sponsored call in the fresh epoch. Approvals settled at the 1 gwei base fee
with sender delta exactly 0. Locally: 36
FairShare unit, boundary, attack, and fuzz tests plus a stateful
invariant campaign of 64 runs of 48 calls (3,072 calls, six senders
competing for four slots) asserting after every step that an enrolled
sender's remaining floor equals the floor minus only that sender's
own spend, reservations stay inside the published per-epoch commitment, and
preview equals willPay. Exact edges include the last bucket wei, the
last enrollment slot, a floor and surplus straddle, forged, stale,
revoked, and malleable-twin signatures, and a reverting target that
still consumes budget. The opcode check finds no clock or block
opcode in the 14,278 byte runtime and exactly one ecrecover
precompile call in the decision, at a fixed gas allowance. The SDK
prices the lock before anyone asks for it: at a 2 gwei registry cap
the water level is 40 PROS and the priced ask is 41, against about
410 at 20 gwei, derived in
[`docs/CAP_AND_WATER_LEVEL.md`](docs/CAP_AND_WATER_LEVEL.md) from the
kit rule and stated chain reads. Measured on a disposable local
chain, a first FairShare `willPay` transaction uses 128,150 gas and
later approvals 88,279, each including transaction intrinsic gas, so
the examples size a sponsored envelope at 250,000 under the 300,000
policy cap rather than pretending a signature check is free.

Honest limits. The guarantee covers enrolled senders: floor slots are
first-come among voucher holders, and the backend controls issuance,
so it can reserve slots by never issuing beyond `maxSenders`. One
voucher names one target and selector, so a multi-function app signs
one voucher per function per epoch. Buckets can be uneven for surplus,
which never touches the floor. The surplus itself is shared, not
guaranteed: a sender holding a valid voucher can burn surplus up to
the per-sender cap, and two colluding senders in the same bucket can
empty that bucket between them. Floors stay untouched either way.
Signer trust runs wider than one epoch. The campaign signer can
advance the epoch itself, so the commitment is a per-epoch ceiling,
not a campaign total. A leaked signer can admit up to `maxSenders`,
spend the commitment, advance the epoch, and repeat, and on this
deployment one signer serves both campaigns, so a leaked key reaches
both. It cannot resize a campaign, pause the contract, or move locked
funds directly. The two commitments total 0.2145 PROS per epoch
against 44.994981624 PROS locked, so draining the lock at full
commitment every epoch would take about 210 epochs, every advance
and reservation visible on chain. That is a detection window, not a
hard total cap, and it is stated as one. The owner is fully custodial
over organizer funds: exit and sweep are owner-only, and claim
proceeds go to the owner whoever funded through `lockFor`, so the
security of the 45 PROS lock is the security of one owner key. The
floor guarantee is accounting, not solvability. `willPay` does not
read the locked balance; it reserves inside the per-epoch commitment
and nothing more. Solvency holds only while the operator sums every
campaign and every epoch the signer may open against the locked
balance, with `campaignCommitment` publishing the per-epoch worst
case to sum from. The node's
own 0x53 frame gas is now measured in the receipts: 56,303 to 133,515 gas
across the twelve sponsored steps. And the
limit that matters most today: **outside use is one independent tester, Maskur, and one
transaction.** The evidence receipts are the pack accounts, the campaign
1 draw is five fresh team test wallets disclosed as such wherever it is
claimed, and one independent outside tester, Maskur, has since drawn on campaign 1
from a wallet of his own; adoption, traction, and a user base are not
claimed. The separate
TargetedSponsor path is proven above, at its own narrower scope, and
the audit transaction beside it shows what that scope costs: that
contract gates only on its sponsoring flag, the sender match, and the
call target being allowlisted, and ignores selector, value, and
`payerData`, so it pays for guaranteed reverts at a sender-chosen tip
with no quota recording the spend.

## Judge it fast: seven steps, honest clock

Prerequisites first, so nothing ambushes you halfway: Python 3 and Node
for steps 2 to 4, plus Foundry (`forge`, `anvil`, `cast`), git, and curl
for steps 5 to 7. The clock, stated plainly: steps 2 to 4 are read-only calls
to the public Atlantic RPC and take as long as that RPC takes to answer,
roughly two to three minutes together when the RPC is calm, and step 3 is
two scripts since FairShare landed beside the predecessor. That RPC is rate
limited, so run them one at a time rather than in parallel. Step 5 is a few minutes the
first time on a fresh machine, mostly downloads. So the whole path is
seven steps, not a literal five minutes from
a bare clone; anyone who already has the toolchain gets close. The same
read-only scripts also run in CI once a day and on demand
(`.github/workflows/live-checks.yml`), kept apart from the offline push
workflow so a public RPC hiccup can never turn a good commit red, and
with no key anywhere near them.

| Step | Command or page | What it proves |
| --- | --- | --- |
| 1 | [`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md) | The official Step 2 requirements quoted and mapped to evidence, every kata hash and amount generated from fetched receipts, and the own-sponsor section with the fifteen verified FairShare receipts, predictions first, locked balance before and after |
| 2 | `python3 scripts/verify-claims.py` | Both deployments against Atlantic fresh. Static claims exact: FairShare runtime 14,278 bytes and its code hash, 2 gwei cap, both campaigns and commitments to the wei, the floor equation for A, B, and C, every deployment and configuration receipt, and the earlier policy's code hash, rules, and receipts. Dynamic state read and printed with consistency checks against the funded state, unpaused, locked 44.994981624 PROS, campaign 1 enrolled 6 of 100 in epoch 1 with the shared bucket at 0 and the calm sender floor fully spent, evidence campaign epoch 2, Counter 50, enrollment and usage included, and every campaign 1, outside tester Maskur, and TargetedSponsor revert receipt refetched and asserted |
| 3 | `python3 scripts/preview-fairshare-live.py`, then `python3 scripts/preview-live.py` | The deployed FairShare bytecode judging its real standing vouchers: 17 asserted checks, the twelve sponsored evidence cases field by field to the wei in labelled `eth_call` simulation, straddle, smallest step above the exact remainder declined whole before the remainder passes, the floor nobody else could spend, full campaign, revoked, stale epoch, plus empty payerData, a flipped signature byte, and a borrowed voucher. Then the predecessor's 26: 300,000 against 300,001 gas, the exact remaining budget against one wei more, spoof, mismatch, count limit, epoch reset |
| 4 | `node scripts/verify-evidence.mjs --manifest evidence/cases.json --out /tmp/quotaguard-receipts.json` | The ChallengeSponsor receipts with fee attribution, written to a temp file so your clone stays clean: type, sender, target, payer, QuotaReserved present or absent, sender balance delta, who bore each fee |
| 5 | `bash scripts/local-verify.sh` | A bare clone bootstrapping itself, then 71 Foundry tests across both policies with two stateful invariant campaigns, both opcode determinism proofs, guard, monitor, evidence paths, and the SDK tests and second-team examples for QuotaPolicy and FairShare. CI runs this exact command from a clone with no submodules |
| 6 | `bash scripts/deploy-fairshare-local.sh`, then `app/fairshare.html` | FairShare end to end on a disposable local chain, 17 checks: paused at birth, cap priced at 2 gwei with a 41 PROS ask, one campaign, lock, a real off-chain backend voucher, ALLOW and reason-coded DENYs, a willPay reservation, the full exit cycle. Local, labelled local. The page is the other half: the deployed contract read live from Atlantic, no wallet, unpaused with 44.994981624 PROS locked, vault, both campaigns and commitments, A, B, and C standing, and the contract's own preview for a real voucher, LIVE in epoch 2 beside a labelled SIMULATION, a one-click bench under it where each button asks the deployed preview() one read-only eth_call with one named change to that voucher and prints the ALLOW or decline reason returned, and a slider simulation under that |
| 7 | `live-evidence/README.md` and `live-evidence/FAIRSHARE_RUNBOOK.md` | The own-sponsor runs, dry by default, every receipt checked before the next step: fifteen steps for FairShare, complete on Atlantic, and twelve scripted steps for the unfunded predecessor QuotaPolicy, which stays paused with 0 locked. FairShare predictions were published before the first transaction, the voucher success, the floor and surplus straddle, the smallest step above an exact remainder declined whole and then the remainder itself, the floor nobody else could spend, a full campaign, a revert that keeps its reservation, revocation, and a stale epoch. Predictions in `live-evidence/fairshare-predictions.json` written before F0, fifteen receipts in `live-evidence/fairshare-evidence-live.json`, each checked field by field before the next step was sent |

The honest limit, before any of that: **FairShare is live and funded on
Atlantic at a 2 gwei cap with its evidence run complete, and the earlier
QuotaPolicy stays paused with 0 locked beside it as predecessor and
fallback, with no sponsored transaction through it.** The 0x53 signer
a reviewer can point at their own fresh account is [`signer/`](signer/README.md),
dry by default; the judge view is hosted at
[andipangeranm142.github.io/pharos-quotaguard/fairshare.html](https://andipangeranm142.github.io/pharos-quotaguard/fairshare.html)
from the self-contained folder [`docs/HOST_THE_DEMO.md`](docs/HOST_THE_DEMO.md)
builds, eight static files and nothing else. The receipts in `evidence/` belong to the organizer's
ChallengeSponsor and are labelled that way. Everything on our side of
the evidence run is complete and its receipts are the proof.

**Units, once.** The contract stores wei only. Atlantic's testnet gas
token is PHRS in the challenge guide, while the organizer kit config
names the native symbol PROS and quotes quotas and registry locks in
PROS. That is one native balance under two labels, not two assets in
this contract. Budgets and caps below are native-token units unless wei
is stated, so 0.02 means 20,000,000,000,000,000 wei, and lock figures
keep the organizer's PROS label because that is how the lock is quoted.

## Criteria, and where the evidence is

| Criterion | Evidence in this repository |
| --- | --- |
| Practical usefulness | FairShare first: a guaranteed floor per enrolled sender plus a bucketed shared surplus, standing EIP-712 budget vouchers with no on-chain onboarding and no backend in the hot path, epoch expiry and three-layer revocation with no clock, a published campaign commitment, and SDK lock pricing that turns a 20 gwei habit into a 2 gwei cap and a 41 PROS ask (`docs/CAP_AND_WATER_LEVEL.md`). Deployed on Atlantic at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, source verified, 2 gwei cap set before any lock, two campaigns configured, funded with 45 PROS locked and proven through its own sponsor in fifteen verified steps. The earlier QuotaPolicy beside it as predecessor and fallback: per-sender budgets and counts, multiple targets each with a selector list, owner epochs with lazy reset, pause, two-step ownership, and the full SponsorRegistry lock and exit cycle in `src/QuotaPolicy.sol`. A read-only preflight guard and monitor in `guard/` that ask the contract itself instead of reimplementing its rules, a TypeScript SDK in `sdk/` (contract verdicts with a fix for every reason code, 0x53 envelope and digest pinned to starter kit vectors, budget sizing against a lock, unsigned configuration plans, metering, and a second team adopting the policy end to end in `sdk/examples/quest-rewards.mjs`), a static app in `app/`, an operator runbook with exact costs in `live-evidence/`, and rule-by-rule tuning guidance in `docs/QUOTA_RULES.md` |
| Boundary verification | Inclusive boundaries pinned four ways: 71 Foundry tests including 256-run fuzz tests and two stateful invariant campaigns of 64 runs of 48 calls each. FairShare's asserts the no-starvation equation after every step while six senders compete for four slots, with forged and borrowed vouchers in the mix; QuotaPolicy's mixes approvals, hostile envelopes, pauses, and epoch turns. Preview is asserted equal to willPay on every step of both, and storage write sets are measured (a QuotaPolicy approval writes only the sender's three usage slots; a FairShare floor approval writes only that sender's two packed slots, surplus adds one bucket slot, declines write nothing), the deployed FairShare bytecode judging its real standing vouchers in 17 asserted checks (`scripts/preview-fairshare-live.py`) and the predecessor's 26 (`scripts/preview-live.py`), both labelled simulation, and included on-chain receipts for the spoof, the 1 wei tamper, the clean B control, and the revert that keeps its reservation, each with fee attribution (`evidence/`, mapping box below). FairShare's own-sponsor run is complete on chain, predictions first, fifteen receipts checked one by one, the locked balance falling by exactly the sponsor fees; the predecessor's run stays scripted and dry-run clean, and no row here moves a receipt from one contract to the other |
| Independent reproducibility | One command from a bare clone, bootstrapping its own submodule and packages, proven by CI on every push (`.github/workflows/ci.yml`), which also runs both deploy-your-own paths, both determinism proofs, the 30 signer checks, and a check that `SUBMISSION_PROOF.md` is exactly what its generator writes. Standard-library Python scripts assert the live state and boundaries with no key and nothing installed. Deployment records with every hash for both contracts, constructor parameters in the records and `script/Deploy.s.sol`, and a copyable `cast` path below |

## What is proven here, and the command that checks it

Every row is a claim a stranger can falsify from a bare clone, with the
exact command that does it. Nothing in this table asks for trust, and
the rows that are simulation or local say so in the row itself. The one
thing no row claims is stated at the end, plainly.

| Proven | Where it stands | Check it yourself |
| --- | --- | --- |
| A real policy, wired to the real registry, cap already set | FairSharePolicy on Atlantic at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, SponsorRegistry cap 2 gwei set before any lock, two campaigns against the verified Counter, one product-sized by the SDK planner and one sized so every boundary is reachable exactly, funded with 45 PROS locked, unpaused, source verified on the explorer and compared byte for byte, runtime 14,278 bytes, code hash, campaign amounts, commitments, and every receipt asserted. The earlier QuotaPolicy beside it at 20 gwei, rules for A and B, C deliberately unlisted, runtime 8,688 bytes, same command | `python3 scripts/verify-claims.py` |
| The deployed FairShare bytecode judges real vouchers | 17 asserted checks at the real address: the live preview agrees with the pause flag, then the twelve sponsored evidence cases in labelled state-override simulation, field by field to the wei, voucher success with no onboarding transaction, clean control, floor and surplus straddle, the smallest expressible step above the exact remaining surplus declined whole before the exact remainder passes, exhausted decline, B drawing the floor nobody else could spend, a genuine voucher to a full campaign, revert shape, revoked voucher, stale epoch, fresh epoch, plus empty payerData, a flipped signature byte, and a borrowed voucher. The vouchers are the five the SDK issued for the deployed campaign, so the SDK and the chain agree in public. Simulation, labelled as one; the same twelve cases carry receipts in the own-sponsor section of `SUBMISSION_PROOF.md` | `python3 scripts/preview-fairshare-live.py` |
| Determinism at opcode level, not by reading the source and hoping | No clock or block opcode anywhere in the compiled runtime; no balance or external-call opcode in the decision functions. A test also warps 365 days, rolls a million blocks, moves balances, and gets the same answer | `forge build --build-info --force && python3 scripts/check-determinism.py` |
| Predecessor boundaries judged by its deployed bytecode | 26 of 26 asserted checks against the earlier QuotaPolicy at its real address, in labelled `eth_call` simulation with the pause slot cleared inside each call only: 300,000 gas passes, 300,001 is GAS_CAP_EXCEEDED, the exact remaining budget passes to the wei and one wei more is QUOTA_EXCEEDED, spoof, sender mismatch, 1 wei of value, foreign selector and target, fee cap exact and plus 1 wei, count at 24 and 25, lazy epoch reset | `python3 scripts/preview-live.py` |
| Inclusive boundaries in the contract's own suite | Foundry tests including a 256-run fuzz test pin equality passing and one unit more failing, decline writes nothing, an approved revert keeps its reservation, configuration cannot restore used quota, and spoofing through `payerData` buys nothing | `forge test` |
| Funds cannot be trapped, whole cycle executed | Cap, lock, status, exact full exit, 256 block delay, claim back to the owner, sweep, payable receive. Executed end to end on a disposable local chain against a mock that enforces the registry's full-exit and delay rules, and in the test suite. Not executed live on FairShare, because exiting would dismantle the funded proof: the live lock stands at 44.994981624 PROS, unpaused, campaign 1 epoch 1 and evidence epoch 2, Counter 49, there for judges to read | `bash scripts/deploy-your-own-local.sh` |
| A stranger can deploy their own and reach ALLOW | One command deploys a mock registry, then the policy and Counter through the real `script/Deploy.s.sol` on Anvil (local, labelled local), reads every configured value back and asserts it, locks local test funds, unpauses only after the lock, and gets preview() ALLOW with the exact worst-case reservation plus reason-coded DENYs. Your addresses and numbers work through the environment, and the assertions follow them. The Atlantic path is step by step in `docs/DEPLOY_YOUR_OWN.md` | `bash scripts/deploy-your-own-local.sh` |
| Both policies on screen, no wallet | `fairshare.html` reads the deployed FairShare at load, pause flag, vault, both campaigns and commitments, the standing of A, B, and C, and the contract's own preview() for a real standing voucher, LIVE (unpaused and funded, locked 44.994981624 PROS, campaign 1 enrolled 6 of 100, evidence epoch 2, Counter 50) beside the same call in labelled simulation with the floor and surplus split, plus the one-click bench of eight named voucher changes answered by the deployed preview(). `index.html` does the same for the predecessor, rules, usage, ALLOW, ALLOW, SENDER_NOT_ALLOWED, and 300,000 against 300,001 gas in simulation. No rule is reimplemented in JavaScript | `python3 -m http.server -d app 8000`, then open `http://127.0.0.1:8000/fairshare.html` |
| Protocol behaviour on chain, fee by fee | Included Atlantic receipts for the spoof, the 1 wei tamper, the clean B control, and the revert that keeps its reservation, asserted field by field with who bore each fee. These are the organizer's ChallengeSponsor kata receipts and are labelled that way everywhere; they are not claimed as this contract's output | `node scripts/verify-evidence.mjs --manifest evidence/cases.json --out /tmp/quotaguard-receipts.json` |
| None of it can quietly rot | Offline CI runs the bare-clone command, the deploy-your-own path, the suite, and the determinism proof on every push, on a pinned toolchain. A separate read-only workflow runs the Atlantic scripts once a day and on demand, no key anywhere near it, state-aware on purpose: static claims exact, dynamic state read with consistency checks, every boundary case stating its whole state, so the funded, unpaused, epoch 2 state cannot turn it red for a stale reason, and a state the contracts cannot explain still does | `.github/workflows/ci.yml` and `.github/workflows/live-checks.yml`, or run the commands above |
| The guarantees survive arbitrary sequences, and parallelism is measured | A stateful campaign of 64 runs of 48 calls mixes clean approvals, cap-clustered envelopes, foreign selectors, smuggled value, pauses, and epoch turns across four senders and two targets: no budget or count ever exceeded, on-chain usage always exactly the observed approvals, the unlisted sender never sponsored, and preview asserted equal to willPay on every single step. Foundry's access recorder proves an approval writes only the sender's three usage slots, two senders' write sets are disjoint, and declines write nothing. Fuzzing also proves willPay answers instead of reverting for arbitrary envelopes, overflow shapes included | `forge test --match-contract 'QuotaPolicyInvariantTest\|QuotaPolicyWriteSetTest'` |
| Another team can build on it without copying the rules | The TypeScript SDK asks the contract for every verdict, explains all 17 reason codes with a fix and a retry class, prepares the 0x53 envelope only on ALLOW with a digest pinned to starter kit encoder vectors, sizes epoch budgets against a registry lock with loud warnings, plans configuration as unsigned calls, and meters QuotaReserved logs. The quest-rewards example is a game studio adopting the real compiled policy end to end on a disposable local chain, two targets, five declines surfaced, epoch turned, asserting as it goes | `npm --prefix sdk test && npm --prefix sdk run example` |
| Nobody can spend your floor, as an equation | FairShare, local suite and deployed bytecode above: six senders compete for four enrollment slots across 3,072 invariant calls with forged and borrowed vouchers, and after every step an enrolled sender's remaining floor is the floor minus only that sender's own spend, total reservations stay inside the published per-epoch commitment, and preview equals willPay. Exact edges: floor and surplus straddle to the wei, the last bucket wei passes and the next is SURPLUS_BUCKET_EMPTY, the last slot passes and the next sender is CAMPAIGN_FULL, a revoked voucher's replacement does not refill the floor | `forge test --match-contract FairShare` |
| A standing voucher with no clock in it | One EIP-712 signature per user per epoch, 384 bytes in payerData, domain bound to chain and contract so another deployment's voucher is a forgery, low-s signatures only, hostile payerData declines instead of reverting. No clock or block opcode in the 14,278 byte runtime; exactly one ecrecover precompile call in the decision, at a fixed gas allowance, and the check fails if that changes | `forge build --build-info --force && python3 scripts/check-determinism-fairshare.py` |
| The lock priced before it is asked for | Water level is 20 PROS per gwei of registry cap on the kit rule and stated chain reads, base fee 1 gwei where read, so a 2 gwei cap asks 41 PROS and a 20 gwei cap about 410. The SDK planner reproduces the organizer's own 410 sizing at 20 gwei in its tests, and the voucher fee ceiling keeps a user quoting base fee plus headroom instead of ten times it | [`docs/CAP_AND_WATER_LEVEL.md`](docs/CAP_AND_WATER_LEVEL.md) and `npm --prefix sdk run test:fairshare` |
| A stranger can deploy FairShare and reach ALLOW | One command on disposable Anvil, 17 checks: paused at birth, 2 gwei cap and priced lock, campaign sized from users and actions, lock, unpause, a real off-chain backend voucher judged ALLOW by the contract, reason-coded DENYs, a willPay reservation, full exit and claim to zero. Local, labelled local | `bash scripts/deploy-fairshare-local.sh` |
| A reviewer can sign a real 0x53 with their own account | `signer/` vendors the organizer kit encoder with attribution and wraps it in a dry-by-default CLI: key only from the caller's environment, cap and lock and preview checked before signing, envelope decoded back field by field, unsafe sends refused with the reason named. 30 local checks across both policies, including a real FairShare backend voucher whose ten-word preview is read by its own shape and the honest one: Anvil rejects the native type and no receipt is claimed | `npm --prefix signer install && npm --prefix signer test` |
| Own-sponsor evidence, on chain | Fifteen steps through FairShare as payer, predictions written first: unpause, voucher success with no onboarding transaction, clean B control, floor and surplus straddle split 300,000,000,000,000 plus 150,000,000,000,000, the smallest step above the exact remainder declined whole then the remainder itself, exhausted decline, B's untouched floor, full campaign, revert keeping its reservation, revoked voucher, stale epoch, fresh epoch. Approvals sender delta exactly 0, locked 45 to 44.999204033 PROS, Counter 1 to 7, final epoch 2 with B on half a fresh floor. Campaign 1 then drew forty-six sponsored steps through five disclosed fresh team test wallets sharing one bucket: four grinders drained the shared surplus to exactly 0 wei, the calm sender still received her full floor five of five at delta exactly 0, locked 44.995096516 PROS, Counter 49, enrolled 5 of 100 in epoch 1, and one independent outside tester, Maskur, then drew on campaign 1 from a wallet of his own, Counter 50, enrolled 6 of 100, locked 44.994981624 PROS, sender delta exactly 0. Outside use beyond that one tester and one transaction is not claimed. No further outside tester is claimed, and the predecessor has no sponsored receipt; both said plainly | `SUBMISSION_PROOF.md`, `live-evidence/fairshare-evidence-live.json`, `evidence/campaign1-draw.json` |

## What this is, against the starter template

The kit template is also called QuotaGuard, so the difference belongs
up front rather than in a footnote. The table describes the predecessor
QuotaPolicy, the fallback beside FairShare. FairShare, the contract in
front, advances campaign epochs by owner or campaign signer, as the
honest limits above state.

| Dimension | Starter template starting point | This contract |
| --- | --- | --- |
| Quota shape | One grant to build from | A separate worst-case budget and transaction count for every sender, reserved in the sender's own slots so different senders stay parallel |
| Call surface | One target, one selector | Multiple targets, each with its own selector list, single-call and zero-value enforced |
| Per-transaction limits | Left to the builder | Gas cap and worst-case fee cap, overflow-safe, inclusive at equality |
| Time | Left to the builder | No clock anywhere in the decision. Owner-advanced epochs in this predecessor QuotaPolicy, owner-or-signer campaign epochs in FairShare, lazy per-sender reset in both, proven at opcode level by `scripts/check-determinism.py` |
| Declines | A refusal | `false` with one of 16 reason codes through `preview()`, sharing a single decision function with `willPay`, so the dry answer and the live answer cannot drift |
| Funds | Registry wiring to complete | The whole lifecycle in the contract: cap, `fundAndLock`, status, exact full exit, delayed claim, sweep, payable receive. Nothing can be trapped |
| Operations | Contract only | Guard, monitor, app, scripted live evidence with per-receipt verification, claim and boundary scripts, CI from a bare clone |
| Identity | The signed context | Sender taken from `msg.sender` and checked against the context; `payerData` is never trusted, so encoding somebody else's address buys nothing |

## Status, exactly as it stands

**FairShare deployed and configured on Atlantic on 12 Dec 2026, funded by
the organizer with 45 PROS locked, unpaused, evidence run complete.** The
registry cap is 2 gwei and was set before any lock, in its own receipt,
which is the order `docs/CAP_AND_WATER_LEVEL.md` recommends: 40 PROS of
water level, 41 with the organizers' own 2.5 percent margin, against about
410 at 20 gwei. The priced ask was 41 PROS; 45 landed in
[`0x3d828efc82c135e14e3ee8a6a9ea00a328b6071aec3ad9e244b5b9d87312cff0`](https://atlantic.pharosscan.xyz/tx/0x3d828efc82c135e14e3ee8a6a9ea00a328b6071aec3ad9e244b5b9d87312cff0)
(block 34503342). Two campaigns stand against the same verified Counter,
five standing vouchers are issued and recorded, the prediction file was
written before the first transaction, and **fifteen steps ran through this
policy as payer, every receipt verified before the next**. Final read-back
at block 34,504,974: not paused, locked 44.999204033 PROS, evidence
campaign epoch 2 with B enrolled on half a fresh floor, Counter count 7
at the end of that run and 8 after the TargetedSponsor proof below.
The receipts in `evidence/` are the earlier kata run through the
organizer's ChallengeSponsor, labelled that way below, and they are not
claimed as either contract's output.

| Contract | Address |
| --- | --- |
| FairSharePolicy (the contract to judge) | [`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`](https://atlantic.pharosscan.xyz/address/0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD) |
| QuotaPolicy (predecessor and fallback) | [`0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05`](https://atlantic.pharosscan.xyz/address/0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05) |
| Counter (target) | [`0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d`](https://atlantic.pharosscan.xyz/address/0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d) |
| SponsorRegistry | [`0x6971878d08a820dcd2ac83a879752788ade4f6c5`](https://atlantic.pharosscan.xyz/address/0x6971878d08a820dcd2ac83a879752788ade4f6c5) |
| TargetedSponsor (organizer per-target sponsor) | [`0x78e4F60a08118F57b63f063bAC296cC38a4adA66`](https://atlantic.pharosscan.xyz/address/0x78e4F60a08118F57b63f063bAC296cC38a4adA66) |

Full FairShare record with every hash, block, fee, campaign amount, and the
dated read-back: `deployments/atlantic-2026-12-12.json`. Deploy transaction
[`0xc2ddd7b6652776fad9377a468cb60177bbccd55dee62ba2d04e402f690eccc37`](https://atlantic.pharosscan.xyz/tx/0xc2ddd7b6652776fad9377a468cb60177bbccd55dee62ba2d04e402f690eccc37)
(block 34433899, 3,234,283 gas, exactly the local measurement, runtime
14,278 bytes, code hash
`0xb984d1f092abf9166195def1eb200f614879f81d23e5bb8b30b8fff9ab289ddb`), then
the 2 gwei cap in
[`0x207b58005a8dad1fa8dd55a2b7763b0a5aa77596c827adac76f10fc4b5f31828`](https://atlantic.pharosscan.xyz/tx/0x207b58005a8dad1fa8dd55a2b7763b0a5aa77596c827adac76f10fc4b5f31828)
(block 34433934), campaign 1 in
[`0x4c66d7e66ca6fedbca30ff6379d96a35ac7cea9fe9737b5eb725475ecda6fcd3`](https://atlantic.pharosscan.xyz/tx/0x4c66d7e66ca6fedbca30ff6379d96a35ac7cea9fe9737b5eb725475ecda6fcd3)
(block 34433949), and campaign 2 in
[`0x864e1b5957bcc77b2621e99c3b528d557e0a3748b8f9c63db68c276bbb03ef18`](https://atlantic.pharosscan.xyz/tx/0x864e1b5957bcc77b2621e99c3b528d557e0a3748b8f9c63db68c276bbb03ef18)
(block 34433969). Every transaction type 2 at a 2 gwei maximum fee, settled
at the 1 gwei base fee, 3,805,510 gas and 0.00380551 PHRS in total, the fee
probe included. Compiler settings for anyone matching the bytecode:
Solidity 0.8.24, optimizer on at 200 runs, EVM cancun, constructor arguments
registry, 688689, 300000, 600000000000000. The source is verified on the
Atlantic explorer, and the `FairSharePolicy.sol` the explorer serves was
downloaded and compared byte for byte with this repository: identical, 834
lines. State read back at block 34,434,091, before the organizer lock landed:
paused at that point, campaign count 2, gas cap 300,000, worst-case fee
cap 0.0006 per transaction, registry cap 2 gwei, locked 0 at that point,
no pending exit, withdraw delay 256 blocks, nobody enrolled in either
campaign, A, B, and C at zero usage. That state is history. The organizer
then locked 45 PROS, the fifteen-step run and the forty-six-step
campaign 1 draw followed, and the final state is unpaused, locked
44.994981624 PROS, campaign 1 enrolled 6 of 100 in epoch 1, evidence
campaign epoch 2, Counter 50. Campaign 1 is product-sized by
the SDK planner, 100 slots, floor 0.0015 each, surplus bucket 0.0048 in 13
buckets, one sender holds at most 0.0015 of surplus, 20 transactions each,
commitment 0.2124 (0.15 guaranteed + 0.0624 shared). Campaign 2 is the
evidence campaign from the runner's own `--campaign-params`, 2 slots, floor
0.0006 each, one bucket of 0.0009, one sender holds at most 0.00045, 25
transactions each, commitment 0.0021, sized so every boundary is reachable
exactly with realistic envelopes and a genuine third voucher can arrive to a
full campaign. The campaign backend signer is
`0xaaDe1EAcdb084e5EF2884f8334Fc76FaA93F7b7c`, separate from the owner, and
its key is not in this repository; the five standing vouchers it issued are
public sender-bound bytes in `live-evidence/fairshare-deployment.json`.

The fifteen receipts, in order, with the prediction each one had to match:
`live-evidence/fairshare-predictions.json` before F0,
`live-evidence/fairshare-evidence-live.json` after, and the table in
[`SUBMISSION_PROOF.md`](SUBMISSION_PROOF.md). The fresh dry run against the
funded address found no preflight problem and no broadcast blocker, all
twelve simulations exact to the wei, and the run then matched the
prediction at every step: approvals sender delta exactly 0, declines
charging their sender, the reservation split in the log exact, usage and
Counter exact, locked balance falling by exactly the sponsor fees.
`python3 scripts/preview-fairshare-live.py` still judges the same twelve
cases against the deployed bytecode in labelled state-override simulation,
field by field to the wei, on any day, because each case states its whole
state.

### The earlier QuotaPolicy, predecessor and fallback

Deployed and configured on Atlantic on 11 Dec 2026, paused on purpose,
wired to SponsorRegistry with its 20 gwei cap set and its rules in place,
locked balance 0. It is correct and plain: per-sender caps, no `payerData`,
no aggregate promise, and a cap that prices its lock at about 410 PROS. It
stays exactly as the organizer read it, with its twelve-step run scripted
and dry-run clean. FairShare is the funded contract and the one we ask
for, with 45 PROS locked, 44.994981624 PROS remaining after sponsor fees,
unpaused, campaign 1 epoch 1 and evidence epoch 2, Counter 50. The
predecessor remains the unfunded
fallback, paused with 0 locked, and the comparison stays in the open.

Full record with every configuration hash, block, and read-back:
`deployments/atlantic-2026-12-11.json`. Its deploy transaction
[`0x1a8c041e059fb6de3e9a74c039132acce8c7027ad93b5b8f3312dbd25a3ff689`](https://atlantic.pharosscan.xyz/tx/0x1a8c041e059fb6de3e9a74c039132acce8c7027ad93b5b8f3312dbd25a3ff689)
(block 34392214, 2,045,050 gas, runtime 8,688 bytes, code hash
`0xfcd15142cec5271064a20c8eafd30fc1904eeef2bba1b9c290f86034be1117ad`).
Compiler settings for anyone matching the bytecode: Solidity 0.8.24,
optimizer on at 200 runs, EVM cancun, constructor arguments registry,
688689, 300000, 6000000000000000. Compiled locally, the runtime is
byte-for-byte the code at that address once the two immutables are
filled, metadata tail included, and the creation code plus those
arguments is exactly the deploy transaction input. The policy source
is verified on the Atlantic explorer at
https://atlantic.pharosscan.xyz/address/0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05
with the source, ABI, and compiler settings published. Predecessor state
read back from the chain: paused, epoch 1, gas cap 300,000,
worst-case fee cap 0.006 per transaction, registry cap 20 gwei, locked
0, no pending exit, withdraw delay 256 blocks. Sender A
(`0xeC7C73F62887D5945E03Aa657f379897a43C22e7`) has a 0.02 budget and B
(`0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa`) a 0.01 budget, 25
transactions per epoch each, both with 0 spent. C
(`0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d`) is deliberately unlisted
so the decline case stays provable. The Counter is the only target, with
`ping()` (`0x5c36b186`) and `pingOrRevert(bool)` (`0x3f8977bf`) as its
only selectors. The Counter source is an exact match on Sourcify and
verified on the Atlantic explorer at
https://atlantic.pharosscan.xyz/address/0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d

Live `preview()` for B and for C on that predecessor both answer
`PAUSED`, because the predecessor is in fact paused with 0 locked.
FairShare is unpaused and funded, locked 44.994981624 PROS, campaign 1
epoch 1 and evidence epoch 2, Counter 50. The rules behind the pause
are checkable
without touching state, and the check ships in this repository rather
than asking for trust: `python3 scripts/preview-live.py` runs 26 asserted checks
as `eth_call` against the deployed bytecode, with a state override
that clears the pause slot (slot 1, pending owner plus the packed pause
flag) inside each simulation only. B `ping()` at 200,000 gas and
10 gwei answers `ALLOW` with a 0.002 worst-case reservation, 300,000
gas passes and 300,001 answers `GAS_CAP_EXCEEDED`, the exact remaining
budget passes and one wei more answers `QUOTA_EXCEEDED`, and the spoof,
mismatch, 1 wei, foreign selector, count, fee cap, and epoch cases all
answer with their reason codes. Simulation, labelled as such in the
script output: no transaction is sent and no receipt is claimed.
`python3 scripts/verify-claims.py` asserts the state in this section
against the chain in one command.

### Why there is more than one deployment, and which one counts

The retired first policy (`deployments/atlantic-2026-12-09.json`, kept as
a factual record) was reviewed by the organizer and could not be funded,
for two reasons that were both correct: it was not wired to
SponsorRegistry, so PROS locked for it could have been trapped, and its
decision read the clock and a pool balance, so validation and execution
could disagree. QuotaPolicy answered both points directly: the registry is
the pot, the full lock and exit cycle is in the contract, and the decision
reads nothing but the signed context and the contract's own storage.
Reading that review again, the remaining problem was ours to name: caps
alone do not solve the scarce budget, the policy ignored `payerData`, it
had no aggregate promise, and its 20 gwei cap meant asking for about 410
PROS. FairShare is the policy built for that problem and deployed instead,
at a tenth of the lock. QuotaPolicy was not edited, retired, or hidden; it
is the predecessor and fallback above, and nothing in the source, guard, or
app points at the retired 9 Dec addresses.

## The design in short

FairShare first, then the predecessor where it differs.

- **A promise, not only a cap.** A campaign fixes a floor per enrolled
  sender, a bounded number of slots, a shared surplus in 1 to 64
  sender-keyed buckets, and a per-sender surplus share the contract refuses
  to set above half a bucket. `campaignCommitment` publishes the exact worst
  case for one epoch, guaranteed plus shared, so a lock is sized against
  a per-epoch number, not a campaign total. The
  earlier policy has per-sender budgets and counts and no aggregate promise,
  which is the honest difference between the two.
- **Admission without an onboarding transaction.** One standing EIP-712
  voucher per user per epoch in `payerData`, 384 bytes binding campaign,
  sender, one target, one selector, epoch, generation, voucher id, and gas
  and fee ceilings. Domain bound to chain and contract, low-s signatures
  only, hostile bytes decline instead of reverting. The predecessor admits
  by allowlist rules the owner writes on chain, multiple targets each with
  its own selector list, which is still the right shape for a team that knows
  its senders.
- **Deterministic, proven at opcode level.** No clock or block opcode exists
  anywhere in either compiled runtime. FairShare's one external call in the
  decision is the ecrecover precompile at a fixed gas allowance, a pure
  function of its input, named in `scripts/check-determinism-fairshare.py`
  rather than hidden from it; the predecessor's decision has no balance or
  external-call opcode at all. Expiry is an epoch in both, lazy reset, no
  slot ever walked.
- **Stateful reservation, parallel by construction.** An approval writes the
  whole worst case, `gasLimit * maxFeePerGas`, inside `willPay`, floor first
  and surplus for the rest, so one call can straddle both layers exactly and
  a call the surplus cannot cover is declined whole. A reverting target still
  consumes budget because Pharos keeps the approved write. A FairShare floor
  approval writes only that sender's two packed slots, surplus adds one
  bucket slot, declines write nothing, all measured with Foundry's access
  recorder rather than asserted.
- **Funds cannot be trapped, either contract.** `setVaultMaxGasPrice`,
  `fundAndLock` (an organizer can also `lockFor` the policy directly),
  `lockedBalance`, `vaultStatus`, a `requestVaultExit` that always takes the
  exact locked amount, `claimVaultExit` after the 256 block delay forwarding
  everything to the owner, `sweep`, and a payable `receive()`. Exit and
  sweep are owner-only and claim proceeds go to the owner whoever funded
  through `lockFor`, so the owner is fully custodial over organizer
  funds and the lock is only as safe as the owner key.
- **Declines are answers, not reverts.** Every policy decline returns `false`
  with a reason code through `preview`, 28 in FairShare, including the
  cost-overflow and hostile-voucher cases, one decision function behind both
  answers so the dry answer and the live answer cannot drift. Boundaries are
  inclusive: equality passes, one unit more fails, with the one arithmetic
  honesty stated wherever it matters, that on a real chain the smallest step
  above an exact remainder is `gasLimit` wei and the 1 wei edge is local proof.

Honest trade-offs, FairShare: the guarantee covers enrolled senders and floor
slots are first-come among voucher holders, so the backend reserves slots by
controlling issuance; one voucher names one target and selector; buckets can
be uneven for surplus, never for the floor, and voucher holders can
burn a shared surplus bucket down to empty between colluding senders,
up to the per-sender cap each, without touching any floor; the
campaign signer can advance the epoch itself, so a leaked signer
spends the per-epoch commitment, advances, and repeats, about 210
fully spent epochs against the locked 44.994981624 PROS on this
deployment, each step visible on chain, which makes the commitment a
per-epoch ceiling and a detection window rather than a total cap; the
owner is fully custodial over organizer funds, exit and sweep being
owner-only with claim proceeds to the owner whoever funded through
`lockFor`; and the floor is an accounting guarantee, not solvability,
since `willPay` never reads the locked balance and the operator must
sum every campaign and every epoch against that balance. The predecessor's: quotas refill when the owner
advances an epoch, bursts are bounded by a count rather than time spacing,
and at its live budgets the money binds before the count does, B's 0.01
holding about five realistic 0.002 reservations, so 25 transactions per epoch
is a burst ceiling rather than the limit that deployment hits first. The count
boundary itself is proven in the suite and in `scripts/preview-live.py` at 24
against 25 used. `docs/QUOTA_RULES.md` goes rule by rule for the predecessor,
including what breaks if each one is removed.

## Network

| Item | Value |
| --- | --- |
| Network | Pharos Atlantic Testnet |
| Chain ID | **688689** (`0xa8231`) |
| RPC | https://atlantic.dplabs-internal.com |
| Explorer | https://atlantic.pharosscan.xyz |
| Testnet gas token | PHRS |

```sh
curl -s -X POST https://atlantic.dplabs-internal.com \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}'
# Expected result: "0xa8231" (= 688689)
```

## Layout

| Path | What it is |
| --- | --- |
| `src/FairSharePolicy.sol` | The campaign policy this entry stands on, deployed on Atlantic at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, source verified, funded with 45 PROS locked at a 2 gwei cap and proven through its own sponsor: standing EIP-712 budget vouchers in payerData, a guaranteed floor per enrolled sender, bucketed shared surplus, epoch expiry and revocation with no clock, 28 reason codes, the full SponsorRegistry lifecycle. |
| `src/QuotaPolicy.sol` | The earlier policy, predecessor and fallback, still deployed and paused: deterministic `willPay` (selector `0x1e0cf379`), reason-coded `preview`, per-sender rules, epochs, and the full SponsorRegistry lifecycle. |
| `src/ISponsor.sol` | The native 8-field `PaymentContext` interface plus the SponsorRegistry interface. |
| `src/Counter.sol` | Minimal target: `ping()` and `pingOrRevert(bool)` for the fee-rule case. Source exact match on Sourcify and verified on the Atlantic explorer. |
| `test/` | Foundry suite, 71 tests: `FairSharePolicy.t.sol` (36 unit, boundary, attack, and fuzz), `FairShareInvariant.t.sol` (64 runs of 48 calls, the no-starvation equation after every step), `QuotaPolicy.t.sol` (22, including a 256-run fuzz test and the complete registry cycle against a mock), `QuotaPolicyInvariant.t.sol` (a 4-invariant stateful campaign, 64 runs of 48 calls, plus write-set, lowered-budget, and never-reverts proofs), `FeeRules.t.sol` (3), `Counter.t.sol` (3). |
| `sdk/` | TypeScript client for other teams: preview verdicts with fixes for both policies, 0x53 envelope preparation, FairShare voucher issuance, campaign and lock planning from the water level, budget planning against a lock, unsigned configuration, metering. Holds no key. 9 QuotaPolicy checks, 28 FairShare checks, and a second-team adoption example for each policy run the real contracts locally. |
| `SUBMISSION_PROOF.md` | The official Step 2 proof, generated by `scripts/generate-submission-proof.py` from the evidence files; CI fails if the committed copy and the generator ever disagree. |
| `signer/` | A reviewer's own 0x53 signer: the organizer kit encoder vendored with attribution, a dry-by-default CLI that takes a key only from the caller's environment, 30 local checks across both policies, and `signer/campaign1-draw.mjs`, the runner that produced the campaign 1 draw, key files named by environment and never in the tree. |
| `docs/CAP_AND_WATER_LEVEL.md` | The water level derived with facts and inferences labelled, 20 PROS per gwei of cap, and why 2 gwei and 41 PROS is the credible ask. |
| `docs/HOST_THE_DEMO.md` | One command to the self-contained judge view folder with no CDN tag left in it, the same eight files served at the public judge view link above. |
| `scripts/deploy-fairshare-local.sh` | FairShare end to end on disposable Anvil, 17 checks, from paused at birth to the full exit cycle. |
| `scripts/second-team-local.sh` | A second team redeploys FairShare with its own users, guarantee, shared actions, and registry cap from the environment, every stage timed, 15 checks to ALLOW, reason-coded DENYs, an epoch advance retiring the voucher, and the full exit cycle, disposable Anvil only. |
| `scripts/check-determinism-fairshare.py` | Opcode proof for FairShare: no clock or block opcode anywhere, CHAINID, TLOAD, TSTORE, and RETURNDATACOPY banned in the decision, exactly one ecrecover precompile call and its one named returndatasize length check, stale build info rejected by source hash. |
| `script/Deploy.s.sol` | Deploy and configure. Every parameter comes from the environment. Leaves the policy paused unless `UNPAUSE=true` is explicit, and never locks funds. |
| `guard/` | Preflight Guard and monitor CLI (Node, `ethers`). Read-only, no key. |
| `app/` | Minimal gasless app: a no-wallet judge view of the whole earlier policy with A, B, and C previews live and in labelled simulation, your own account and the contract's preview, and `fairshare.html`, the deployed FairShare read live, campaigns, commitments, standing, and a real voucher preview LIVE beside a labelled SIMULATION, a one-click bench asking the deployed preview() one named change at a time, and a slider simulation of the split under it. |
| `scripts/deploy-your-own-local.sh` | The stranger path executed: your own policy through the real deploy script on disposable Anvil, configuration asserted from chain state, local lock, preview ALLOW and reason-coded DENYs, full exit cycle. |
| `docs/DEPLOY_YOUR_OWN.md` | From a bare clone to ALLOW: the local one command, then your own Atlantic deployment step by step, read-back before funding, lock before unpause. |
| `scripts/check-determinism.py` | Opcode and source-map proof that the decision path has no environment inputs, CHAINID, TLOAD, TSTORE, RETURNDATASIZE, and RETURNDATACOPY included, stale build info rejected by source hash. |
| `scripts/local-verify.sh` | One-command reproduction on Anvil, bootstrapping a bare clone first. |
| `scripts/preview-fairshare-live.py` | 17 asserted checks against the deployed FairShare bytecode, its real standing vouchers, every evidence boundary field by field to the wei, labelled `eth_call` simulation, read-only, exact on any day because each case states its whole state. |
| `scripts/preview-live.py` | 26 asserted boundary checks against the predecessor's deployed bytecode, labelled `eth_call` simulation, read-only. |
| `scripts/verify-claims.py` | Asserts every static README claim against Atlantic, both code hashes, campaigns, commitments, and receipts included, and reads the funded dynamic state with consistency checks, unpaused, locked 44.994981624 PROS, campaign 1 enrolled 6 of 100, evidence epoch 2, Counter 50, refetching every campaign 1 receipt, the outside tester, Maskur, receipt, and the TargetedSponsor revert receipt. |
| `live-evidence/` | The own-sponsor evidence runners and runbooks, one per policy. Dry by default, read-only whitelist, published predictions, a signer adapter, and a typed confirmation. The FairShare run is complete against the funded contract and refuses a fresh broadcast; the predecessor runner stays dry against its paused, unfunded deployment. |
| `.github/workflows/ci.yml` | Offline CI on every push: the one command from a clone with no submodules, then the suite and determinism proof again on their own, on the pinned Foundry release. |
| `.github/workflows/live-checks.yml` | The read-only Atlantic scripts from the top of this README, once a day and on demand, spaced for the rate limited public RPC, no key, nothing broadcast, state-aware so the funded, unpaused FairShare state, locked 44.994981624 PROS with campaign 1 enrolled 6 of 100 and Counter 50, is green for the right reason. |
| `scripts/verify-evidence.mjs` | Refetches receipts and asserts type, sender, target, payer, QuotaReserved, sender balance delta, and fee bearer. |
| `docs/QUOTA_RULES.md` | Every rule, its boundary, its test, and what breaks without it. |
| `deployments/` | Dated deployment records, current and retired, with hashes. |
| `evidence/` | The ChallengeSponsor kata manifest and fetched receipts, `evidence/targeted-sponsor.json`, the TargetedSponsor allowlist manifest with predictions written before broadcast and both fetched receipts, `evidence/campaign1-predictions.json` and `evidence/campaign1-draw.json`, the forty-six-step campaign 1 draw by five disclosed team test wallets, `evidence/outside-user.json`, the one independent outside tester, Maskur, on campaign 1, and `evidence/targeted-sponsor-revert.json`, the predicted sponsored-revert audit transaction. |

## Reproduce everything (no account needed)

Prerequisites: Foundry (`forge`, `anvil`, `cast`), Node with npm,
Python 3, git, and curl. Tested with Foundry 1.10.1, Node 24, Python
3.12, and the Solidity compiler the project pins for itself, 0.8.24
with the optimizer at 200 runs. CI runs the same command on Node 22 and
Python 3.12.

```sh
bash scripts/local-verify.sh
```

The first run in a clean clone needs network once, and the script says
so while it works: it fetches the pinned forge-std submodule if
`lib/forge-std` is empty, runs `npm ci` from the lockfile if the
guard or SDK packages are missing, and Foundry fetches the pinned compiler
if the machine has never seen it. Every run after that is offline.
Expect a few minutes the first time, mostly downloads, and about a
minute after. If port 8545 is taken, `ANVIL_PORT=18545 bash
scripts/local-verify.sh` moves Anvil.

What it does: builds, runs the 71 Foundry tests and both invariant campaigns, runs both
determinism checks on the compiled runtimes, syntax-checks every JS file, starts
Anvil with chain ID 688689, deploys a mock registry plus the policy and
Counter through the real deploy script, and then checks the guard five
ways (ALLOW with the exact worst-case reservation, unlisted sender, gas
cap, unlisted selector, gas estimation), the monitor snapshot, and the
evidence script's rejection and template paths, the SDK tests and quest-rewards example for QuotaPolicy, and the 28
FairShare SDK checks plus its campaign example, all against the real
compiled contracts. The
last line is
exactly:

```text
LOCAL VERIFY PASSED
```

It uses only Anvil's well-known local test key. What it cannot cover,
stated plainly: a native type `0x53` send. Anvil cannot produce one,
and a native type `0x53` send belongs to Atlantic, where the fifteen
FairShare receipts now sit in `live-evidence/fairshare-evidence-live.json`.
The live checks are read-only and keyless:

```sh
python3 scripts/verify-claims.py            # both deployments, code hashes, receipts
python3 scripts/preview-fairshare-live.py   # FairShare boundaries, simulation, labelled
python3 scripts/preview-live.py             # 26 predecessor checks, simulation, labelled
python3 live-evidence/fairshare_live_evidence.py   # dry run against the deployed address; it refuses a fresh broadcast, the run is complete
```

## Read the live deployments (read-only, no key)

FairShare first, with nothing installed beyond Python 3:

```sh
python3 scripts/verify-claims.py            # both contracts, campaigns, receipts
python3 scripts/preview-fairshare-live.py   # the deployed bytecode, real vouchers
python3 live-evidence/fairshare_live_evidence.py   # dry run against the live state
cast call 0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD \
  "campaignCommitment(uint256)(uint256,uint256,uint256)" 1 \
  --rpc-url https://atlantic.dplabs-internal.com
```

The guard and monitor below read the earlier QuotaPolicy, whose rules are
allowlist shaped; FairShare's own readers are the scripts above, the SDK
client, and the live panel in `app/fairshare.html`.

```sh
npm ci --prefix guard   # only if the local verify has not done it already

# The predecessor QuotaPolicy judging a real context. It stays paused
# with 0 locked, so this answers PAUSED. FairShare above is unpaused
# and funded, locked 44.994981624 PROS, campaign 1 enrolled 6 of 100, Counter 50:
node guard/src/preflight.mjs check \
  --from 0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa \
  --to 0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d \
  --data 0x5c36b186 --gas-limit 200000 --max-fee-gwei 10

# Pause flag, epoch, vault, and per-sender usage in one snapshot:
node guard/src/monitor.mjs --once --senders \
  0xeC7C73F62887D5945E03Aa657f379897a43C22e7,0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa,0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d
```

## Deploy your own

The full stranger path, local proof first and then Atlantic step by
step, is `docs/DEPLOY_YOUR_OWN.md`. The local half is one command and
CI runs it on every push, so it cannot rot into a description of a path
nobody has walked:

```sh
bash scripts/deploy-your-own-local.sh
```

That deploys a mock registry, then your policy and Counter through the
real `script/Deploy.s.sol` on a disposable Anvil chain (local, labelled
local, never dressed up as Atlantic), asserts every configured value
from chain state including the registry cap and the PAUSED preview of
that fresh local deployment before its local lock, locks local test
funds, unpauses only after the lock reads
back, and ends at preview() ALLOW with the exact worst-case reservation,
reason-coded DENYs for the unlisted sender and one gas above the cap,
and the full exit cycle with locked and pending back to zero. Your own
A, B, and C and your own budgets and caps go through the environment,
and the assertions follow them.

FairShare has its own one command for a deployment of your own, local first:

```sh
bash scripts/deploy-fairshare-local.sh
```

That prices the registry cap from the water level (2 gwei and a 41
PROS ask by default), sizes one campaign from users and actions,
locks local test funds, unpauses, signs a real backend voucher
off chain, and gets ALLOW plus reason-coded DENYs from the contract
itself before the full exit cycle, 17 checks. A second team with its
own numbers runs the same order timed, users, guarantee, shared
actions, and cap from the environment, 15 checks:

```sh
TEAM_USERS=40 TEAM_GUARANTEED=10 TEAM_CAP_GWEI=3 \
  bash scripts/second-team-local.sh
```

That local chain is not an
Atlantic deployment and does not pretend to be one; ours is at
`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD` with every receipt in
`deployments/atlantic-2026-12-12.json`, and `docs/CAP_AND_WATER_LEVEL.md`
is the sizing argument it is funded against.

For Atlantic itself, the FairShare order is the one our receipts show:
deploy paused, registry cap before any lock, campaigns from the planner,
read every amount back, vouchers from a backend key separate from the
owner, lock second, unpause last (`docs/DEPLOY_YOUR_OWN.md`). The copyable
path below is the earlier QuotaPolicy in full. Prerequisites are Foundry,
Node, Python 3, and testnet wallets. The deployer key is testnet-only.

```sh
bash scripts/local-verify.sh   # bootstraps the pinned submodule; never reinstall it loose
cp .env.example .env           # fill in DEPLOYER_PRIVATE_KEY, ACCOUNT_A/B_ADDRESS
set -a; source .env; set +a    # export, or forge never sees the values
forge test                     # expect: 71 passed, 0 failed
forge script script/Deploy.s.sol --rpc-url $PHAROS_RPC_URL --broadcast --start-fresh
```

The script deploys paused, sets both sender rules, the target, both
selectors, and the registry cap, and stops there. Funding is a separate,
explicit step: `fundAndLock()` by the owner, or
`SponsorRegistry.lockFor(policy)` by whoever sponsors you. Read
`vaultStatus()`, confirm the lock, and only then `setPaused(false)`.
One practical note from the live run: `forge script` can fail against
the public Atlantic RPC on a block query (`PARAM_VERIFY_ERROR`), and
that RPC is rate limited, so keep calls spaced. That deployment
used `cast` with the same constructor arguments and configuration
calls, each hash recorded in `deployments/atlantic-2026-12-11.json`.
That path, copyable, with the Atlantic values:

```sh
set -a; source .env; set +a
forge build
# Constructor: registry, expected chain ID, gas cap, worst-case fee cap.
DEPLOY_JSON=$(cast send --json --rpc-url $PHAROS_RPC_URL --private-key $DEPLOYER_PRIVATE_KEY \
  --create $(forge inspect src/QuotaPolicy.sol:QuotaPolicy bytecode) \
  "constructor(address,uint256,uint256,uint256)" \
  0x6971878d08a820dcd2ac83a879752788ade4f6c5 688689 300000 6000000000000000)
# The address comes out of the receipt itself, nothing to fill in by hand:
POLICY=$(printf '%s' "$DEPLOY_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["contractAddress"])')
echo "QuotaPolicy: $POLICY"
# The Counter already deployed on Atlantic. Replace this one line only if
# you deployed your own target.
COUNTER=0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d
send() { cast send --rpc-url $PHAROS_RPC_URL --private-key $DEPLOYER_PRIVATE_KEY $POLICY "$@"; }
send "setSenderRule(address,bool,uint256,uint256)" $ACCOUNT_A_ADDRESS true 20000000000000000 25
send "setSenderRule(address,bool,uint256,uint256)" $ACCOUNT_B_ADDRESS true 10000000000000000 25
send "setTargetAllowed(address,bool)" $COUNTER true
send "setSelectorAllowed(address,bytes4,bool)" $COUNTER 0x5c36b186 true
send "setSelectorAllowed(address,bytes4,bool)" $COUNTER 0x3f8977bf true
send "setVaultMaxGasPrice(uint256)" 20000000000
# Stop here. The policy is paused; fund the registry lock, read
# vaultStatus() back, and only then setPaused(false).
```

The deploy script runs clean on Anvil, which is what
`local-verify.sh` proves every time, so either path lands the same
configuration.

| Parameter | Env var | Default |
| --- | --- | --- |
| Registry | `SPONSOR_REGISTRY_ADDRESS` | Atlantic SponsorRegistry |
| Existing Counter | `COUNTER_ADDRESS` | deploy a fresh one |
| Gas cap per transaction | `MAX_GAS_LIMIT_PER_TX` | 300,000 |
| Worst-case fee cap | `MAX_UPFRONT_COST_PER_TX_WEI` | 0.006 |
| Budget A / B | `BUDGET_A_WEI` / `BUDGET_B_WEI` | 0.02 / 0.01 |
| Transactions per epoch | `MAX_TRANSACTIONS_PER_EPOCH` | 25 |
| Registry gas-price cap | `VAULT_MAX_GAS_PRICE_WEI` | 20 gwei |
| Unpause at the end | `UNPAUSE` | `false` |

Why 300,000 gas: measured against the live contract, a standalone
`willPay` estimate is 146,521 gas for a sender's first approval in an
epoch (three cold usage slots), about 80,615 for later approvals, and
`Counter.ping()` alone estimates 36,878; the dry run in
`live-evidence/` records every estimate. A real sponsored approval
should land near 160,000, so a 200,000 cap would be uncomfortably
tight for honest transactions and 300,000 carries a wide margin. Why a 20 gwei
registry cap when the live price is 10: a cap with no headroom starts
rejecting honest transactions the moment the price moves.

## Evidence that exists today, and whose it is

Challenge 01 (identity and call isolation) and Challenge 02 (revert and
ledger forensics) ran on Atlantic against the organizer's
ChallengeSponsor (`0xfa219F1493D5ee63cEbC266327E40F0A299D431B`), before
either policy existed. They prove the protocol behaviour this design is
built on: spoofing fails, a tampered value fails, an approved revert
keeps its reservation, and an included rejection still charges the
sender. One address in those receipts deserves a name before you open
them: E1, E2, E4, E6, and E7 call the organizer kit's ReferenceApp
(`0x8c8bd92385a2945b1c9dc3e6e33b4b24e09c0983`, named case by case in
`evidence/cases.json`), because that is what the kata targeted. Only E3
calls our Counter. Verify all of them with one command. It asserts more than status:
transaction type, sender, target, payer, gas, QuotaReserved presence or
absence with the exact reserved amount, the sender balance delta across
the block, and who bore the fee, and it fails hard on any mismatch:

```sh
node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json
# "Summary: 6 passed, 0 failed, 0 TODO (no hash yet)"
```

The challenge asks for two boundary cases and a clean B control, with
at least one boundary proven on-chain. The mapping, so nobody has to
guess which receipt is which:

| Requirement | Case here | Where |
| --- | --- | --- |
| Boundary 1, on-chain | E1: zero-quota C spoofs A in `payerData`, included and denied, C bore the fee | Receipt below, asserted field by field |
| Boundary 2, on-chain | E2: value tampered to 1 wei, included and denied, A bore the fee | Receipt below, asserted field by field |
| Boundary 3, extra | E6: approved call reverts and keeps its whole reservation | Receipt below, QuotaReserved in the reverted receipt |
| Clean B control | E4: sponsored B transaction succeeds, sponsor bore the fee, B delta exactly 0 | Receipt below |
| Target control, extra | E3: B pays its own gas to our Counter in a plain type-2 transaction | Receipt below. This is not the required control; E4 is |
| FairShare's own boundaries | Voucher success, straddle, smallest step above the exact remainder then the remainder, the floor nobody else could spend, full campaign, revoked, stale epoch, forged and borrowed vouchers | On chain in `live-evidence/fairshare-evidence-live.json`, predictions first, and `scripts/preview-fairshare-live.py` against the deployed bytecode in labelled simulation on any day |
| The predecessor's boundaries | Gas cap, exact budget and one wei more, count, epoch, spoof, selector | `scripts/preview-live.py` in labelled simulation; that predecessor stays paused and unfunded, while FairShare is the funded contract with the fifteen on-chain receipts |

| Case | What it proves | Receipt |
| --- | --- | --- |
| E1 | Zero-quota sender (C spoof) is denied | [`0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9`](https://atlantic.pharosscan.xyz/tx/0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9): type `0x53`, status `0x0`, gas 29,120, C paid, A budget intact |
| E2 | Tampered call (value = 1 wei) is denied | [`0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d`](https://atlantic.pharosscan.xyz/tx/0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d): type `0x53`, status `0x0`, gas 27,399, A paid, A budget intact |
| E3 | Target control: B pays its own gas to our Counter, no sponsor | [`0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59`](https://atlantic.pharosscan.xyz/tx/0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59): type `0x2`, status `0x1`, gas 45,059, count became 1 |
| E4 | Clean B control: sponsored transaction succeeds, sponsor pays | [`0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b`](https://atlantic.pharosscan.xyz/tx/0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b): status `0x1`, gas 34,266, sender delta 0, sponsor paid |
| E5 | Every claim has a receipt | The output file `evidence/receipts.json` itself |
| E6 | A revert still consumes quota | [`0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf`](https://atlantic.pharosscan.xyz/tx/0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf): status `0x0`, gas 34,233, sender delta 0, reservation kept |
| E7 | An included rejection still charges gas | Same receipt as E1, explicit reuse: E1 proves the denial, E7 proves the sender-pays rule on it |

The matching rules in both contracts are pinned by tests rather than
asserted: spoofing and `payerData` tricks, forged and borrowed vouchers,
nonzero value, revert keeps the reservation, decline writes nothing. The
FairShare cases have now run through our own sponsor with predictions
published before the first transaction; their hashes are in
`SUBMISSION_PROOF.md`.

## The app

`app/` is two static pages, no build step. `fairshare.html` leads with the
deployed contract read live from Atlantic, no wallet: pause flag and locked
balance first, block, registry cap, both campaigns with their commitments,
the standing of A, B, and C in the evidence campaign, and the contract's own
`preview()` for B's fresh-epoch standing voucher, LIVE
against real state, unpaused and funded with 44.994981624 PROS locked,
campaign 1 enrolled 6 of 100 in epoch 1 and evidence epoch 2, Counter
50, beside a labelled SIMULATION, each answering
with the exact floor and surplus split the live state gives. Under it, a
one-click bench: each button sends one read-only `eth_call` to the
deployed `preview()` with one named change to B's standing voucher or
its context, both ceilings exactly, one wei above the fee ceiling, a
borrowed voucher, a flipped signature byte, and prints the ALLOW or
decline reason the bytecode returns, live state and all. Under that, a labelled
slider simulation: move the users, guarantee, surplus, and cap and watch
the quiet user's floor survive everyone else grinding, against a shared
pool with the same money. The panel and the sliders never pretend to be
each other. `index.html` is the earlier QuotaPolicy, predecessor and
fallback, read the same way. Serve it rather than opening
the file directly, since browser wallets often refuse file origins:
`python3 -m http.server -d app 8000`, then open `http://127.0.0.1:8000`.

The first thing on that page needs no wallet at all either. Its judge view
reads the whole earlier policy from Atlantic in one batched read-only request (the
public RPC is rate limited, so the page does not hammer it): pause flag
and locked balance first, block number, epoch, both caps, registry cap
and vault, target and selectors, Counter count, and the rule and usage
of A, B, and C. Beside each sender sit two preview() answers from the
deployed contract itself, labelled so they can never be confused: LIVE
against real state, which is DENY PAUSED for everyone because that
predecessor policy is in fact paused with 0 locked, and SIMULATION with
the pause slot cleared
inside a single `eth_call` only, which answers ALLOW for A and B with
the exact worst-case reservation and SENDER_NOT_ALLOWED for C, plus B at
300,000 gas against 300,001 under the table. No rule is reimplemented in
JavaScript, nothing is cached, and if the RPC does not answer the panel
says so and offers a retry instead of showing numbers it does not have.

Below that, connect a wallet on Atlantic
and it reads the live pause flag, epoch, registry vault, your rule and
usage, then asks the contract's `preview()` about a sponsored ping.
Only an `ALLOW` unlocks the exact 0x53 fields and sender digest. On
that predecessor page the answer is `PAUSED`, and the page says so.
FairShare, the funded contract, is unpaused with campaign 1 in epoch 1
and the evidence campaign in epoch 2, 44.994981624 PROS locked and
Counter 50. A browser wallet
cannot sign a raw 0x53 digest through the standard provider API, so the
signed send belongs to the lab CLI; the page never asks for a key.

## What is still open

1. **More outside use.** One independent outside tester, Maskur, has drawn on
   campaign 1, and 94 of 100 slots stand open in epoch 1. One tester
   and one transaction prove the path end to end; they do not prove
   adoption, and a second app, a second campaign operator, or repeat
   use across epochs is the natural next proof.

## Security notes

- Testnet only. Never put a mainnet key in `.env`, and never commit
  `.env`. No private key is stored anywhere in this repository; the
  only key in the tree is Anvil's well-known local test key in
  `scripts/local-verify.sh`, labelled as such.
- The owner can change rules and limits, all as on-chain events, but
  cannot approve a single transaction that breaks the rules. There is
  no override path. The owner is still fully custodial over organizer
  funds: exit and sweep are owner-only, and claim proceeds go to the
  owner whoever funded through `lockFor`. The 45 PROS lock rests on
  that one owner key.
- The campaign signer can advance the epoch itself. The commitment is
  a per-epoch ceiling, not a campaign total, so a leaked signer can
  spend, advance, and repeat. On this deployment the two commitments
  total 0.2145 PROS per epoch against 44.994981624 PROS locked, about
  210 fully spent epochs to drain, every advance visible on chain.
  One signer serves both campaigns here, so a leaked key reaches both.
- The floor guarantee is accounting, not solvability. `willPay` does
  not read the locked balance. The operator must sum every campaign
  and every epoch the signer may open against the locked balance.
- Surplus buckets are shared and can be burned. A sender with a valid
  voucher can draw surplus up to the per-sender cap, and two colluding
  senders in one bucket can empty it. No floor is touched by that.
- Spend is written only by an approval, only into the sender's own
  slots, and only ever adds. Configuration calls cannot restore used
  quota.
- Funds locked in SponsorRegistry, sent directly to the policy, or paid
  out by a claim all have an owner path back out. Nothing is trapped by
  design, and the registry cycle is tested end to end against a mock
  that enforces the full-exit and delay rules.
