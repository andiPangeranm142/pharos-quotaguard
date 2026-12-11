# Preflight Guard / Monitor CLI

Read-only quota checks against the on-chain `QuotaPolicy`, plus a policy
monitor. No private key is needed or used by either command.

## Install

```sh
npm install
```

## Check (before any sponsored transaction is built)

```sh
node src/preflight.mjs check --from <addr> --to <addr> --data 0x5c36b186 --gas-limit 200000
node src/preflight.mjs check --from <addr> --to <addr> --data <calldata>
# Without --gas-limit, the target call is estimated with eth_estimateGas
# and a 150000 gas willPay allowance is added; both parts are reported.
# Optional: --max-fee-gwei <n> (default the live gas price),
#           --value <wei> (default 0; nonzero value is declined).
```

The guard builds the same 8-field `PaymentContext` the node builds from
a signed 0x53 transaction and calls the contract's `preview()` with
`msg.sender` set to the real sender. `preview` and `willPay` share one
decision function, so the guard re-implements no rule and cannot drift
from the contract.

Prints JSON with `verdict` (`ALLOW` or `DENY`), the contract's `reason`
(`ALLOW`, `PAUSED`, `SENDER_NOT_ALLOWED`, `TARGET_NOT_ALLOWED`,
`SELECTOR_NOT_ALLOWED`, `GAS_CAP_EXCEEDED`, `TX_COST_CAP_EXCEEDED`,
`TX_COUNT_EXCEEDED`, `QUOTA_EXCEEDED`, and the structural codes listed
in `docs/QUOTA_RULES.md`), the gas limit and whether it was estimated,
the worst-case reservation, and the sender's spend, remaining budget,
and transaction count this epoch. Exit code 0 on ALLOW, 1 on DENY.

Current live answer, stated plainly: the Atlantic policy is paused with
a registry locked balance of 0 until the organizer locks the Track 1
funds, so a live check today returns `DENY` with reason `PAUSED`. That
is the contract telling the truth. `scripts/local-verify.sh` shows the
ALLOW and decline paths end to end on a local chain.

## Monitor

```sh
node src/monitor.mjs --once --senders <addrA>,<addrB>
# One snapshot, then exit 0: pause flag, epoch, caps, registry vault
# (locked, gas-price cap, pending exit), and per-sender rule plus usage.

node src/monitor.mjs --watch --senders <addrA>,<addrB> --interval 30
# Endless watch (Ctrl-C to stop).
```

Both modes append one JSON line per sender per observation to
`quota-log.jsonl`. An unlisted sender is reported as unlisted, a paused
policy as paused, and a zero lock as zero; the monitor never dresses
the state up.

## Configuration

Defaults in `src/pharos-config.mjs` point at the live Atlantic
deployment in `deployments/atlantic-2026-12-11.json`. Override any of
them from the environment:

```sh
export PHAROS_RPC_URL=https://atlantic.dplabs-internal.com
export QUOTA_POLICY_ADDRESS=0x...
export COUNTER_ADDRESS=0x...
export SPONSOR_REGISTRY_ADDRESS=0x...
```

Both commands need only the policy address; the vault figures come from
the policy's own `vaultStatus()`, so there is no second source to keep
in sync.
