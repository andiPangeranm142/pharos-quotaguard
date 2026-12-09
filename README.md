# QuotaGuard — Reusable Sponsorship Toolkit for Pharos Atlantic Testnet

A sponsorship policy, a sponsor pool, a preflight guard, and a minimal
gasless app. Built for the Build Gasless on Pharos Developer Challenge
(7–17 Dec 2026, Atlantic Testnet, chain ID 688689).

**One sentence:** QuotaGuard lets a sponsor pay gas for its users' transactions
while guaranteeing, on-chain and off-chain, that no sender, no target, and
no single transaction can spend more than the sponsor allowed.

## Status

**Step 2 complete on Atlantic Testnet (9 Dec 2026).** QuotaGuard is
deployed, the adapter is aligned with the verified 8-field
`PaymentContext` layout (`willPay` selector `0x1e0cf379`), and both
challenge katas passed with on-chain evidence.

Deployed on Atlantic (chain ID 688689), see
`deployments/atlantic-2026-12-09.json`:

| Contract | Address | Deployer |
| --- | --- | --- |
| QuotaPolicy | `0x6a68c7d7441560a8873216a9ed8054ce73cdfa7c` | A |
| SponsorPool | `0x4b3e4f39a2b24a7564e2fbede07ebcc99eeefbd8` | C (funded 0.005 PHRS) |
| Counter | `0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d` | C |

Deploy params: `maxGasPerTx` 200,000, `quotaPerSender` 0.002 PHRS,
`windowSeconds` 86,400, `cooldownSeconds` 0. The quota is sized so one
max-gas call at 10 gwei exactly fills it, which makes the quota
boundary checkable on-chain with a single call. Deployers are split
(A = policy, C = pool + counter) because each pack wallet holds
~0.02 PHRS and the full deploy costs ~0.0245 PHRS at 10 gwei.

What is proven:

- `forge test`: **55 tests, 0 failed** — every rule, every reason code,
  exact boundaries (inclusive), cooldown, window roll, access control,
  both fee rules, and the native `willPay(PaymentContext)` entry point
  (selector, sender-mismatch, wrong chain, multi-call, non-zero value,
  gas cap, quota boundary, agreement with `checkWillPay`).
  See `docs/QUOTA_RULES.md`.
- `bash scripts/local-verify.sh`: full offline reproduction on Anvil
  (chain ID 688689). One command, no account, no key. It passes.
- Challenge 01 (identity & call isolation) and Challenge 02 (revert &
  ledger forensics) both passed on Atlantic against the organizer's
  ChallengeSponsor (`0xfa219F1493D5ee63cEbC266327E40F0A299D431B`).
  Evidence: `evidence/cases.json` (6/6 verified) and the starter kit's
  `SUBMISSION_PROOF.md` (5 confirmed transactions).
- The deployed policy's own boundaries were checked on-chain via
  `eth_call` at block 34262062: gas cap equal ALLOW / +1 DENY,
  quota equal ALLOW / +1 wei DENY, sender/target allowlist DENY,
  pool-insufficient DENY, native `willPay` valid ALLOW / tampered
  value DENY / sender-mismatch DENY.

## Network

| Item | Value |
| --- | --- |
| Network | Pharos Atlantic Testnet |
| Chain ID | **688689** (`0xa8231`) |
| RPC | https://atlantic.dplabs-internal.com |
| WebSocket | wss://atlantic.dplabs-internal.com |
| Explorer | https://atlantic.pharosscan.xyz |
| Testnet gas token | PHRS |
| Technical baseline | v18.0 |
| RPC limits | 500 requests / 5 min; max 64 pending txs per address |

Verify the network before anything else (read-only):

```sh
curl -s -X POST https://atlantic.dplabs-internal.com \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}'
# Expected result: "0xa8231" (= 688689)
```

## Layout

