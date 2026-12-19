# FairShare live evidence runbook

One ordered run that proves QuotaGuard FairShare through its own sponsor on
Pharos Atlantic (chain 688689). The run is complete. The policy is deployed
at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, source verified, funded by
the organizer with 45 PROS locked at a 2 gwei registry cap in
`0x3d828efc82c135e14e3ee8a6a9ea00a328b6071aec3ad9e244b5b9d87312cff0`
(block 34503342), campaign 1 product-sized and campaign 2 sized from this
runner's own `--campaign-params` (`deployments/atlantic-2026-12-12.json`).
The fresh dry run against the funded address found no preflight problem and
no broadcast blocker, all twelve sponsored cases exact in labelled
simulation. Predictions were written to `fairshare-predictions.json` before
F0, fifteen steps ran one at a time with every receipt checked before the
next, and the final read-back at block 34,504,974 is not paused, locked
44.999204033 PROS, epoch 2, B enrolled on half a fresh floor, Counter 7.
The record is `fairshare-evidence-live.json`. Campaign 1 carries its
own forty-six-step sponsored draw beside this run, five disclosed team
test wallets sharing one bucket, predictions written before the first
transaction in `evidence/campaign1-predictions.json`, receipts checked
step by step in `evidence/campaign1-draw.json`, runner
`signer/campaign1-draw.mjs`, ending locked 44.995096516 PROS, campaign
1 enrolled 5 of 100 in epoch 1, Counter 49, this evidence campaign
untouched in epoch 2. One independent outside tester, Maskur, then drew on campaign 1 from a wallet of his own, Counter 50, enrolled 6 of 100, locked 44.994981624 PROS, sender delta exactly 0 (`evidence/outside-user.json`). This file remains the runbook
the run followed, and the recovery list below is the one that stood behind
it. Passages written as gates for that run, such as the paused start, the
epoch 1 start, and the lock floor, describe the starting point the runner
required; they are not the standing state named above. Three trust
boundaries also stand behind the receipts. The campaign signer can advance
its campaign epoch without the owner, so a campaign commitment bounds
reservations per epoch, not a lifetime total across epochs. Locked funds
are custodial with the owner: exit and sweep are owner calls, and claim
proceeds go to the owner even when another account funded the payer
through `lockFor`. The floor is accounting, not a solvency proof:
`willPay` does not read the locked balance, so the operator must sum
commitments across every campaign and every epoch that may run and keep
that total inside the lock. The runner is `fairshare_live_evidence.py`,
standard library Python, and its default mode sends nothing. The QuotaPolicy run beside it
keeps its own runner and its own runbook; the two plans never share a state
file, a prediction file, or a campaign.

```bash
python3 live-evidence/fairshare_live_evidence.py --campaign-params
python3 live-evidence/fairshare_live_evidence.py            # dry, read-only RPC only
python3 live-evidence/fairshare_live_evidence.py --validate-pack
python3 live-evidence/fairshare_live_evidence.py --broadcast
python3 live-evidence/fairshare_live_evidence.py --resume
```

## What the deployment hands this runner

The runner hardcodes none of the deployment, even now that it exists, so
the same code runs a stranger's deployment and the dummy chain. One record, `live-evidence/fairshare-deployment.json`
(shape in `fairshare-config.TEMPLATE.json`, or any file named by `--config`
or `$FAIRSHARE_CONFIG`), carries exactly what the deployment created:

- the FairShare address, the evidence campaign id, the campaign count, and
  the campaign backend signer address;
- the five standing vouchers as 384 bytes of `payerData` each, issued with
  the SDK `issueVoucher` from the shapes `--campaign-params` prints.

The registry `0x6971878d08a820dcd2ac83a879752788ade4f6c5`, the Counter
`0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d`, and the three pack wallets
default to the live Atlantic addresses in the runner. A disposable local
chain may name its own in the same file, which is how the dummy chain test
runs this exact code. Vouchers are public, sender-bound bytes; the backend
key that signed them is never asked for here, and no key of any kind belongs
in the record.

