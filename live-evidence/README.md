# QuotaGuard live evidence: which run, and the predecessor runbook

**FairShare is the run this entry asks for.**
[`FAIRSHARE_RUNBOOK.md`](FAIRSHARE_RUNBOOK.md) is the fifteen-step plan for
the deployed FairSharePolicy at
`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, funded by the organizer with
45 PROS locked at a 2 gwei cap, predictions published before the first
transaction, fifteen steps complete and verified, final locked balance
44.999204033 PROS at the end of that run. Campaign 1 carries its own
forty-six-step draw beside it, five disclosed team test wallets,
predictions in `evidence/campaign1-predictions.json`, receipts in
`evidence/campaign1-draw.json`, runner in `signer/campaign1-draw.mjs`,
ending locked 44.995096516 PROS, enrolled 5 of 100 in epoch 1, Counter
49. One independent outside tester, Maskur, then drew on campaign 1 from a wallet of his own, Counter 50, enrolled 6 of 100, locked 44.994981624 PROS, sender delta exactly 0 (`evidence/outside-user.json`). Start there.

This file is the earlier QuotaPolicy's runbook, kept whole because the
fallback is a real path: one ordered run that proves that contract through
its own sponsor on Pharos Atlantic (chain 688689), if the organizer would
rather fund the policy already read, about 410 PROS at its 20 gwei cap. The
runner is `quotaguard_live_evidence.py`, standard library Python, and its
default mode sends nothing. The two plans never share a state file, a
prediction file, or a campaign, and no receipt ever moves from one contract
to the other. FairShare's fifteen receipts are complete; no sponsored
transaction has run through this predecessor.

```bash
python3 live-evidence/quotaguard_live_evidence.py   # dry run, read-only RPC only
python3 live-evidence/quotaguard_live_evidence.py --validate-pack
python3 live-evidence/quotaguard_live_evidence.py --broadcast
python3 live-evidence/quotaguard_live_evidence.py --resume
```

Contracts and wallets:

| Role | Address |
| --- | --- |
| QuotaPolicy (payer, predecessor) | `0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05` |
| SponsorRegistry | `0x6971878d08a820dcd2ac83a879752788ade4f6c5` |
| Counter (target) | `0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d` |
| A, owner, budget 0.02 | `0xeC7C73F62887D5945E03Aa657f379897a43C22e7` |
| B, budget 0.01 | `0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa` |
| C, never allowlisted | `0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d` |

Rules on chain: 25 transactions per sender per epoch, gas cap 300000 per
transaction, worst-case fee cap 0.006 per transaction, Counter only, with
`ping()` `0x5c36b186` and `pingOrRevert(bool)` `0x3f8977bf`. The registry
cap is already 20 gwei. The policy stays paused until the lock lands.

## Signer adapter, and why it is not in this repository

Signing is a separate small program, kept outside this tree on purpose:
it imports the organizer starter kit 0x53 encoder as shipped
(Apache-2.0, never reimplemented here) and it is the only piece that
ever opens the private address pack. Everything a reviewer needs to
judge the boundary is the contract, which is this:

- One JSON request on stdin: chain, step kind, account label, expected
  address, pack path, nonce, gas limit, fees, target, value, data,
  payer, payer data. One JSON object on stdout, holding only `raw` and
  `hash`. The adapter has no RPC client, so it cannot send anything.
- Sponsored steps go through the kit encoder (sender digest over the
  eleven envelope fields, sender-only signing; the node builds
  `ISponsor.willPay(PaymentContext)`, selector `0x1e0cf379`, from the
  envelope, so the payer never signs). Owner steps are ordinary
  EIP-1559 type-2 transactions.
- A validate-pack request loads all three accounts in one process,
  derives their public addresses, and refuses unless every one matches,
  printing only those addresses; the runner calls it after preflight and
  before the confirmation prompt. At signing time the one named account
  is loaded again and refused unless its derived address matches the
  expected address exactly. A wrong or renamed pack entry can never
  sign, the transaction type is pinned by kind so an owner step can
  never be retyped legacy, and a private key never appears in
  arguments, logs, errors, or output.
- An offline dummy mode exists for tests with a public Anvil test key;
  it never opens the pack file, and this runner never asks for it.

Arming the runner takes two variables, and changes nothing about the
gates in front of it:

```bash
QUOTAGUARD_SIGNER_CMD="<adapter command>" \
QUOTAGUARD_PACK_PATH="<pack file outside this repository>" \
  python3 quotaguard_live_evidence.py --broadcast
