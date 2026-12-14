#!/usr/bin/env bash
# QuotaGuard local verification: full reproduction in one command.
#
# The first run in a clean clone needs network once, for the forge-std
# submodule, the pinned Solidity compiler, and the guard's npm packages.
# This script fetches what is missing and says so; every run after that
# is offline. Set ANVIL_PORT if 8545 is taken on your machine.
#
#   bash scripts/local-verify.sh
#
# What it does, in order:
#   0. Bootstrap a clean clone (submodule and guard packages, once)
#   1. forge build + forge test (71 tests: both policies, two stateful
#      invariant campaigns of 64 runs of 48 calls, write-set proofs)
#   2. scripts/check-determinism.py against the compiled runtime: no
#      clock or block opcode anywhere, no balance or external-call
#      opcode in the decision path
#   3. node --check on every JS file
#   4. Starts Anvil on 127.0.0.1:$ANVIL_PORT (8545 unless overridden)
#      with chain ID 688689 (the Atlantic
#      chain ID), deploys a mock SponsorRegistry, then QuotaPolicy and
#      Counter through script/Deploy.s.sol (UNPAUSE=true locally only;
#      the live predecessor QuotaPolicy stays paused with 0 locked as the
#      fallback, FairShare in front is funded and unpaused, and this
#      offline run touches neither)
#   5. Runs the Preflight Guard five ways: ALLOW, DENY (unlisted
#      sender), DENY (gas cap), DENY (selector), plus the gas-estimation
#      path (no --gas-limit)
#   6. Runs the monitor in --once mode and checks it exits 0
#   7. Runs the evidence script: an unknown hash must fail, and the case
#      template with no hashes yet must report 6 TODO and 0 failed
#
# What it does NOT do: no real network, no funds beyond Anvil's
# well-known local test key, no transaction on Atlantic, no sponsored
# (type 0x53) transaction. Anvil cannot produce one; the fifteen Atlantic
# evidence receipts and the forty-six campaign 1 receipts through
# FairShare as payer are recorded in
# live-evidence/fairshare-evidence-live.json and
# evidence/campaign1-draw.json and checked live by the read-only
# scripts, not by this offline command.
#
# Exits non-zero on the first failure. Cleans up Anvil and temp files.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

export PATH="$HOME/.foundry/bin:$PATH"
command -v forge >/dev/null || { echo "FAIL: forge not found (expected in ~/.foundry/bin)"; exit 1; }
command -v anvil >/dev/null || { echo "FAIL: anvil not found (expected in ~/.foundry/bin)"; exit 1; }
command -v cast >/dev/null || { echo "FAIL: cast not found (expected in ~/.foundry/bin)"; exit 1; }
command -v node >/dev/null || { echo "FAIL: node not found"; exit 1; }
command -v python3 >/dev/null || { echo "FAIL: python3 not found"; exit 1; }
command -v npm >/dev/null || { echo "FAIL: npm not found"; exit 1; }
command -v curl >/dev/null || { echo "FAIL: curl not found"; exit 1; }

ANVIL_PORT="${ANVIL_PORT:-8545}"
LOCAL_RPC="http://127.0.0.1:$ANVIL_PORT"

echo "== 0. Bootstrap: submodule and guard packages (network on a clean clone only) =="
if [ ! -f lib/forge-std/src/Test.sol ]; then
  if [ -e .git ] && command -v git >/dev/null; then
    echo "lib/forge-std is empty; fetching the pinned submodule (needs network this once)"
    git submodule update --init --recursive
  else
    echo "FAIL: lib/forge-std is missing and this is not a git clone."
    echo "Clone the repository with git, or place forge-std at lib/forge-std yourself."
    exit 1
  fi
fi
[ -f lib/forge-std/src/Test.sol ] || { echo "FAIL: lib/forge-std still missing after bootstrap"; exit 1; }
if [ ! -d guard/node_modules/ethers ]; then
  echo "guard/node_modules is missing; running npm ci from the lockfile (needs network this once)"
  npm ci --prefix guard --no-audit --no-fund
fi
[ -d guard/node_modules/ethers ] || { echo "FAIL: guard dependencies still missing after npm ci"; exit 1; }
if [ ! -d sdk/node_modules/ethers ]; then
  echo "sdk/node_modules is missing; running npm ci from the lockfile (needs network this once)"
  npm ci --prefix sdk --no-audit --no-fund