Every voucher is validated before any RPC call: campaign, sender, target,
selector, epoch, generation, voucher id, gas and fee ceilings, clean
padding, canonical `v`, low `s`. The signature itself is proven by the
contract. Dry simulations and the live preview before each step run the
real `ecrecover`, so a voucher from the wrong key stops the run as
`VOUCHER_SIGNATURE_INVALID` instead of being discovered on chain.

## The evidence campaign, and why these numbers

`--campaign-params` prints them from the runner that will judge them, so
the deployment never copies a number by hand. Constructor: the live
registry, chain 688689, gas cap 300,000, worst-case fee cap
600,000,000,000,000 wei, paused at birth. Registry cap 2 gwei, set before
any lock. Two campaigns: one sized like a real campaign by the SDK planner,
and this one, sized so every boundary is reachable exactly with realistic
envelopes:

| Field | Value |
| --- | ---: |
| Guaranteed floor per sender | 600,000,000,000,000 wei |
| Shared surplus, one bucket | 900,000,000,000,000 wei |
| Surplus one sender may hold | 450,000,000,000,000 wei |
| Slots | 2 senders, 25 transactions each, 1 bucket |
| Whole commitment | 2,100,000,000,000,000 wei |

One ordinary envelope is 250,000 gas at 1.2 gwei, a reservation of
300,000,000,000,000 wei, and the floor holds two of them. The bucket is
exactly twice one sender's surplus share, the most the contract allows one
sender to hold, so a sender who exhausts everything reachable still leaves
half the bucket standing. Two slots mean C's genuine voucher can arrive to
a full campaign. One bucket, because buckets exist to keep a large campaign
parallel, not to multiply a two-person budget on paper. The commitment is
tiny against the lock on purpose: the water level prices admission, and
this campaign prices boundaries.

Fees sign close to the base fee. The live base fee read on 12 Dec 2026 was
1 gwei while `eth_gasPrice` said 10 gwei, a suggestion receipts do not
settle at (`docs/CAP_AND_WATER_LEVEL.md`). Envelopes sign 1.2 gwei, the
straddle 1.8 because its reservation has to cross the floor exactly, owner
calls 2 gwei type 2. Preflight gates on the base fee, never on the
suggestion, and every step re-reads the base fee before signing: above the
signed fee the run stops and waits, because quietly raising a fee would
move a reservation and break the published prediction.

One arithmetic honesty, stated here so the evidence never overclaims. A
reservation is `gasLimit` times `maxFeePerGas` and the fee must reach the
base fee, so the smallest step above an exact remainder on a real chain is
`gasLimit` wei, here 250,000 wei, one wei of fee per gas. That is F4. The
1 wei edge is proven in the Foundry suite and claimed as local proof only.

## When the run may start

Preflight refuses unless all of these hold, read fresh from the chain:
chain 688689 and the policy built for it; code at the policy, Counter, and
registry; the policy wired to that registry; owner is A with no transfer
pending; paused; policy caps exact; registry cap exactly 2 gwei; no pending
registry exit; campaign count as configured; the evidence campaign active,
signed by the configured backend, generation 1, epoch 1, nobody enrolled,
every amount exact to the wei; A's voucher not yet revoked; zero usage and
a whole bucket; no pending wallet transactions; base fee at or below the
signed 1.2 gwei; and the locked balance at or above 40.2 PROS.

The 40.2 figure: the published water level at a 2 gwei cap is 40 PROS
(twenty billion gas times the cap, about 200 PROS at 10 gwei and about 400
at 20, with the exact block parameters unpublished). The floor adds the
same half percent of room for the rounding in "about" that the 20 gwei
runner carries at 402, plus more than a hundred times this plan's
worst-case fee draw. The requested lock is 41 PROS, the organizers' own
2.5 percent margin, so the floor should never bind. A lock between 40 and
40.2 needs the exact water level from the organizer first. Do not guess it
down.

## Predictions first