| Path | What it is |
| --- | --- |
| `src/QuotaPolicy.sol` | Custom willPay policy contract (the graded core). Decides, never spends. Implements the native `willPay(PaymentContext)` (selector `0x1e0cf379`) on top of the same `_decide` as `checkWillPay`. |
| `src/ISponsor.sol` | Verified 8-field `PaymentContext` interface (selector `0x1e0cf379`). |
| `src/SponsorPool.sol` | Sponsor accounting: holds test PHRS, tracks spent quota, exposes `remainingQuota` / `windowInfo` for the monitor. |
| `src/Counter.sol` | Minimal target contract for the gasless app (one action: `ping`). Includes `pingOrRevert` for the fee-rule evidence. |
| `src/PharosSponsoredAdapter.sol` | Adapter boundary for native type `0x53` + `PaymentContext`. Aligned 2026-12-09 to ChallengeSponsor `0xfa219F1493D5ee63cEbC266327E40F0A299D431B`. |
| `test/` | Foundry tests: `QuotaPolicy.t.sol` (25), `SponsorPool.t.sol` (12), `Counter.t.sol` (3), `FeeRules.t.sol` (3), `NativeWillPay.t.sol` (12). |
| `script/Deploy.s.sol` | Deploy script. All quota parameters come from the environment (see below). Does NOT fund the pool. |
| `guard/` | Preflight Guard / Monitor CLI (Node, `ethers`). No private key needed. |
| `app/` | Minimal Gasless App (static page, one sponsored action). |
| `scripts/verify-evidence.mjs` | Fetches tx receipts by hash and checks status, gas used and payer. Manifest mode for E1–E7. |
| `scripts/local-verify.sh` | One-command offline reproduction (Anvil). |
| `docs/QUOTA_RULES.md` | Every quota rule, its boundary, its test, and what breaks if it is removed. |
| `evidence/cases.TEMPLATE.json` | The E1–E7 evidence manifest. Copy to `evidence/cases.json` and fill in hashes. |

## Reproduce everything offline (no account needed)

```sh
bash scripts/local-verify.sh
```

This runs `forge build`, `forge test` (55 tests), `node --check`,
starts Anvil on `127.0.0.1:8545` with chain ID 688689, deploys all three
contracts, funds the pool with 1 test ETH, and checks:

- Guard `ALLOW` for an allowlisted sender, `DENY` for an unknown sender
  (`SENDER_NOT_ALLOWED`) and for a gas-cap breach (`GAS_CAP_EXCEEDED`),
  plus the gas-estimation path (no `--gas-limit` given).
- Monitor `--once` snapshot with PHRS amounts.
- Evidence script rejects an unknown hash and reports the case manifest
  as 6 TODO / 0 failed (no hashes yet — that is expected).

Expected last line: `LOCAL VERIFY PASSED`. It uses only Anvil's
well-known local test key; no real key, no funds, no Atlantic transaction.
Anvil cannot produce a native type `0x53` sponsored transaction, so the
sponsored-send step stays TODO until the Quickstart arrives — that is a
limitation of the local run, stated here, not hidden.

## Reproduce on Atlantic with a fresh account (reviewer path)

Prerequisites: Foundry, Node 18+, and the A/B/C accounts from the
challenge address pack (Account A = sponsored sender, B = control,
C = second boundary case). The deployer key is a **testnet-only** key.

```sh
# 1. Install dependencies
forge install foundry-rs/forge-std
cd guard && npm install && cd ..

# 2. Configure (testnet values only; never commit .env)
cp .env.example .env   # fill in DEPLOYER_PRIVATE_KEY, ACCOUNT_A/B/C_ADDRESS
source .env

# 3. Check the policy offline first
forge build
forge test             # expect: 55 passed, 0 failed

# 4. Deploy. NOTE: `forge script` fails against the public Atlantic RPC
#    (PARAM_VERIFY_ERROR on a block query), so the live deploy used
#    `cast send --create` with the same constructor args; the deployed
#    addresses above are the result. The script still works on Anvil
#    (see local-verify.sh) and on RPCs that accept forge's block queries.
forge script script/Deploy.s.sol --rpc-url $PHAROS_RPC_URL --broadcast --start-fresh
#   QuotaPolicy:  0x...   <- replace the placeholders below
#   SponsorPool:  0x...
#   Counter:      0x...

# 5. Fund the pool (separate, explicit step — the deploy script never funds)
cast send <SPONSOR_POOL_ADDRESS> --value 1ether \
  --private-key $DEPLOYER_PRIVATE_KEY --rpc-url $PHAROS_RPC_URL

# 6. Point the guard at the deployment (env vars, no file editing needed)
export QUOTA_POLICY_ADDRESS=<QuotaPolicy address>
export SPONSOR_POOL_ADDRESS=<SponsorPool address>
export COUNTER_ADDRESS=<Counter address>
export PHAROS_RPC_URL=https://atlantic.dplabs-internal.com

# 7. Run the guard before building any sponsored transaction
node guard/src/preflight.mjs check --from <ACCOUNT_A> --to <COUNTER_ADDRESS> \
  --data 0x --gas-limit 100000
# Expected: {"verdict": "ALLOW", "reason": "ALLOW", ...}, exit code 0

# 8. Watch the pool while testing
node guard/src/monitor.mjs --once --senders <ACCOUNT_A>,<ACCOUNT_B>
```

