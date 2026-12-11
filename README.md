# QuotaGuard: a deterministic, registry-wired sponsorship policy for Pharos

A custom `willPay` policy contract, a preflight guard, a monitor, and a
minimal gasless app. Built for the Build Gasless on Pharos Developer
Challenge, custom `willPay` policy track, on Atlantic Testnet (chain ID
688689).

**One sentence:** QuotaGuard lets a sponsor pay gas for its users'
transactions while guaranteeing, deterministically and on-chain, that
no sender, no target, no selector, and no single transaction can spend
more than the sponsor allowed, and that every wei locked for the sponsor
always has a way back out.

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
| QuotaPolicy | `0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05` |
| Counter (target) | `0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d` |
| SponsorRegistry | `0x6971878d08a820dcd2ac83a879752788ade4f6c5` |

Full record with every configuration hash, block, and read-back:
`deployments/atlantic-2026-12-11.json`. Deploy transaction
`0x1a8c041e059fb6de3e9a74c039132acce8c7027ad93b5b8f3312dbd25a3ff689`
(block 34392214, 2,045,050 gas, runtime 8,688 bytes, code hash
`0xfcd15142cec5271064a20c8eafd30fc1904eeef2bba1b9c290f86034be1117ad`).
State read back from the chain: paused, epoch 1, gas cap 300,000,
worst-case fee cap 0.006 per transaction, registry cap 20 gwei, locked
0, no pending exit, withdraw delay 256 blocks. Sender A
(`0xeC7C73F62887D5945E03Aa657f379897a43C22e7`) has a 0.02 budget and B
(`0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa`) a 0.01 budget, 25
transactions per epoch each, both with 0 spent. C
(`0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d`) is deliberately unlisted
so the decline case stays provable. The Counter is the only target, with
`ping()` (`0x5c36b186`) and `pingOrRevert(bool)` (`0x3f8977bf`) as its
only selectors. The Counter source is an exact match on Sourcify.

Live `preview()` for B and for C both answer `PAUSED`, because the
policy is in fact paused. To check the rules behind the pause without
touching state, the same calls were run as `eth_call` with a state
override that zeroes the paused slot inside the simulation only: B
`ping()` at 200,000 gas and 10 gwei answers `ALLOW` with a 0.002
worst-case reservation, C answers `SENDER_NOT_ALLOWED`, 300,001 gas
answers `GAS_CAP_EXCEEDED`, and selector `0xdeadbeef` answers
`SELECTOR_NOT_ALLOWED`. No transaction was sent for those checks.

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
are bounded by a count rather than time spacing, and solvency is
SponsorRegistry's job before inclusion rather than a balance read
inside a deterministic decision. `docs/QUOTA_RULES.md` goes rule by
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
| `src/Counter.sol` | Minimal target: `ping()` and `pingOrRevert(bool)` for the fee-rule case. Source exact match on Sourcify. |
| `test/` | Foundry suite, 28 tests: `QuotaPolicy.t.sol` (22, including a 256-run fuzz test and the complete registry cycle against a mock), `FeeRules.t.sol` (3), `Counter.t.sol` (3). |
| `script/Deploy.s.sol` | Deploy and configure. Every parameter comes from the environment. Leaves the policy paused unless `UNPAUSE=true` is explicit, and never locks funds. |
| `guard/` | Preflight Guard and monitor CLI (Node, `ethers`). Read-only, no key. |
| `app/` | Minimal gasless app: live policy state, your quota, the contract's own preview. |
| `scripts/check-determinism.py` | Opcode and source-map proof that the decision path has no environment inputs. |
| `scripts/local-verify.sh` | One-command offline reproduction on Anvil. |
| `scripts/verify-evidence.mjs` | Fetches receipts by hash and checks status, gas, and quota movement. |
| `docs/QUOTA_RULES.md` | Every rule, its boundary, its test, and what breaks without it. |
| `deployments/` | Dated deployment records, current and retired, with hashes. |
| `evidence/` | The ChallengeSponsor kata manifest and fetched receipts. |

## Reproduce everything offline (no account needed)

```sh
bash scripts/local-verify.sh
```

This builds, runs the 28 Foundry tests, runs the determinism check on
the compiled runtime, syntax-checks every JS file, starts Anvil with
chain ID 688689, deploys a mock registry plus the policy and Counter
through the real deploy script, and then checks the guard five ways
(ALLOW with the exact worst-case reservation, unlisted sender, gas cap,
unlisted selector, gas estimation), the monitor snapshot, and the
evidence script's rejection and template paths. Expected last line:
`LOCAL VERIFY PASSED`. It uses only Anvil's well-known local test key.