The full prediction for every step is a file, not a promise: reason and
preview field by field, status, floor and surplus split, usage of all three
senders and the bucket before and after, campaign epoch, enrollment and
revocation flag, Counter count, and the sender delta rule. The honest
sequence is to write it from the dry run, publish it where a judge can see
the timestamp, and only then broadcast:

```bash
python3 live-evidence/fairshare_live_evidence.py \
  --predictions live-evidence/fairshare-predictions.json
# publish that file, then:
python3 live-evidence/fairshare_live_evidence.py --broadcast
```

Broadcast writes the same file itself if it does not exist, fsynced before
the pack file is opened and before the confirmation prompt, and a
prediction file holding different content stops the run whole. Predictions
are published before a run, never edited into agreement with one. They name
nonces and the starting Counter count, so nothing may touch the three
wallets or the Counter between publishing and broadcasting; if something
does, that is a newly approved plan with a new prediction file, said out
loud.

## The plan, with exact costs

Reservation means `gasLimit` times signed fee, the worst case the contract
holds whatever settlement is. Declines reserve nothing and are paid by the
sender; that is the kit fee rule our earlier Atlantic receipts show.

| Step | Case | Fee | Reservation | Paid by | Expected |
| --- | --- | ---: | ---: | --- | --- |
| F0 | A unpauses | 2 gwei, 100,000 gas | none | A | status 1 |
| F1 | A `ping()` on a standing voucher | 1.2 gwei | 300,000,000,000,000 floor | sponsor | status 1, A enrolled, delta 0 |
| F2 | B `ping()`, the clean control | 1.2 gwei | 300,000,000,000,000 floor | sponsor | status 1, B enrolled, delta 0 |
| F3 | A `ping()` straddling both layers | 1.8 gwei | 450,000,000,000,000: 300 floor + 150 surplus, in 10^12 wei | sponsor | status 1, split in the log |
| F4 | A `ping()`, smallest step above the remainder | 1,200,000,001 wei | 300,000,250,000,000 refused | A | status 0, SURPLUS_SENDER_CAP, nothing written |
| F5 | A `ping()`, the exact remaining surplus | 1.2 gwei | 300,000,000,000,000 surplus | sponsor | status 1, A spent to the wei |
| F6 | A `ping()` after exact exhaustion | 1.2 gwei | refused whole | A | status 0, SURPLUS_SENDER_CAP |
| F7 | B `ping()`, the floor nobody else could spend | 1.2 gwei | 300,000,000,000,000 floor | sponsor | status 1, delta 0 |
| F8 | C `ping()`, valid voucher, campaign full | 1.2 gwei | refused | C | status 0, CAMPAIGN_FULL |
| F9 | B `pingOrRevert(true)` | 1.2 gwei | 300,000,000,000,000 surplus, kept | sponsor | status 0, BudgetReserved in the receipt |
| F10 | A revokes A's ping voucher | 2 gwei, 100,000 gas | none | A | status 1 |
| F11 | A `ping()` on the revoked voucher | 1.2 gwei | refused | A | status 0, VOUCHER_REVOKED |
| F12 | A advances the campaign epoch | 2 gwei, 100,000 gas | none | A | status 1, epoch 2 |
| F13 | B `ping()` on last epoch's voucher | 1.2 gwei | refused | B | status 0, VOUCHER_EPOCH_STALE |
| F14 | B `ping()` in the fresh epoch | 1.2 gwei | 300,000,000,000,000 floor | sponsor | status 1, left usable |

Why these shapes:

- F1 is the whole admission story in one receipt. No onboarding transaction
  ever happened for A; one backend signature carried in `payerData` enrolls
  the sender and reserves from a guaranteed floor, and the same bytes
  sponsor F3 and F5 because the voucher stands for the epoch.
- F4 runs before F5 on purpose. The smallest expressible step above the
  exact remainder is declined whole, with usage asserted untouched, and
  then the exact remainder passes. F6 proves the exhausted state after it.
  A short surplus never becomes a partial reservation at any point.