Placeholder rule: every address in the commands above that looks like
`<...>` or `0x0000...0000` must be replaced with a real deployed address.
If a command refuses with "Not deployed yet", an address is still zero —
that is the guard protecting you, not a bug.

## Evidence run (E1–E7)

All seven cases ran on Atlantic and verified with one command
(`node scripts/verify-evidence.mjs --manifest evidence/cases.json`):
**6 passed, 0 failed, 0 TODO.** The starter kit's katas give the same
results independently (`evidence/challenge-01-isolation.json`,
`evidence/challenge-02-ledger-forensics.json` in the kit, plus
`SUBMISSION_PROOF.md`).

| Case | What it proves | Receipt (verified) |
| --- | --- | --- |
| E1 | Zero-quota sender (C spoof) is denied | `0xf6bab5e2c3bd2f99ed6a612de08b13f07fc5e6baf865b7efbbb9f419ff5919c9` — type `0x53`, status `0x0`, gas 29,120, C paid, A budget intact |
| E2 | Tampered call (value = 1 wei) is denied | `0x0421accf4ae5337f81609914adf157d3fdbb2f11b5001d40ff22362c66b3ba5d` — type `0x53`, status `0x0`, gas 27,399, A paid, A budget intact |
| E3 | Control: Account B pays its own gas | `0xb9e9225484d0d041e479305705902e6f9d8b4e4908e4812a9236ab48309b4b59` — type `0x2`, status `0x1`, gas 45,059, B → Counter `ping()`, count became 1 |
| E4 | Sponsored tx succeeds (type `0x53`) | `0x8b0f7bdcd3fbd20d317c4756650368eff1577d759fe2a8d324acf2191ec65d9b` — status `0x1`, gas 34,266, sender delta 0, sponsor paid, `QuotaReserved` 0.00053477 PROS |
| E5 | Every claim has a receipt | The output file `evidence/receipts.json` itself. |
| E6 | A revert still consumes quota | `0x7ab20ea040eec63d300d33a15fe8304432b96f6679ba5e7ded72d474693848bf` — status `0x0`, gas 34,233, sender delta 0, sponsor paid, `QuotaReserved` 0.0015 PROS kept; A spent 0 → 0.0015 PROS |
| E7 | A rejected tx included on-chain still charges gas | Same receipt as E1 (explicit reuse: E1 proves the denial, E7 proves the sender-pays-gas rule on it) — gas 29,120 > 0, sender delta −0.00002912 PROS |

```sh
# Verify all of them with one command:
node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json
# "Summary: 6 passed, 0 failed, 0 TODO (no hash yet)"
# A case with no hash is reported TODO, not as a failure. Do not invent
# hashes: the script fetches every receipt from the RPC.
```

Ad-hoc check of single hashes also works:

```sh
node scripts/verify-evidence.mjs --hashes <hash1> <hash2> --out evidence/receipts.json
```

QuotaGuard's own policy boundaries were additionally checked on-chain
against the deployed QuotaPolicy via `eth_call` at block 34262062
(recorded in `deployments/atlantic-2026-12-09.json` and in the workspace
`STEP2_EXECUTION.md`): gas cap equal ALLOW / +1 DENY, quota equal ALLOW /
+1 wei DENY, sender/target allowlist DENY, pool-insufficient DENY, native
`willPay` valid ALLOW / tampered value DENY / sender-mismatch DENY.

## Configuration (quota parameters)

All four parameters live in one place — `script/Deploy.s.sol` — and can
be overridden from the environment. Defaults are the challenge defaults.

