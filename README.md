# QuotaGuard: a deterministic, registry-wired sponsorship policy for Pharos

A custom `willPay` policy contract, a preflight guard, a monitor, a
scripted live evidence run, and a minimal gasless app. Built for the
Build Gasless on Pharos Developer Challenge, custom `willPay` policy
track, on Atlantic Testnet (chain ID 688689).

**Author: Andi Pangeran Maulana, cohort_88.** Solo entry. MIT, with the
chain-dictated `src/ISponsor.sol` interface under Apache-2.0; see
`LICENSE`.

**One sentence:** QuotaGuard lets a sponsor pay gas for its users'
transactions while guaranteeing, deterministically and on-chain, that
every allowlisted sender stays inside a personal worst-case budget and
transaction count per epoch, that no single transaction passes the gas
and fee caps, that only listed targets and selectors can be called at
all, and that every wei locked for the sponsor always has a way back
out. Targets and selectors are allowlists, not budgets, and there is no
aggregate cap: sender budgets are sized by the owner against the lock,
which `docs/QUOTA_RULES.md` states as a trust assumption rather than
hiding it.

## Judge it fast: five steps, honest clock

Prerequisites first, so nothing ambushes you halfway: Python 3 and Node
for steps 1 to 3, plus Foundry (`forge`, `anvil`, `cast`), git, and curl
for step 4. The clock, stated plainly: steps 1 to 3 are read-only calls
to the public Atlantic RPC and take as long as that RPC takes to answer:
measured on 11 Dec 2026, about 78, 40, and 12 seconds, so roughly two
minutes for the three together when the RPC is calm. That RPC is rate
limited, so run them one at a time rather than in parallel. Step 4 is a few minutes the
first time on a fresh machine, mostly downloads, and about a minute
after. So the whole path is five steps, not a literal five minutes from
a bare clone; anyone who already has the toolchain gets close. The same
three read-only scripts also run in CI once a day and on demand
(`.github/workflows/live-checks.yml`), kept apart from the offline push
workflow so a public RPC hiccup can never turn a good commit red, and
with no key anywhere near them.

| Step | Command or page | What it proves |
| --- | --- | --- |
| 1 | `python3 scripts/verify-claims.py` | Every checkable claim below, asserted against Atlantic fresh: paused, epoch, caps, rules, vault at 20 gwei with 0 locked, runtime 8,688 bytes and its code hash, deployment and configuration receipts |
| 2 | `python3 scripts/preview-live.py` | The deployed bytecode judging 26 asserted boundary checks in labelled `eth_call` simulation: 300,000 against 300,001 gas, the exact remaining budget against one wei more, spoof, mismatch, 1 wei of value, foreign selector, count limit, epoch reset |
| 3 | `node scripts/verify-evidence.mjs --manifest evidence/cases.json --out /tmp/quotaguard-receipts.json` | The ChallengeSponsor receipts with fee attribution, written to a temp file so your clone stays clean: type, sender, target, payer, QuotaReserved present or absent, sender balance delta, who bore each fee |
| 4 | `bash scripts/local-verify.sh` | A bare clone bootstrapping itself, then 28 Foundry tests, the opcode determinism proof, guard, monitor, evidence paths. CI runs this exact command from a clone with no submodules |
| 5 | `live-evidence/README.md` | The twelve-step own-sponsor run that executes the moment the organizer lock lands, dry by default, every receipt checked before the next step |