- F7 is the no-starvation receipt, and it is why B's control comes early.
  A has drained everything A can reach, floor, personal surplus share, and
  half the bucket, and B still draws the exact rest of B's floor. Half the
  bucket is still standing at that moment, because no campaign this
  contract creates lets one sender hold more than half of one.
- C's voucher at F8 is genuine in every field. Admission closes because
  both guaranteed floors are taken, instead of diluting a promise already
  made. The preview prediction names C's whole untouched floor and a cost
  the contract never reaches, which is how the check stays exact.
- F9 spends B's surplus, not a fresh budget, so the revert lands inside the
  same arithmetic: the bucket ends the epoch with
  150,000,000,000,000 wei nobody could reach alone. A reverting call is
  not a free call, and the reservation log sits in the reverted receipt.
- Revocation and expiry need no clock and get one receipt each. F11 refuses
  the same bytes that sponsored F1, F3, and F5. F13 refuses a genuine
  signature from a dead epoch while the old slots still hold epoch 1
  numbers, and F14 proves the lazy reset and leaves the system usable
  instead of spent for the proof.
- The Counter rises by exactly six, at F1, F2, F3, F5, F7, and F14.
- Gas limits come from measurement. On the dummy chain the real contract's
  standalone `willPay` estimates were 128,186 for a first approval, 129,590
  for the straddle, 88,242 to 113,886 for later approvals, and 59,259 to
  79,391 for declines, each including intrinsic gas, with `Counter.ping()`
  measured at 45,059 the same way in the local deployment. A 250,000
  envelope carries headroom under the 300,000 cap for the node's own frame
  accounting, which has not been measured live and is not claimed here.
  Owner calls estimated 29,849 to 50,887 against a 100,000 limit.

## Balances: enough, with the harsh reading

The check assumes every sender-paid step burns its whole gas limit at its
whole signed fee, in order, and that every sponsored envelope must also
clear admission for its full upfront before the sponsor is asked. The
deployment settled at the 1 gwei base fee rather than the 2 gwei worst case
the plan was priced against, so the pack read back at block 34,434,091 is
healthier than the projection: A at 0.006050562998788222 PHRS, B at
0.014412940999954941, C untouched at 0.003874564999134685, nonces 21, 4, and
6. Against even the harsher projected pack the table below was pinned:

| Wallet | Sender-paid worst case | Reading |
| --- | ---: | --- |
| A | 0.001500000250000000 | three owner calls, three declines, the F4 fee wei included |
| B | 0.000300000000000000 | the stale-epoch decline |
| C | 0.000300000000000000 | the full-campaign decline |

All three cover it in sequence, admission included, and the offline test
pins those figures. Real settlement did leave A well above the projection,
and declines should charge near their measured gas, not their limits. The runner re-reads live balances at
preflight and at every resume and refuses on the same harsh reading, so a
projection is never what a broadcast stands on. If a wallet ever falls
short before the run, a small testnet transfer is a separate, explicitly
approved step taken before predictions are published, never mid-run: the
resume point checks every nonce exactly and would refuse, correctly.

## Safety order during broadcast

The signer adapter contract is the one in `README.md` here, unchanged: one
JSON request on stdin, only raw and hash on stdout, sponsored steps through
the starter kit 0x53 encoder, owner steps type 2 pinned by kind, the pack
validated by public address, the one named account rechecked at signing
time, no RPC client in the adapter. The one difference is `payerData`: the
384 voucher bytes ride into the envelope untouched. That path was exercised
against the real adapter in its dummy mode with this plan's hardest
envelope, F4 at 1,200,000,001 wei of fee and 384 voucher bytes: a 0x53 raw
transaction, deterministic hash across signings, nothing sent.

1. Preflight and balance checks, predictions written and fsynced, all three
   pack accounts validated at once through the adapter, public addresses
   only, then the typed confirmation. Preflight runs first, so while the
   lock is short the run is refused before the prediction file, before the
   prompt, and before the pack file is ever opened. An existing state file
   stops a fresh broadcast and points at `--resume`.
