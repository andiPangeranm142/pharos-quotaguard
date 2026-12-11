#!/usr/bin/env bash
# Deploy your own FairShare sponsor, end to end, on a disposable local chain.
#
#   bash scripts/deploy-fairshare-local.sh
#
# Builds the contracts and the SDK, then runs sdk/examples/fairshare-local.mjs:
# policy paused at birth, registry cap priced from the water level, one
# campaign sized from users and actions, lock, unpause, a real off-chain
# backend voucher, ALLOW and reason-coded DENYs from the contract itself,
# a willPay reservation, and the full exit cycle. Local Anvil only, no
# Atlantic transaction, no key anywhere. VAULT_MAX_GAS_PRICE_WEI changes
# the cap and the priced lock follows it. Exits non-zero on any failure.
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
node sdk/examples/fairshare-local.mjs