The honest limit, before any of that: **the policy is paused, its
locked balance is 0, and no sponsored transaction has run through this
policy yet.** The receipts in `evidence/` belong to the organizer's
ChallengeSponsor and are labelled that way. Everything on our side of
the lock is deployed, configured, scripted, and dry-run against the
live chain.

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
| Practical usefulness | Per-sender budgets and counts, multiple targets each with a selector list, owner epochs with lazy reset, pause, two-step ownership, and the full SponsorRegistry lock and exit cycle in `src/QuotaPolicy.sol`. A read-only preflight guard and monitor in `guard/` that ask the contract itself instead of reimplementing its rules, a static app in `app/`, an operator runbook with exact costs in `live-evidence/`, and rule-by-rule tuning guidance in `docs/QUOTA_RULES.md` |
| Boundary verification | Inclusive boundaries pinned three ways: 28 Foundry tests including a 256-run fuzz test, 26 asserted checks in labelled simulation against the deployed bytecode (`scripts/preview-live.py`), and included on-chain receipts for the spoof, the 1 wei tamper, the clean B control, and the revert that keeps its reservation, each with fee attribution (`evidence/`, mapping box below). The own-sponsor boundary run is scripted step by step and dry-run clean; its receipts wait on the organizer lock |
| Independent reproducibility | One command from a bare clone, bootstrapping its own submodule and packages, proven by CI on every push (`.github/workflows/ci.yml`). Standard-library Python scripts assert the live state and boundaries with no key and nothing installed. Deployment record with every hash, constructor parameters in `script/Deploy.s.sol` and a copyable `cast` path below |

## What this is, against the starter template

The kit template is also called QuotaGuard, so the difference belongs
up front rather than in a footnote.

| Dimension | Starter template starting point | This contract |
| --- | --- | --- |
| Quota shape | One grant to build from | A separate worst-case budget and transaction count for every sender, reserved in the sender's own slots so different senders stay parallel |
| Call surface | One target, one selector | Multiple targets, each with its own selector list, single-call and zero-value enforced |
| Per-transaction limits | Left to the builder | Gas cap and worst-case fee cap, overflow-safe, inclusive at equality |
| Time | Left to the builder | No clock anywhere in the decision. Owner-advanced epochs with lazy per-sender reset, proven at opcode level by `scripts/check-determinism.py` |
| Declines | A refusal | `false` with one of 16 reason codes through `preview()`, sharing a single decision function with `willPay`, so the dry answer and the live answer cannot drift |
| Funds | Registry wiring to complete | The whole lifecycle in the contract: cap, `fundAndLock`, status, exact full exit, delayed claim, sweep, payable receive. Nothing can be trapped |
| Operations | Contract only | Guard, monitor, app, scripted live evidence with per-receipt verification, claim and boundary scripts, CI from a bare clone |
| Identity | The signed context | Sender taken from `msg.sender` and checked against the context; `payerData` is never trusted, so encoding somebody else's address buys nothing |

## Status, exactly as it stands

**Deployed and configured on Atlantic on 11 Dec 2026, paused on purpose.**
The policy is wired to SponsorRegistry with its 20 gwei cap already set,
its rules are in place, and it stays paused with a locked balance of 0
until the organizer locks the Track 1 funds (about 410 PROS requested,
covering the 20 gwei water level with a small buffer). **No sponsored
transaction has run through this policy yet.** The receipts in
`evidence/` are the earlier kata run through the organizer's
ChallengeSponsor, labelled that way below, and they are not claimed as
this contract's output. The moment the lock lands, the plan is one
`setPaused(false)` and the same success, decline, and revert cases
through our own sponsor, hashes published here.