```

Broadcast still needs all of it together: the explicit flag, a preflight
that passes with the locked balance at or above the floor below, all
three pack addresses validated, and the typed confirmation. Preflight runs first, so while the lock is short the
run is refused before the confirmation prompt, before any signing, and
before the pack file is ever opened. Dry mode holds a read-only RPC
whitelist that refuses a send before any network traffic.

## When the run may start

Preflight refuses to start unless all of these hold, read fresh from the
chain: chain 688689; policy owner is A; paused; epoch 1 with zero usage for
A and B; rules, target, and selectors exactly as above; C not allowlisted;
registry cap 20 gwei; no pending registry exit; no pending wallet
transactions; `eth_gasPrice` and the base fee at or below the signed
10 gwei; and the locked balance at or above 402 PROS.

The 402 figure: the kit docs put the water level at about 200 PROS for a
10 gwei cap and about 400 PROS for 20 gwei, from block maximum transaction
count times per-transaction gas limit times the payer cap. The exact block
parameters are not published, so 402 covers the rounding in "about" plus
more than a hundred times this plan's worst-case fee draw of about
0.015 PROS. The requested lock is about 410 PROS, the same level the
organizer's own ChallengeSponsor carries, so the floor should never bind.
If a smaller lock arrives, get the exact water level from the organizer
before touching the floor. Do not guess it down.

## The plan, with exact costs

Signed fees are fixed: 10 gwei with zero tip for every step except L8.
The live base fee read in the dry run was 1 gwei and `eth_gasPrice` was
10 gwei, the same shape as the earlier ChallengeSponsor receipts, where a
10 gwei signed fee settled at an effective 1 gwei. Quota always reserves
the worst case, gas limit times signed fee, whatever the settlement is.

| Step | Case | Gas limit | Max fee | Upfront | Gas paid by | Expected |
| --- | --- | ---: | ---: | ---: | --- | --- |
| L0 | A unpauses | 60000 | 10 gwei | 0.0006 | A | status 1 |
| L1 | B `ping()`, sponsored success | 250000 | 10 gwei | 0.0025 of B 0.01 | sponsor | status 1, B delta 0, QuotaReserved |
| L2 | C `ping()` | 120000 | 10 gwei | 0.0012 | C | status 0, SENDER_NOT_ALLOWED |
| L3 | A `pingOrRevert(true)` | 250000 | 10 gwei | 0.0025 of A 0.02 | sponsor | status 0, quota kept, QuotaReserved in receipt |
| L4 | A `ping()`, value tampered to 1 wei | 120000 | 10 gwei | 0.0012 + 1 wei | A | status 0, NONZERO_VALUE |
| L5 | B foreign selector `0xdeadbeef` | 120000 | 10 gwei | 0.0012 | B | status 0, SELECTOR_NOT_ALLOWED |
| L6 | B `ping()` at the exact gas cap | 300000 | 10 gwei | 0.003, B spent 0.0055 | sponsor | status 1 |
| L7 | B `ping()`, one gas above the cap | 300001 | 10 gwei | 0.00300001 | B | status 0, GAS_CAP_EXCEEDED |
| L8 | B `ping()`, exact remaining budget | 250000 | 18 gwei | 0.0045, B spent 0.01 of 0.01 | sponsor | status 1 |
| L9 | B `ping()` after exact exhaustion | 120000 | 10 gwei | 0.0012 | B | status 0, QUOTA_EXCEEDED |
| L10 | A advances the epoch | 60000 | 10 gwei | 0.0006 | A | status 1, epoch 2 |
| L11 | B `ping()` in the fresh epoch | 250000 | 10 gwei | 0.0025 of a fresh 0.01 | sponsor | status 1, B delta 0 |

Why these shapes:

- Gas limits come from measurement, not habit. In the dry run, standalone
  `willPay` estimates were 146521 gas for a first approval (three cold
  usage slots written), about 80615 for later approvals, and 47452 to
  68018 for declines. `Counter.ping()` alone estimated 36878. A real 0x53
  approval should land near 160000, so 250000 carries a wide margin under
  the 300000 cap, and 120000 is close to double the dearest decline.
  Owner calls estimated 39208 and 39235 against a 60000 limit.
- Declines are paid by the sender. That is the kit fee rule, and our own
  ChallengeSponsor receipts show it: C's included decline burned 29120 gas
  and A's 1 wei tamper burned 27399 gas, each charged to the sender at an
  effective 1 gwei, with no quota touched. QuotaPolicy reads more slots
  than ChallengeSponsor, hence the larger estimates above, but the payer
  is the same.
- The budget boundary runs on chain without stranding the project. B
  spends 0.0025, then 0.003 at the exact gas cap, then exactly the 0.0045
  remainder as 250000 gas at 18 gwei, still under the 20 gwei registry
  cap and the 0.006 per-transaction cap. L9 proves the exhausted decline,
  then the epoch turns and L11 proves the lazy reset, leaving B usable
  with 0.0075 of a fresh budget and A untouched in epoch 2.
- One wei above the remainder is preview only. No realistic gas and fee
  pair under the registry cap lands one wei above 0.0045, and a 1-gas
  envelope would be refused by the node before the policy saw it. The dry
  run records that pair at the exact L8 state: exact remainder ALLOW,
  remainder plus 1 wei QUOTA_EXCEEDED. The gas cap needs no such care:
  300001 is a realistic envelope, B can cover its upfront, so L7 runs on
  chain.
- Counter count should rise by exactly four across L1, L6, L8, and L11.

## Balances: enough, with the harsh reading

Balances read in the dry run on 11 Dec 2026: A 0.004335072998788222 PHRS
at nonce 17, B 0.019933940999954941 at nonce 3, C 0.003874564999134685 at
nonce 6. The check below assumes every sender-paid step burns its whole
gas limit at its whole signed fee, in order, and that each step must also
clear admission for its full upfront. Real charges at a 1 gwei base fee
should be roughly a twentieth of these numbers.

| Wallet | Balance | Sender-paid worst case | Headroom |
| --- | ---: | ---: | ---: |
| A | 0.004335072998788222 | 0.002400000000000001 | 0.001935072998788221 |
| B | 0.019933940999954941 | 0.005400010000000000 | 0.014533930999954941 |
| C | 0.003874564999134685 | 0.001200000000000000 | 0.002674564999134685 |

No faucet trip and no transfer between pack wallets is needed. If balances
ever fall short before the run, the free routes are the official faucet at
https://port.pharos.xyz/faucet (0.05 PHRS per 12 hours) or a small
testnet transfer from B, which holds the surplus. Either is a separate,
explicitly approved step. The runner never moves funds on its own.

### Owner calls, measured, and why no top-up is needed

Both owner steps are EIP-1559 type 2, pinned in the runner request and
again in the adapter, which refuses an admin step asked to be legacy.
That matters on Atlantic: `eth_gasPrice` read 10 gwei while the base fee
read 1 gwei and `eth_maxPriorityFeePerGas` read 0, so a type-2 call
signed at 10 gwei with zero tip settles at min(10, 1 + 0) = 1 gwei while
the base fee holds, where a legacy call would pay the whole 10 gwei.

Measured read-only on 11 Dec 2026, chain 688689, block 34399757, policy
paused in epoch 1, each estimate identical bare and as a type-2 shape
with a 60000 limit:

| Owner step | `eth_estimateGas` | At the live 1 gwei base fee | If the estimate burned at the full signed 10 gwei | Admission, 60000 x 10 gwei |
| --- | ---: | ---: | ---: | ---: |
| L0 `setPaused(false)` | 39208 | 0.000039208 PHRS | 0.00039208 | 0.0006 |
| L10 `advanceEpoch()` | 39235 | 0.000039235 PHRS | 0.00039235 | 0.0006 |
| Both | 78443 | 0.000078443 PHRS | 0.00078443 | one at a time |

The 60000 limit sits about 53 percent above each estimate. An estimate
is the minimum gas the call needs, not a promised `gasUsed`; a storage
refund can land the receipt below it, never above the limit. A held
0.004335072998788222 PHRS at that read, which is 433507 gas at a full
10 gwei. The whole plan asks A to pay for at most 240000 gas of limits
(L0 60000, the L4 decline 120000, L10 60000) plus 1 wei, 0.002400000000000001
at the harshest reading, leaving 0.001935072998788221, about 81 percent
above that worst case. The binding gate is really L3 admission: after a
worst-case L0, A must still show the 0.0025 sponsored upfront, so the
run needs A at 0.0031 or better at the start and A clears it by
0.001235072998788222. No top-up is needed, at the live base fee or at the
full signed fee.

Contingency, only if A ever falls below 0.0031 before the run: one plain
type-2 transfer of 0.002 PHRS from B to A, 21000 gas measured, costing B
0.002021 in total at a 1 gwei base fee or 0.00221 at a full 10 gwei,
against B headroom of 0.014533930999954941. It needs explicit approval at
execution time, it happens before any broadcast, and the dry run is then
repeated so the plan is rebuilt on B new nonce. Never top up mid-run:
the resume point checks every nonce exactly and would refuse, correctly.


## Safety order during broadcast

1. Preflight and balance checks, then all three pack accounts validated
   at once through the adapter, public addresses only, then the typed
   confirmation. One wrong, missing, or renamed pack entry stops the run
   whole before the prompt and before any transaction, so a bad B or C
   entry can never surface after L0 has unpaused the policy. Preflight
   still runs first, so a short lock refuses the run before the pack file
   is ever opened. `--validate-pack` runs that one gate on its own, with
   no RPC and no signing. An existing `evidence-live.json` stops a fresh
   broadcast and points at `--resume` instead.
2. Before each sponsored step, a live `preview()` from the real sender
   must return the exact expected reason, and usage and the Counter
   count must already match the plan model for that point. Any mismatch
   stops the run before signing.
3. Balance, usage, and Counter count are recorded, the transaction is
   signed, and its hash is written to the state file and fsynced before
   the bytes reach the network. The state file holds the full plan, the
   verified steps, and the next step, so it is also the resume state.
4. One transaction at a time. A send is never retried at the transport
   layer and never batched; reads may retry, a send may not. An "already
   known" answer means the node holds those exact bytes, so the runner
   waits for the recorded hash. A send error, a lost send response, or a
   180 second receipt timeout marks the step unclear and stops the run.
   Nothing unclear is ever resent automatically, because a decline that
   looks lost may still be included.
5. Each receipt is fetched twice and checked field by field: status,
   sender, target, transaction type (0x53 sponsored, type 2 owner), the
   payer reported by the node, which must be this policy, QuotaReserved
   presence or absence with the exact reserved upfront and usage, sender
   delta (exactly zero for approvals, negative for sender-paid steps),
   and usage, Counter count, pause, and epoch asserted against the plan
   arithmetic before and after the step. One failed check stops the run
   with everything saved.

## Resume and manual recovery, per stop point

```bash
python3 quotaguard_live_evidence.py --resume
python3 quotaguard_live_evidence.py --resume --allow-resign-unclear
```

Resume re-reads every verified hash from the chain and never repeats a
step that has a receipt. Before anything new is signed it requires the
chain to sit exactly at the recorded point: static rules and the lock
floor, pause, epoch, Counter count, all three usage views, and all three
nonces with nothing pending, then the remaining balances, then the same
three-account pack validation, then a typed RESUME confirmation. The
plan model covers any prefix, including the epoch turn, where usage
views reset to zero by design and must not be misread as lost quota.

| Stop point | What the state file shows | Recovery |
| --- | --- | --- |
| Preflight refused | no state file, nothing sent | Fix the named fact, usually the lock. Rerun the dry run, then `--broadcast`. |
| Pack validation failed | no new transaction; fresh runs have no state file yet | Fix the pack entry the adapter named, prove it with `--validate-pack`, then start or resume again. Keys are never printed to debug this. |
| Preview or before-state mismatch | `stopped` with the step and the live reading, no record for that step | Read the chain first. If the cause is gone and the chain is back at the recorded point, `--resume` continues from that step. If usage, Counter, or a nonce really moved, the exact-budget arithmetic is gone: stop and replan the remainder as a newly approved plan. Never edit the state file to make it match. |
| Unclear, but a receipt exists | last record `signed`, `submitted`, `send-error`, `unknown-timeout`, or `unknown-transport` | Plain `--resume`. It verifies that receipt in full against the plan and the before-state on disk, marks it recovered, and continues without any resend. |
| Unclear, transaction known, no receipt | same unclear record, node knows the hash | Wait. Send nothing else from that account, it would queue behind or fight the nonce. Resume once the receipt lands. |
| Unclear, no receipt and no transaction | same unclear record, chain has never seen the hash | Check the explorer and the account nonce by hand first. Then `--resume --allow-resign-unclear`: every resume-point check must pass, balance, usage, and Counter must be unchanged since the unclear send, and signing is deterministic, so the re-signed hash must come back identical to the recorded one or nothing is sent. |
| Receipt mismatch | last record `mismatch` with every check saved | Never resumed automatically. Keep the original file untouched and read the receipt on the explorer and over RPC. If the divergence is real, a wrong status, usage, Counter, payer, or delta, the run is over as planned: keep the evidence exactly as it is and get a newly approved plan for whatever remains. Only if the step provably landed as planned and the verifier misread a node field shape: fix the verifier with a test, copy the state file, set that one record back to `unknown-timeout` in the copy with hash and before-state intact, and `--resume` the copy, so the runner re-verifies the receipt in full itself. |
| Chain not at the recorded point | resume refusal naming pause, epoch, Counter, usage, or a nonce | Somebody or something else touched the policy or a wallet. Identify that transaction before anything else. A mid-run top-up lands here by design. Do not force it. |
| Lock below the floor at resume | resume refusal on the 402 floor | Possible only if the lock started barely above the floor and fees drew it down. Get the exact water level or a top-up from the organizer. Never lower the floor by guessing. |

Step notes worth having at 2 a.m.: if L0 landed the policy is unpaused,
so a fresh `--broadcast` is wrong even if nothing else ran, resume is
the only path. L3 is supposed to end status 0 with QuotaReserved in the
receipt, that is the proof, not a failure. After L8, B usage is exactly
0.01 of 0.01 until L10 turns the epoch. After L10 every usage view reads
zero in epoch 2 while the old slots still hold epoch 1 numbers. L11
leaves the system usable, and a completed state file resumes to
"nothing to send".

The dummy proof for all of this is in the offline test: a fake chain
applies each planned step exactly once and records every send, and five
resume scenarios pass, a landed unclear step recovered without a resend,
a lost unclear step refused without the flag and then re-signed to the
identical hash, a mismatch refused, a moved chain refused, and a preview
stop resumed from its step.

## Dry run results, 11 Dec 2026

Full machine-readable output: `dry-run-report.json`. Transactions sent: 0.
No key was read.

- Live state matched the plan exactly: paused, epoch 1, cap 20 gwei,
  locked 0, no pending exit, withdrawal delay 256 blocks, Counter count 1,
  budgets and allowlists as configured, zero usage, nonces 17, 3, 6.
- The only broadcast blocker was the lock: 0 PROS against the 402 floor.
- Every sponsored case previewed PAUSED against live state, which is the
  honest answer today. With the pause slot cleared inside an `eth_call`
  state override only, and per-sender usage overridden to the exact state
  before each step, all ten sponsored cases returned their expected reason:
  ALLOW, SENDER_NOT_ALLOWED, ALLOW, NONZERO_VALUE, SELECTOR_NOT_ALLOWED,
  ALLOW, GAS_CAP_EXCEEDED, ALLOW, QUOTA_EXCEEDED, and ALLOW again in the
  fresh epoch. Overridden spend and remainder values came back exact,
  which also confirms the storage layout used for the overrides.
- Budget boundary pair at the L8 state: exact ALLOW, plus 1 wei
  QUOTA_EXCEEDED.
- `willPay` and target gas estimates are listed above and in the report.
- Pack validation was run separately through the adapter on 11 Dec
  2026: 3 of 3 public addresses matched A, B, and C above, nothing
  signed, no key printed. The dry run itself read no key.
- Offline checks pass, plan, broadcast gates, pack gate, the send
  retry ban counted attempt by attempt, and dummy resume 5 of 5: `python3 live-evidence/test_quotaguard_live_evidence.py`.
- Broadcast mode was exercised while the lock is short and refused at
  preflight on the lock alone, before the confirmation prompt. Nothing
  was signed and nothing was sent.

## Remaining risks

- The exact water level is unpublished. The 402 floor and the requested
  410 lock keep this theoretical, but a lock between 400 and 402 would
  need the organizer's exact figure first.
- Node behaviour around 0x53 admission is proven for ChallengeSponsor,
  not yet for this policy. The live preview check before every step, wide
  gas margins, and stop-on-surprise order bound the damage to one step.
- L8 signs 18 gwei. That is under the 20 gwei registry cap, but if the
  base fee ever rose near the signed fees, preflight already refuses the
  run above 10 gwei, so the plan would be repriced before L8 mattered.
- A sender delta of exactly zero assumes nobody else touches these
  wallets mid-run. Keep the run exclusive; an unrelated transfer would
  stop the run at the check, which is the safe failure.
- Receipt field shapes were checked live against the earlier
  ChallengeSponsor 0x53 receipts: Atlantic reports the payer on both the
  transaction and the receipt, and the verifier requires it to be this
  policy. A shape surprise still stops the run with the raw receipt saved
  for inspection rather than guessing, and the recovery list above says
  exactly how a shape-only mismatch may be re-verified.