2. Before each sponsored step, a live `preview()` from the real sender must
   equal the prediction field by field, zeros included, the base fee must
   sit at or below the signed fee, and the whole chain snapshot must already
   match the plan model for that point. Any mismatch stops the run before
   signing.
3. The snapshot and preview are recorded, the transaction is signed, and
   its hash is written to the state file and fsynced before the bytes reach
   the network.
4. One transaction at a time. A send is never retried at the transport
   layer and never batched. An "already known" answer means the node holds
   those exact bytes, so the runner waits for the recorded hash. A send
   error, a lost send response, or a 180 second receipt timeout marks the
   step unclear and stops the run. Nothing unclear is ever resent
   automatically.
5. Each receipt is fetched twice and checked field by field: status,
   sender, target, transaction type, the payer the node reports, which must
   be this policy, `BudgetReserved` and `SenderEnrolled` presence or
   absence with the exact split, the preview reason recorded before the
   send, sender delta (exactly zero for approvals, negative for sender-paid
   steps, the other two wallets still), and the whole snapshot after the
   step, pause, epoch, generation, enrollment, revocation flag, Counter,
   and floor, surplus, bucket, and count for all three senders, asserted
   against the plan arithmetic. One failed check stops the run with
   everything saved.

## Resume and manual recovery, per stop point

```bash
python3 live-evidence/fairshare_live_evidence.py --resume
python3 live-evidence/fairshare_live_evidence.py --resume --allow-resign-unclear
```

Resume refuses a state file from a different policy, campaign, or voucher
set, re-reads every verified hash from the chain, and never repeats a step
that has a receipt. Before anything new is signed it requires the chain to
sit exactly at the recorded point: static facts and the lock floor, pause,
epoch, generation, enrollment, revocation flag, Counter, all three usage
views, and all three nonces with nothing pending, then the remaining
balances, the same three-account pack validation, and a typed RESUME
confirmation. The model tracks stored slots beside the views, so the epoch
turn, where views read zero while slots hold epoch 1 numbers, is a resume
point like any other and never misread as lost budget.

| Stop point | Recovery |
| --- | --- |
| Preflight refused | No state file, nothing sent. Fix the named fact, usually the lock. Dry run again, then broadcast. |
| Prediction file differs | Somebody touched a wallet, the Counter, or the plan after publishing. That is a newly approved plan with a new prediction file, said out loud. Never edit predictions into agreement. |
| Pack validation failed | Fix the pack entry the adapter named, prove it with `--validate-pack`, start or resume again. Keys are never printed to debug this. |
| Preview, base fee, or before-state mismatch | The state file holds `stopped` with the live reading and the prediction. If the cause is gone and the chain is back at the recorded point, `--resume` continues from that step. If usage, Counter, or a nonce really moved, the exact arithmetic is gone: stop and replan the remainder as a newly approved plan. |
| Unclear, but a receipt exists | Plain `--resume`. It verifies that receipt in full against the plan and the before-state on disk and continues without any resend. |
| Unclear, transaction known, no receipt | Wait. Send nothing else from that account. Resume once the receipt lands. |
| Unclear, no receipt and no transaction | Check the explorer and the account nonce by hand first. Then `--resume --allow-resign-unclear`: every resume-point check must pass, the chain snapshot must be unchanged since the unclear send, and the re-signed hash must come back identical or nothing is sent. |
| Receipt mismatch | Never resumed automatically. Keep the original file untouched and read the receipt on the explorer and over RPC. If the divergence is real, the run is over as planned: keep the evidence exactly as it is and get a newly approved plan for whatever remains. Only if the step provably landed as planned and the verifier misread a node field shape: fix the verifier with a test, copy the state file, set that one record back to `unknown-timeout` in the copy with hash and before-state intact, and resume the copy so the runner re-verifies the receipt in full itself. |
| Chain not at the recorded point | Somebody or something else touched the policy, the Counter, or a wallet. Identify that transaction before anything else. Do not force it. |
| Lock below the floor at resume | Possible only if the lock started barely above 40.2 and fees drew it down. Get the exact water level or a top-up from the organizer. Never lower the floor by guessing. |

