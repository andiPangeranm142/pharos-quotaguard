# Preflight Guard / Monitor CLI

Read-only quota checks against the on-chain `QuotaPolicy`, plus a
sponsor-pool monitor. No private key is needed or used by either command.

## Install

```sh
npm install
```

## Check (before any sponsored transaction is built)

```sh
node src/preflight.mjs check --from <addr> --to <addr> --data 0x --gas-limit 100000
node src/preflight.mjs check --from <addr> --to <addr> --data <calldata>
# Without --gas-limit, gas is estimated from --data with eth_estimateGas
# instead of silently checking a made-up number.
```

Prints JSON with `verdict` (`ALLOW` or `DENY`), `reason`
(`ALLOW`, `SENDER_NOT_ALLOWED`, `TARGET_NOT_ALLOWED`,
`GAS_CAP_EXCEEDED`, `COOLDOWN_ACTIVE`, `QUOTA_EXCEEDED`,
`POOL_INSUFFICIENT`), the gas limit (and whether it was estimated),
the worst-case cost, and the remaining quota. Exit code 0 on ALLOW, 1 on
DENY. The guard calls the on-chain `checkWillPay` — it does not
re-implement the policy, so the guard and the contract cannot disagree.

## Monitor (sponsor-pool monitoring)

```sh
node src/monitor.mjs --once --senders <addrA,addrB>
# One snapshot, then exit 0: pool balance and per-sender remaining/spent
# in PHRS, plus the policy limits. For CI and for reviewers.

node src/monitor.mjs --watch --senders <addrA,addrB> --interval 30
# Endless watch (Ctrl-C to stop).
```

Both modes append one JSON line per sender per observation to
`quota-log.jsonl` (timestamp, block, remaining/spent quota in wei and
PHRS, pool balance, window and limits). The log is the sponsor-pool
monitoring evidence.

## Configuration

All addresses live in `src/pharos-config.mjs` and are the zero address
until deployment. Fill them in from the deploy output, or export them:

```sh
export PHAROS_RPC_URL=https://atlantic.dplabs-internal.com
export QUOTA_POLICY_ADDRESS=0x...
export SPONSOR_POOL_ADDRESS=0x...
export COUNTER_ADDRESS=0x...
export SPONSOR_CONTRACT_ADDRESS=0x...   # Quickstart TODO, not needed here
```

Only the addresses the command actually needs are required: `check`
needs the policy and the pool, `monitor` needs the pool. The sponsor
contract address is a Quickstart TODO and never blocks either command.
The CLI refuses to run while a required address is still zero.