| Parameter | Env var | Default | Unit |
| --- | --- | --- | --- |
| `maxGasPerTx` | `MAX_GAS_PER_TX` | 200,000 | gas |
| `quotaPerSender` | `QUOTA_PER_SENDER_WEI` | 0.01 ether | wei (PHRS) |
| `windowSeconds` | `WINDOW_SECONDS` | 86,400 | seconds (1 day) |
| `cooldownSeconds` | `COOLDOWN_SECONDS` | 0 | seconds (0 = no cooldown) |

The Atlantic deployment uses `quotaPerSender` 0.002 ether instead of the
0.01 ether default, so one max-gas call at 10 gwei exactly fills the
quota and the boundary is checkable on-chain with a single call.

Funding rule that keeps ALLOW honest: `pool balance >= quota *
number of active senders`. The deploy script prints the exact config it
used, so a reviewer can see the parameters without reading code.

## Guard CLI

```sh
cd guard && npm install

# Check before building any sponsored transaction (read-only, no key):
node src/preflight.mjs check --from <addr> --to <addr> --data <hex> --gas-limit 100000
# Without --gas-limit, gas is estimated from --data instead of guessed.
# Prints JSON: verdict, reason, gas limit, worst-case cost, remaining quota.
# Exit 0 = ALLOW, 1 = DENY.

# Monitor the pool (read-only):
node src/monitor.mjs --once --senders <addrA>,<addrB>   # one snapshot + summary, exit 0
node src/monitor.mjs --watch --senders <addrA>,<addrB> --interval 30   # endless watch, Ctrl-C to stop
# Appends one JSON line per sender per observation to quota-log.jsonl.
```

Configuration lives in `guard/src/pharos-config.mjs` and can be overridden
with `PHAROS_RPC_URL`, `QUOTA_POLICY_ADDRESS`, `SPONSOR_POOL_ADDRESS`,
`COUNTER_ADDRESS`, `SPONSOR_CONTRACT_ADDRESS`. Only the addresses the
command actually needs are required — the sponsor contract address is a
Quickstart TODO and never blocks `check` or `monitor`.

## Minimal Gasless App

`app/` is a single static page (no build step, no framework): connect a
wallet, read the remaining quota from `SponsorPool`, run the guard
decision on-chain, and preview the exact type `0x53` sponsored ping
(fields + sender digest, verified byte-identical to the starter kit's
encoder). The page never signs and never asks for a key.

Honest limit, stated on the page itself: a browser wallet cannot sign a
raw 0x53 digest through the standard provider API, and QuotaPolicy is
not yet a registered sponsor (it needs a locked registry balance of
~200 PROS at a 10 gwei cap — the Track 1 funding request). Until the
policy is registered, the sponsored send runs through the lab CLI
against ChallengeSponsor (see the evidence above); the app proves the
quota + guard half of the loop and shows the exact preview that will be
sent once registration lands.

## What is still open

1. **Track 1 funding / allowlist (decision before Wed 16 Dec 23:59 WIB).**
   QuotaPolicy is deployed but not a registered sponsor: registering it
   needs a locked registry balance of ~200 PROS at a 10 gwei cap, which
   the pack wallets do not have. Funding is requested from the organizer
   by email to `code@pharos.xyz`, and the organizer checks the public
   source repository before funding — so the request also needs a public
   repo, which needs the owner's explicit approval to create. The core
   submission (boundaries + B control against ChallengeSponsor) does NOT
   depend on this. See `../STEP2_EXECUTION.md` §7 for the recommendation
   and the draft email.
2. **Final submission (Sat 19 Dec 23:59 WIB)** through
   https://forms.gle/MZh3wVj4VYKg8qb36 — needs the owner's explicit
   approval; the package in this repo is ready (see below).
3. `forge script` fails against the public Atlantic RPC
   (`PARAM_VERIFY_ERROR` on a block query). The live deploy used
   `cast send --create` with identical args; the script still works on
   Anvil and on RPCs that accept forge's block queries.

## Security notes

- Testnet only. Never put a mainnet key in `.env`, and never commit `.env`.
- No private key is stored anywhere in this repo (only the empty
  `DEPLOYER_PRIVATE_KEY=` placeholder in `.env.example`).
- The policy owner can change limits and allowlists (all on-chain events),
  but cannot approve a single transaction that breaks the quota.
- Spend is booked only after payment, and booking only adds to a sender's
  spent total — it can never grant allowance.
