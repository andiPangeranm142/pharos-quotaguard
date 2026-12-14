#!/usr/bin/env bash
# A second team redeploys FairShare with its own numbers, timed, local only.
#
#   bash scripts/second-team-local.sh
#   TEAM_USERS=40 TEAM_GUARANTEED=10 TEAM_CAP_GWEI=3 \
#     bash scripts/second-team-local.sh
#
# Builds the contracts and the SDK, then runs sdk/examples/second-team.mjs:
# mock registry, policy paused at birth, registry cap priced from the water
# level, one campaign sized from your users and actions, one backend
# voucher, ALLOW and reason-coded DENYs from the contract itself, a willPay
# reservation, an epoch advance retiring the voucher, and the full exit
# cycle, each stage timed on the machine that runs it. Knobs: TEAM_USERS,
# TEAM_GUARANTEED, TEAM_SURPLUS_EACH, TEAM_SURPLUS_TOTAL, TEAM_CAP_GWEI,
# ANVIL_PORT. Local Anvil only, no Atlantic transaction, no key anywhere.
# Exits non-zero on any failure.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
export PATH="$HOME/.foundry/bin:$PATH"
for tool in forge anvil node npm; do
  command -v "$tool" >/dev/null || { echo "FAIL: $tool not found"; exit 1; }
done
if [ ! -f lib/forge-std/src/Test.sol ]; then
  git submodule update --init --recursive
fi
forge build >/dev/null
if [ ! -d sdk/node_modules ]; then (cd sdk && npm install --no-audit --no-fund >/dev/null); fi
(cd sdk && npm run build >/dev/null)
node sdk/examples/second-team.mjs