fi
[ -d sdk/node_modules/typescript ] || { echo "FAIL: sdk dependencies still missing after npm ci"; exit 1; }
echo "Bootstrap done: forge-std present, guard and sdk packages present"

WORK="$(mktemp -d)"
ANVIL_LOG="$WORK/anvil.log"
ANVIL_PID=""
cleanup() {
  if [ -n "$ANVIL_PID" ]; then kill "$ANVIL_PID" 2>/dev/null || true; fi
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "== 1. forge build =="
forge build --build-info --force >/dev/null

echo "== 2. forge test =="
forge test

echo "== 3. Determinism check on the compiled runtime =="
python3 scripts/check-determinism.py
python3 scripts/check-determinism-fairshare.py

echo "== 4. node --check =="
for f in guard/src/*.mjs scripts/*.mjs app/*.js sdk/examples/*.mjs sdk/test/*.mjs signer/*.mjs signer/*.js; do node --check "$f"; done
echo "JS syntax OK"

echo "== 5. Anvil on $LOCAL_RPC, chain ID 688689 =="
anvil --port "$ANVIL_PORT" --chain-id 688689 --block-time 1 --silent >"$ANVIL_LOG" 2>&1 &
ANVIL_PID=$!
for _ in $(seq 1 30); do
  if curl -s -X POST $LOCAL_RPC -H 'Content-Type: application/json' \
      -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' \
      | grep -q "0xa8231"; then break; fi
  sleep 1
done
curl -s -X POST $LOCAL_RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' | grep -q "0xa8231" \
  || { echo "FAIL: Anvil did not come up with chain ID 688689"; cat "$ANVIL_LOG"; exit 1; }
echo "Anvil up, chain ID 688689"

# Anvil's well-known local test key/accounts. Local only, never a real key.
# NOTE: this must be exactly 64 hex digits. A shorter key still parses as
# a number and derives an unfunded address, failing the broadcast with a
# confusing "insufficient funds" error, so validate it first.
DEPLOYER_KEY="0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
DEPLOYER_ADDRESS="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
ACCOUNT_A="0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
ACCOUNT_B="0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"
ACCOUNT_C="0x90F79bf6EB2c4f870365E785982E1f101E93b906"

echo "== 6. Validate the local test key =="
DERIVED="$(cast wallet address --private-key "$DEPLOYER_KEY")"
[ "$DERIVED" = "$DEPLOYER_ADDRESS" ] || {
  echo "FAIL: DEPLOYER_KEY does not derive $DEPLOYER_ADDRESS (got $DERIVED)"; exit 1; }
echo "Deployer key OK: $DERIVED"

echo "== 7. Deploy mock registry, QuotaPolicy and Counter to Anvil =="
REGISTRY_OUT="$WORK/registry.txt"
forge create test/QuotaPolicy.t.sol:MockSponsorRegistry \
  --rpc-url $LOCAL_RPC --private-key "$DEPLOYER_KEY" --broadcast \
  >"$REGISTRY_OUT" 2>&1 || { echo "FAIL: mock registry deploy failed"; cat "$REGISTRY_OUT"; exit 1; }
REGISTRY="$(grep -E 'Deployed to: 0x' "$REGISTRY_OUT" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
[ -n "$REGISTRY" ] || { echo "FAIL: could not parse mock registry address"; cat "$REGISTRY_OUT"; exit 1; }

DEPLOY_OUT="$WORK/deploy.txt"
DEPLOYER_PRIVATE_KEY="$DEPLOYER_KEY" \
ACCOUNT_A_ADDRESS="$ACCOUNT_A" \
ACCOUNT_B_ADDRESS="$ACCOUNT_B" \
SPONSOR_REGISTRY_ADDRESS="$REGISTRY" \
UNPAUSE=true \
forge script script/Deploy.s.sol --rpc-url $LOCAL_RPC --broadcast --start-fresh >"$DEPLOY_OUT" 2>&1 || {
  echo "FAIL: forge script deploy failed"; cat "$DEPLOY_OUT"; exit 1; }
# Log lines are indented ("  QuotaPolicy: 0x..."), so do not anchor at ^.
POLICY="$(grep -E 'QuotaPolicy: 0x' "$DEPLOY_OUT" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
COUNTER="$(grep -E 'Counter: 0x' "$DEPLOY_OUT" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
[ -n "$POLICY" ] && [ -n "$COUNTER" ] || {
  echo "FAIL: could not parse deployed addresses"; cat "$DEPLOY_OUT"; exit 1; }
echo "MockRegistry: $REGISTRY"
echo "QuotaPolicy:  $POLICY"
echo "Counter:      $COUNTER"

export PHAROS_RPC_URL="$LOCAL_RPC"
export QUOTA_POLICY_ADDRESS="$POLICY"
export COUNTER_ADDRESS="$COUNTER"
export SPONSOR_REGISTRY_ADDRESS="$REGISTRY"
PING_DATA="$(cast sig "ping()")"

echo "== 8. Preflight Guard: ALLOW =="
OUT="$(node guard/src/preflight.mjs check --from "$ACCOUNT_B" --to "$COUNTER" --data "$PING_DATA" --gas-limit 200000 --max-fee-gwei 10)"
echo "$OUT" | grep -q '"verdict": "ALLOW"' || { echo "FAIL: expected ALLOW"; echo "$OUT"; exit 1; }
echo "$OUT" | grep -q '"upfrontCostWei": "2000000000000000"' || { echo "FAIL: expected 0.002 worst-case reservation"; echo "$OUT"; exit 1; }
echo "ALLOW confirmed, worst case 2000000000000000 wei"

echo "== 9. Preflight Guard: DENY (unlisted sender C) =="
if node guard/src/preflight.mjs check --from "$ACCOUNT_C" --to "$COUNTER" --data "$PING_DATA" --gas-limit 200000 --max-fee-gwei 10 >"$WORK/deny1.txt" 2>&1; then
  echo "FAIL: unlisted sender must be DENY"; exit 1;
fi
grep -q "SENDER_NOT_ALLOWED" "$WORK/deny1.txt" || { echo "FAIL: expected SENDER_NOT_ALLOWED"; cat "$WORK/deny1.txt"; exit 1; }
echo "DENY SENDER_NOT_ALLOWED confirmed"

echo "== 10. Preflight Guard: DENY (gas cap, 300001) =="
if node guard/src/preflight.mjs check --from "$ACCOUNT_B" --to "$COUNTER" --data "$PING_DATA" --gas-limit 300001 --max-fee-gwei 10 >"$WORK/deny2.txt" 2>&1; then
  echo "FAIL: gas cap breach must be DENY"; exit 1;
fi
grep -q "GAS_CAP_EXCEEDED" "$WORK/deny2.txt" || { echo "FAIL: expected GAS_CAP_EXCEEDED"; cat "$WORK/deny2.txt"; exit 1; }
echo "DENY GAS_CAP_EXCEEDED confirmed"

echo "== 11. Preflight Guard: DENY (selector 0xdeadbeef) =="
if node guard/src/preflight.mjs check --from "$ACCOUNT_B" --to "$COUNTER" --data 0xdeadbeef --gas-limit 200000 --max-fee-gwei 10 >"$WORK/deny3.txt" 2>&1; then
  echo "FAIL: unlisted selector must be DENY"; exit 1;
fi
grep -q "SELECTOR_NOT_ALLOWED" "$WORK/deny3.txt" || { echo "FAIL: expected SELECTOR_NOT_ALLOWED"; cat "$WORK/deny3.txt"; exit 1; }
echo "DENY SELECTOR_NOT_ALLOWED confirmed"

echo "== 12. Preflight Guard: gas estimation (no --gas-limit) =="
OUT="$(node guard/src/preflight.mjs check --from "$ACCOUNT_A" --to "$COUNTER" --data "$PING_DATA" --max-fee-gwei 10)"
echo "$OUT" | grep -q '"verdict": "ALLOW"' || { echo "FAIL: estimated check expected ALLOW"; echo "$OUT"; exit 1; }
echo "$OUT" | grep -q '"gasLimitEstimated": true' || { echo "FAIL: expected gasLimitEstimated true"; echo "$OUT"; exit 1; }
echo "Gas estimation path confirmed"

echo "== 13. Monitor --once =="
(cd "$WORK" && node "$REPO/guard/src/monitor.mjs" --once --senders "$ACCOUNT_A,$ACCOUNT_B,$ACCOUNT_C" >"$WORK/monitor.txt" 2>&1)
grep -q "remaining" "$WORK/monitor.txt" || { echo "FAIL: monitor snapshot missing sender line"; cat "$WORK/monitor.txt"; exit 1; }
grep -q "not on the allowlist" "$WORK/monitor.txt" || { echo "FAIL: monitor must show C as unlisted"; cat "$WORK/monitor.txt"; exit 1; }
grep -q "quota-log.jsonl" "$WORK/monitor.txt" || { echo "FAIL: monitor did not write quota-log.jsonl"; exit 1; }
cat "$WORK/monitor.txt"
echo "Monitor snapshot confirmed"

echo "== 14. Evidence script: unknown hash must fail =="
if PHAROS_RPC_URL="$LOCAL_RPC" node scripts/verify-evidence.mjs \
    --hashes 0x0000000000000000000000000000000000000000000000000000000000000000 \
    --out "$WORK/receipts.json" >"$WORK/evidence-neg.txt" 2>&1; then
  echo "FAIL: unknown hash must exit non-zero"; exit 1;
fi
grep -q "found" "$WORK/receipts.json" || { echo "FAIL: evidence file missing"; exit 1; }
echo "Unknown-hash rejection confirmed"

echo "== 15. Evidence template: all TODO, 0 failed =="
cp evidence/cases.TEMPLATE.json "$WORK/cases.json"
PHAROS_RPC_URL="$LOCAL_RPC" node scripts/verify-evidence.mjs \
  --manifest "$WORK/cases.json" --out "$WORK/receipts-manifest.json" >"$WORK/evidence-manifest.txt" 2>&1
grep -q "0 failed, 6 TODO" "$WORK/evidence-manifest.txt" || {
  echo "FAIL: template run did not report 6 TODO / 0 failed"; cat "$WORK/evidence-manifest.txt"; exit 1; }
cat "$WORK/evidence-manifest.txt"
echo "Template TODO run confirmed"

echo "== 16. SDK: types, digest vectors, planner, real contract =="
npm --prefix sdk test >"$WORK/sdk-test.txt" 2>&1 || { cat "$WORK/sdk-test.txt"; exit 1; }
grep -q "SDK TESTS PASSED" "$WORK/sdk-test.txt" || { echo "FAIL: SDK tests"; cat "$WORK/sdk-test.txt"; exit 1; }
cat "$WORK/sdk-test.txt"

echo "== 17. SDK example: a second team adopting the policy =="
node sdk/examples/quest-rewards.mjs >"$WORK/sdk-example.txt" 2>&1 || { cat "$WORK/sdk-example.txt"; exit 1; }
grep -q "QUEST REWARDS EXAMPLE PASSED" "$WORK/sdk-example.txt" || { echo "FAIL: SDK example"; cat "$WORK/sdk-example.txt"; exit 1; }
tail -3 "$WORK/sdk-example.txt"

echo "== 18. SDK FairShare: water level, voucher digest, real contract =="
npm --prefix sdk run test:fairshare >"$WORK/sdk-fairshare.txt" 2>&1 || { cat "$WORK/sdk-fairshare.txt"; exit 1; }
grep -q "FairShare SDK: 28 checks passed" "$WORK/sdk-fairshare.txt" || { echo "FAIL: FairShare SDK tests"; cat "$WORK/sdk-fairshare.txt"; exit 1; }
tail -3 "$WORK/sdk-fairshare.txt"

echo "== 19. FairShare example: a campaign where nobody starves =="
npm --prefix sdk run example:fairshare >"$WORK/sdk-fairshare-example.txt" 2>&1 || { cat "$WORK/sdk-fairshare-example.txt"; exit 1; }
grep -q "FairShare quest example passed" "$WORK/sdk-fairshare-example.txt" || { echo "FAIL: FairShare example"; cat "$WORK/sdk-fairshare-example.txt"; exit 1; }
tail -3 "$WORK/sdk-fairshare-example.txt"

echo ""
echo "Not covered here: a native 0x53 send. Anvil cannot produce one; the fifteen Atlantic evidence receipts and forty-six campaign 1 receipts through FairShare as payer are in live-evidence/fairshare-evidence-live.json and evidence/campaign1-draw.json."
echo "LOCAL VERIFY PASSED"