What it cannot cover, stated plainly: a native type `0x53` send. Anvil
cannot produce one, and the live policy is paused with 0 locked until
the organizer funds it, so sponsored receipts through this policy do
not exist yet.

## Read the live deployment (read-only, no key)

```sh
cd guard && npm install && cd ..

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
forge install foundry-rs/forge-std
cp .env.example .env   # fill in DEPLOYER_PRIVATE_KEY, ACCOUNT_A/B_ADDRESS
source .env
forge test             # expect: 28 passed, 0 failed
forge script script/Deploy.s.sol --rpc-url $PHAROS_RPC_URL --broadcast --start-fresh
```

The script deploys paused, sets both sender rules, the target, both
selectors, and the registry cap, and stops there. Funding is a separate,
explicit step: `fundAndLock()` by the owner, or
`SponsorRegistry.lockFor(policy)` by whoever sponsors you. Read
`vaultStatus()`, confirm the lock, and only then `setPaused(false)`.
One practical note from the live run: `forge script` can fail against
the public Atlantic RPC on a block query (`PARAM_VERIFY_ERROR`); the
live deployment used `cast send` with the same constructor arguments
and the same configuration calls, each hash recorded in
`deployments/atlantic-2026-12-11.json`. The script runs clean on Anvil,
which is what `local-verify.sh` proves every time.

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

Why 300,000 gas: the `willPay` frame measured up to roughly 118k gas in
the suite (three cold usage slots on a sender's first approval in an
epoch), on top of intrinsic cost and the target call. A 200,000 cap
would be uncomfortably tight for honest transactions. Why a 20 gwei
registry cap when the live price is 10: a cap with no headroom starts
rejecting honest transactions the moment the price moves.

## Evidence that exists today, and whose it is

Challenge 01 (identity and call isolation) and Challenge 02 (revert and
ledger forensics) ran on Atlantic against the organizer's
ChallengeSponsor (`0xfa219F1493D5ee63cEbC266327E40F0A299D431B`), before
this policy existed. They prove the protocol behaviour this design is
built on: spoofing fails, a tampered value fails, an approved revert
keeps its reservation, and an included rejection still charges the
sender. Verify all of them with one command:

```sh
node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json
# "Summary: 6 passed, 0 failed, 0 TODO (no hash yet)"
```

| Case | What it proves | Receipt |
| --- | --- | --- |
| E1 | Zero-quota sender (C spoof) is denied | `0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9`: type `0x53`, status `0x0`, gas 29,120, C paid, A budget intact |
| E2 | Tampered call (value = 1 wei) is denied | `0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d`: type `0x53`, status `0x0`, gas 27,399, A paid, A budget intact |
| E3 | Control: B pays its own gas to our Counter | `0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59`: type `0x2`, status `0x1`, gas 45,059, count became 1 |
| E4 | Sponsored transaction succeeds | `0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b`: status `0x1`, gas 34,266, sender delta 0, sponsor paid |
| E5 | Every claim has a receipt | The output file `evidence/receipts.json` itself |
| E6 | A revert still consumes quota | `0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf`: status `0x0`, gas 34,233, sender delta 0, reservation kept |
| E7 | An included rejection still charges gas | Same receipt as E1, explicit reuse: E1 proves the denial, E7 proves the sender-pays rule on it |

The matching rules in this contract are pinned by tests rather than
asserted: spoofing and `payerData` tricks, nonzero value, revert keeps
the reservation, decline writes nothing. When the registry lock lands,
the same cases run through QuotaGuard itself and their hashes replace
this paragraph.

## The app

`app/` is one static page, no build step. Connect a wallet on Atlantic
and it reads the live pause flag, epoch, registry vault, your rule and
usage, then asks the contract's `preview()` about a sponsored ping.
Only an `ALLOW` unlocks the exact 0x53 fields and sender digest. Today
the honest answer is `PAUSED`, and the page says so. A browser wallet
cannot sign a raw 0x53 digest through the standard provider API, so the
signed send belongs to the lab CLI; the page never asks for a key.

## What is still open

1. **The registry lock.** About 410 PROS through `lockFor` from the
   organizer. Everything on our side is ready: cap set, rules set,
   guard and monitor reading the live contract, cases scripted.
2. **Live sponsored evidence through this policy**, immediately after
   the lock: B succeeds, C is declined, a reverting call keeps its
   reservation, and the epoch boundary, with hashes published here.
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