| Contract | Address |
| --- | --- |
| QuotaPolicy | [`0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05`](https://atlantic.pharosscan.xyz/address/0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05) |
| Counter (target) | [`0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d`](https://atlantic.pharosscan.xyz/address/0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d) |
| SponsorRegistry | [`0x6971878d08a820dcd2ac83a879752788ade4f6c5`](https://atlantic.pharosscan.xyz/address/0x6971878d08a820dcd2ac83a879752788ade4f6c5) |

Full record with every configuration hash, block, and read-back:
`deployments/atlantic-2026-12-11.json`. Deploy transaction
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
with the source, ABI, and compiler settings published. State read
back from the chain: paused, epoch 1, gas cap 300,000,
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

Live `preview()` for B and for C both answer `PAUSED`, because the
policy is in fact paused. The rules behind the pause are checkable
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

### Why there are two deployments

The first policy (`deployments/atlantic-2026-12-09.json`, kept as a
factual record) was reviewed by the organizer and could not be funded,
for two reasons that were both correct: it was not wired to
SponsorRegistry, so PROS locked for it could have been trapped, and its
decision read the clock and a pool balance, so validation and execution
could disagree. This design answers both points directly instead of
patching around them: the registry is the pot, the full lock and exit
cycle is in the contract, and the decision reads nothing but the signed
context and the contract's own storage. Nothing in the current source,
guard, or app points at the retired addresses.

## The design in short

- **Deterministic.** No clock, no block number or hash, no balance, no
  external call in the decision path. Proven at opcode level by
  `scripts/check-determinism.py`: no clock or block opcode exists
  anywhere in the compiled runtime, and no balance or external-call
  opcode sits in the decision functions. Also pinned by a test that
  warps 365 days, rolls a million blocks, changes balances, and gets
  the same answer.
- **Stateful reservation.** An approval writes the whole worst case,
  `gasLimit * maxFeePerGas`, into the sender's own slots inside
  `willPay`. Two approvals can never collectively pass a budget, a
  reverting target still consumes quota because Pharos keeps the
  approved write, and different senders stay parallel because there is
  no global counter.
- **Richer than the starter template.** Per-sender budgets and
  transaction limits instead of one grant, multiple targets each with
  their own selector list instead of one target and one selector, a
  per-transaction gas cap and worst-case fee cap, owner-advanced epochs
  with lazy reset, a pause switch, two-step ownership, and a
  reason-coded `preview()` that shares one decision function with
  `willPay`.
- **Funds cannot be trapped.** `setVaultMaxGasPrice`, `fundAndLock`
  (an organizer can also `lockFor` the policy directly),
  `lockedBalance`, `vaultStatus`, a `requestVaultExit` that always
  takes the exact locked amount, `claimVaultExit` after the 256 block
  delay forwarding everything to the owner, `sweep`, and a payable
  `receive()`.
- **Declines are answers, not reverts.** Every policy decline returns
  `false` with a reason code available through `preview`, including the
  cost-overflow case. Boundaries are inclusive: equality passes, one
  unit more fails.

Honest trade-offs: quotas no longer refill by themselves (the owner
advances an epoch, one cheap call, easy to schedule off-chain), bursts
are bounded by a count rather than time spacing, solvency is
SponsorRegistry's job before inclusion rather than a balance read
inside a deterministic decision, and there is no aggregate budget, so
the owner sizes sender budgets against the lock. One configuration
note in the same spirit: at the live budgets the money binds before the
count does. B's 0.01 holds about five realistic 0.002 reservations, so
25 transactions per epoch is a burst ceiling for cheaper calls and
larger budgets, not the limit this deployment will hit first. The count
boundary itself is still proven, in the test suite and in
`scripts/preview-live.py` at 24 against 25 used. `docs/QUOTA_RULES.md` goes rule by
rule, including what breaks if each one is removed.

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
| `src/QuotaPolicy.sol` | The graded core: deterministic `willPay` (selector `0x1e0cf379`), reason-coded `preview`, per-sender rules, epochs, and the full SponsorRegistry lifecycle. |
| `src/ISponsor.sol` | The native 8-field `PaymentContext` interface plus the SponsorRegistry interface. |
| `src/Counter.sol` | Minimal target: `ping()` and `pingOrRevert(bool)` for the fee-rule case. Source exact match on Sourcify and verified on the Atlantic explorer. |
| `test/` | Foundry suite, 28 tests: `QuotaPolicy.t.sol` (22, including a 256-run fuzz test and the complete registry cycle against a mock), `FeeRules.t.sol` (3), `Counter.t.sol` (3). |
| `script/Deploy.s.sol` | Deploy and configure. Every parameter comes from the environment. Leaves the policy paused unless `UNPAUSE=true` is explicit, and never locks funds. |
| `guard/` | Preflight Guard and monitor CLI (Node, `ethers`). Read-only, no key. |
| `app/` | Minimal gasless app: live policy state, your quota, the contract's own preview. |
| `scripts/check-determinism.py` | Opcode and source-map proof that the decision path has no environment inputs. |
| `scripts/local-verify.sh` | One-command reproduction on Anvil, bootstrapping a bare clone first. |
| `scripts/preview-live.py` | 26 asserted boundary checks against the deployed bytecode, labelled `eth_call` simulation, read-only. |
| `scripts/verify-claims.py` | Asserts every checkable README claim against Atlantic, code hash included. |
| `live-evidence/` | The own-sponsor evidence runner and runbook. Dry by default, read-only whitelist, broadcast gated on the lock, a signer adapter, and a typed confirmation. |
| `.github/workflows/ci.yml` | Offline CI on every push: the one command from a clone with no submodules, then the suite and determinism proof again on their own, on the pinned Foundry release. |
| `.github/workflows/live-checks.yml` | The three read-only Atlantic scripts from the top of this README, once a day and on demand, spaced for the rate limited public RPC, no key, nothing broadcast. |
| `scripts/verify-evidence.mjs` | Refetches receipts and asserts type, sender, target, payer, QuotaReserved, sender balance delta, and fee bearer. |
| `docs/QUOTA_RULES.md` | Every rule, its boundary, its test, and what breaks without it. |
| `deployments/` | Dated deployment records, current and retired, with hashes. |
| `evidence/` | The ChallengeSponsor kata manifest and fetched receipts. |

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
guard's packages are missing, and Foundry fetches the pinned compiler
if the machine has never seen it. Every run after that is offline.
Expect a few minutes the first time, mostly downloads, and about a
minute after. If port 8545 is taken, `ANVIL_PORT=18545 bash
scripts/local-verify.sh` moves Anvil.

What it does: builds, runs the 28 Foundry tests, runs the determinism
check on the compiled runtime, syntax-checks every JS file, starts
Anvil with chain ID 688689, deploys a mock registry plus the policy and
Counter through the real deploy script, and then checks the guard five
ways (ALLOW with the exact worst-case reservation, unlisted sender, gas
cap, unlisted selector, gas estimation), the monitor snapshot, and the
evidence script's rejection and template paths. The last line is
exactly:

```text
LOCAL VERIFY PASSED
```

It uses only Anvil's well-known local test key. What it cannot cover,
stated plainly: a native type `0x53` send. Anvil cannot produce one,
and the live policy is paused with 0 locked until the organizer funds
it, so sponsored receipts through this policy do not exist yet. The
live checks that do exist today are read-only and keyless:

```sh
python3 scripts/verify-claims.py    # state, code hash, receipts, test count
python3 scripts/preview-live.py     # 26 boundary checks, simulation, labelled
python3 live-evidence/quotaguard_live_evidence.py   # dry run of the live plan
```

## Read the live deployment (read-only, no key)

```sh
npm ci --prefix guard   # only if the local verify has not done it already

# The contract judging a real context. Today this answers PAUSED:
node guard/src/preflight.mjs check \
  --from 0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa \
  --to 0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d \
  --data 0x5c36b186 --gas-limit 200000 --max-fee-gwei 10

# Pause flag, epoch, vault, and per-sender usage in one snapshot:
node guard/src/monitor.mjs --once --senders \
  0xeC7C73F62887D5945E03Aa657f379897a43C22e7,0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa,0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d
```

## Deploy your own

Prerequisites: Foundry, Node, Python 3, and testnet wallets. The
deployer key is testnet-only.

```sh
bash scripts/local-verify.sh   # bootstraps the pinned submodule; never reinstall it loose
cp .env.example .env           # fill in DEPLOYER_PRIVATE_KEY, ACCOUNT_A/B_ADDRESS
set -a; source .env; set +a    # export, or forge never sees the values
forge test                     # expect: 28 passed, 0 failed
forge script script/Deploy.s.sol --rpc-url $PHAROS_RPC_URL --broadcast --start-fresh
```

The script deploys paused, sets both sender rules, the target, both
selectors, and the registry cap, and stops there. Funding is a separate,
explicit step: `fundAndLock()` by the owner, or
`SponsorRegistry.lockFor(policy)` by whoever sponsors you. Read
`vaultStatus()`, confirm the lock, and only then `setPaused(false)`.
One practical note from the live run: `forge script` can fail against
the public Atlantic RPC on a block query (`PARAM_VERIFY_ERROR`), and
that RPC is rate limited, so keep calls spaced. The live deployment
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
this policy existed. They prove the protocol behaviour this design is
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
| QuotaGuard's own boundaries | Gas cap, exact budget and one wei more, count, epoch, spoof, selector | `scripts/preview-live.py` today in labelled simulation, `live-evidence/` on-chain the moment the lock lands |

| Case | What it proves | Receipt |
| --- | --- | --- |
| E1 | Zero-quota sender (C spoof) is denied | [`0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9`](https://atlantic.pharosscan.xyz/tx/0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9): type `0x53`, status `0x0`, gas 29,120, C paid, A budget intact |
| E2 | Tampered call (value = 1 wei) is denied | [`0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d`](https://atlantic.pharosscan.xyz/tx/0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d): type `0x53`, status `0x0`, gas 27,399, A paid, A budget intact |
| E3 | Target control: B pays its own gas to our Counter, no sponsor | [`0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59`](https://atlantic.pharosscan.xyz/tx/0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59): type `0x2`, status `0x1`, gas 45,059, count became 1 |
| E4 | Clean B control: sponsored transaction succeeds, sponsor pays | [`0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b`](https://atlantic.pharosscan.xyz/tx/0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b): status `0x1`, gas 34,266, sender delta 0, sponsor paid |
| E5 | Every claim has a receipt | The output file `evidence/receipts.json` itself |
| E6 | A revert still consumes quota | [`0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf`](https://atlantic.pharosscan.xyz/tx/0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf): status `0x0`, gas 34,233, sender delta 0, reservation kept |
| E7 | An included rejection still charges gas | Same receipt as E1, explicit reuse: E1 proves the denial, E7 proves the sender-pays rule on it |

The matching rules in this contract are pinned by tests rather than
asserted: spoofing and `payerData` tricks, nonzero value, revert keeps
the reservation, decline writes nothing. When the registry lock lands,
the same cases run through QuotaGuard itself and their hashes replace
this paragraph.

## The app

`app/` is one static page, no build step. Serve it rather than opening
the file directly, since browser wallets often refuse file origins:
`python3 -m http.server -d app 8000`, then open `http://127.0.0.1:8000`.
Connect a wallet on Atlantic
and it reads the live pause flag, epoch, registry vault, your rule and
usage, then asks the contract's `preview()` about a sponsored ping.
Only an `ALLOW` unlocks the exact 0x53 fields and sender digest. Today
the honest answer is `PAUSED`, and the page says so. A browser wallet
cannot sign a raw 0x53 digest through the standard provider API, so the
signed send belongs to the lab CLI; the page never asks for a key.

## What is still open

1. **The registry lock.** About 410 PROS through `lockFor` from the
   organizer. Everything on our side is ready: cap set, rules set,
   guard and monitor reading the live contract, and the cases scripted
   in `live-evidence/quotaguard_live_evidence.py`, dry by default and
   dry-run clean against the live chain, with the signer adapter
   contract written down in `live-evidence/README.md`.
2. **Live sponsored evidence through this policy**, immediately after
   the lock: twelve steps from unpause to the fresh epoch, including
   the exact gas cap, one gas above it, the exact remaining budget, and
   the exhausted decline, each receipt verified before the next step
   and the hashes published here. Until then no own-sponsor receipt is
   claimed anywhere in this repository.
3. **TargetedSponsor allowlisting for the Counter.** Its source is an
   exact match on Sourcify and verified on the Atlantic explorer at
   https://atlantic.pharosscan.xyz/address/0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d
   (the explorer profile reads `is_verified: true`, with the Counter
   source, ABI, and compiler settings published). Batch inclusion is
   the organizer's call.

## Security notes

- Testnet only. Never put a mainnet key in `.env`, and never commit
  `.env`. No private key is stored anywhere in this repository; the
  only key in the tree is Anvil's well-known local test key in
  `scripts/local-verify.sh`, labelled as such.
- The owner can change rules and limits, all as on-chain events, but
  cannot approve a single transaction that breaks the rules. There is
  no override path.
- Spend is written only by an approval, only into the sender's own
  slots, and only ever adds. Configuration calls cannot restore used
  quota.
- Funds locked in SponsorRegistry, sent directly to the policy, or paid
  out by a claim all have an owner path back out. Nothing is trapped by
  design, and the registry cycle is tested end to end against a mock
  that enforces the full-exit and delay rules.