Step notes worth having at 2 a.m.: if F0 landed the policy is unpaused, so
a fresh broadcast is wrong even if nothing else ran. F4 and F6 are supposed
to end status 0 with no reservation log; F9 is supposed to end status 0
with one. After F5, A is spent to the wei until the epoch turns, and that
is the proof, not a stall. After F12 every usage view reads zero in epoch 2
while the old slots still hold epoch 1 numbers. F14 leaves B enrolled with
half a fresh floor and the whole fresh surplus share.

## Local proof, and what it does not prove

```bash
python3 live-evidence/test_fairshare_live_evidence.py
python3 live-evidence/test_fairshare_dummy_chain.py
```

The offline test pins the Keccak vectors, voucher refusals, the fifteen
steps and their nonces, the boundary arithmetic to the wei, the model at
every point the proof turns on, preview zeros, storage packing, the dry
whitelist, the harsh balance reading, every preflight gate, prediction
immutability, and the shape of the one send path.

The dummy chain test runs this runner against the real compiled
FairSharePolicy, Counter, and registry mock on a disposable Anvil chain,
with real backend-signed EIP-712 vouchers. Anvil has no native 0x53, so a
named dummy node plays only the Pharos node's part: it calls `willPay` from
the sender exactly as the node builds it, executes the target only on an
approval, keeps the reservation when the target reverts, charges declines
to the sender, restores an approved sender's balance because the sponsor
paid, and reports the type and payer Atlantic reports. Nonces are
virtualized, because one sponsored envelope is two local transactions here
and one there. Every decision, reason, split, slot, and log is the
contract's own, which is also what proves the dry run's storage overrides:
a wrong slot or shift would fail there, not on Atlantic. Scenarios: lock
zero refused before anything is written, the dry run with all twelve
simulations exact, the full fifteen steps, an unclear F5 that landed and
is recovered from its receipt with fifteen sends for fifteen steps, a
mismatch refused, and a lost F9 refused without the flag and then re-signed
to the identical hash.

What local proof could not give, the live run then measured: the node's
own 0x53 frame gas for a signature-checking `willPay` (56,303 to 133,515
gas across the twelve sponsored steps), admission at a 1.2 gwei signed fee
under a 2 gwei cap, and receipt field shapes for this policy, payer
reported on transaction and receipt alike. The live preview before every
step, wide gas margins, and the stop-on-surprise order bounded any of
those to one step with everything saved. The receipts are in
`fairshare-evidence-live.json` and `SUBMISSION_PROOF.md`.

## Remaining risks

- The exact water level is unpublished. The 40.2 floor and the requested 41
  keep this theoretical, but a lock between 40 and 40.2 would need the
  organizer's exact figure first.
- A base fee above 1.2 gwei on the day stops the run before signing. The
  plan would be repriced as a whole, budgets and predictions together,
  never patched step by step.
- Node behaviour around 0x53 admission for this policy at these fees is
  no longer an open question for the completed run: all 15 of 15 steps
  finished through FairShare as payer, ending unpaused at epoch 2 with
  44.999204033 PROS locked and Counter at 7, and the forty-six campaign
  1 steps finished through the same payer ending locked 44.995096516
  PROS with Counter at 49, and one independent outside tester, Maskur, then drew on
  campaign 1 ending locked 44.994981624 PROS with Counter at 50. A different fee, cap, or
  lock size is a different admission question and needs its own reading.
- A sender delta of exactly zero assumes nobody else touches these wallets
  or the Counter mid-run. Keep the run exclusive; an unrelated transfer
  stops it at the check, which is the safe failure.
- The evidence campaign is deliberately small. A judge who reads only its
  commitment misses the product campaign beside it, so the evidence mail
  should name both and say which one carries the boundaries and why.
