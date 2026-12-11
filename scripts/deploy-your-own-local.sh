#!/usr/bin/env bash
# Deploy your own QuotaGuard, end to end, on a disposable local chain.
#
#   bash scripts/deploy-your-own-local.sh
#
# This is the stranger path from docs/DEPLOY_YOUR_OWN.md, executed rather
# than described. It starts Anvil (a local EVM, NOT Atlantic) with the
# Atlantic chain ID so the policy's chain check sees the value it was
# configured for, then:
#
#   1. deploys a mock SponsorRegistry (the test mock, which enforces the
#      full-exit and 256 block delay rules; Atlantic has the real one),
#   2. deploys QuotaPolicy and Counter through the real
#      script/Deploy.s.sol, which sets both sender rules, the target,
#      both selectors, and the registry gas-price cap, and leaves the
#      policy paused,
#   3. reads every configured value back from the chain and asserts it,
#      including the registry cap and the honest PAUSED preview,
#   4. locks local test funds through fundAndLock(), reads the lock back,
#      and only then unpauses, in the same order a live deployment must
#      follow,
#   5. asks the deployed contract's own preview() for a clean ALLOW with
#      the exact worst-case reservation, a reason-coded DENY for the
#      unlisted sender, and a DENY one gas above the cap,
#   6. proves the money can always leave: full exit, 256 blocks mined,
#      claim, locked balance back to zero (skip with
#      PROVE_EXIT_CYCLE=false if you want to keep poking at the lock).
#
# Everything here is local and disposable. The only key is Anvil's
# well-known local test key, the funds are Anvil test funds, no Atlantic
# transaction is sent, and Anvil cannot produce a native type 0x53
# sponsored transaction, so the ALLOW below is the contract's preview()
# answer, not a sponsored receipt. That limit is the point of labelling
# this Anvil instead of dressing it up as the live chain.
#
# Make it yours without editing code. Every value the deploy script
# accepts is read from the environment here too, and the read-back
# assertions follow the same values, for example:
#
#   ACCOUNT_A_ADDRESS=0xYourA ACCOUNT_B_ADDRESS=0xYourB \
#   BUDGET_B_WEI=5000000000000000 MAX_TRANSACTIONS_PER_EPOCH=10 \
#   bash scripts/deploy-your-own-local.sh
#
# preview() runs as eth_call from the sender address, so your A, B, and C
# need no keys and no funds for this proof. Other knobs: ANVIL_PORT
# (default 18545), LOCAL_LOCK_WEI (default 1 ether of Anvil test funds),
# KEEP_ANVIL_RUNNING=true to hold the chain open at the end so you can
# call the printed addresses yourself (Ctrl-C stops it).
#
# The first run in a clean clone needs network once, for the pinned
# forge-std submodule and the pinned Solidity compiler. No npm packages
# are needed: the chain assertions are standard-library Python.
# Exits non-zero on the first failure.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

export PATH="$HOME/.foundry/bin:$PATH"
for tool in forge anvil cast python3 curl; do
  command -v "$tool" >/dev/null || { echo "FAIL: $tool not found"; exit 1; }
done

ANVIL_PORT="${ANVIL_PORT:-18545}"
LOCAL_RPC="http://127.0.0.1:$ANVIL_PORT"

# Anvil's well-known local test accounts. Local only, never real keys or
# real funds. A, B, and C can be replaced with your own addresses; the
# deployer must stay an Anvil-funded account, which is why its key is not
# a knob here. On Atlantic the deployer key comes from your own .env.
DEPLOYER_KEY="0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
DEPLOYER_ADDRESS="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
ACCOUNT_A="${ACCOUNT_A_ADDRESS:-0x70997970C51812dc3A010C7d01b50e0d17dc79C8}"
ACCOUNT_B="${ACCOUNT_B_ADDRESS:-0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC}"
ACCOUNT_C="${ACCOUNT_C_ADDRESS:-0x90F79bf6EB2c4f870365E785982E1f101E93b906}"

# The same defaults script/Deploy.s.sol uses, named here so the read-back
# assertions know exactly what to expect when you override them.
EXPECTED_CHAIN_ID="${EXPECTED_CHAIN_ID:-688689}"
MAX_GAS_LIMIT_PER_TX="${MAX_GAS_LIMIT_PER_TX:-300000}"
MAX_UPFRONT_COST_PER_TX_WEI="${MAX_UPFRONT_COST_PER_TX_WEI:-6000000000000000}"
BUDGET_A_WEI="${BUDGET_A_WEI:-20000000000000000}"
BUDGET_B_WEI="${BUDGET_B_WEI:-10000000000000000}"
MAX_TRANSACTIONS_PER_EPOCH="${MAX_TRANSACTIONS_PER_EPOCH:-25}"
VAULT_MAX_GAS_PRICE_WEI="${VAULT_MAX_GAS_PRICE_WEI:-20000000000}"
LOCAL_LOCK_WEI="${LOCAL_LOCK_WEI:-1000000000000000000}"
PROVE_EXIT_CYCLE="${PROVE_EXIT_CYCLE:-true}"
export EXPECTED_CHAIN_ID MAX_GAS_LIMIT_PER_TX MAX_UPFRONT_COST_PER_TX_WEI
export BUDGET_A_WEI BUDGET_B_WEI MAX_TRANSACTIONS_PER_EPOCH
export VAULT_MAX_GAS_PRICE_WEI LOCAL_LOCK_WEI

echo "== 0. Bootstrap and build (network on a clean clone only) =="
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
forge build >/dev/null
echo "Built with the pinned compiler settings from foundry.toml"

WORK="$(mktemp -d)"
ANVIL_PID=""
cleanup() {
  if [ -n "$ANVIL_PID" ]; then kill "$ANVIL_PID" 2>/dev/null || true; fi
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "== 1. Anvil on $LOCAL_RPC, chain ID $EXPECTED_CHAIN_ID (local, not Atlantic) =="
anvil --port "$ANVIL_PORT" --chain-id "$EXPECTED_CHAIN_ID" --silent >"$WORK/anvil.log" 2>&1 &
ANVIL_PID=$!
WANT_CHAIN_HEX="$(python3 -c "print(hex($EXPECTED_CHAIN_ID))")"
for _ in $(seq 1 30); do
  if curl -s -X POST "$LOCAL_RPC" -H 'Content-Type: application/json' \
      -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' \
      | grep -q "$WANT_CHAIN_HEX"; then break; fi
  sleep 1
done
curl -s -X POST "$LOCAL_RPC" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' | grep -q "$WANT_CHAIN_HEX" \
  || { echo "FAIL: Anvil did not come up (is port $ANVIL_PORT taken? set ANVIL_PORT)"; cat "$WORK/anvil.log"; exit 1; }
DERIVED="$(cast wallet address --private-key "$DEPLOYER_KEY")"
[ "$DERIVED" = "$DEPLOYER_ADDRESS" ] || { echo "FAIL: local test key mismatch"; exit 1; }
echo "Anvil up. Deployer (Anvil test account): $DEPLOYER_ADDRESS"

echo "== 2. Mock SponsorRegistry (Atlantic has the real registry) =="
forge create test/QuotaPolicy.t.sol:MockSponsorRegistry \
  --rpc-url "$LOCAL_RPC" --private-key "$DEPLOYER_KEY" --broadcast \
  >"$WORK/registry.txt" 2>&1 || { echo "FAIL: mock registry deploy failed"; cat "$WORK/registry.txt"; exit 1; }
REGISTRY="$(grep -E 'Deployed to: 0x' "$WORK/registry.txt" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
[ -n "$REGISTRY" ] || { echo "FAIL: could not parse mock registry address"; cat "$WORK/registry.txt"; exit 1; }
echo "MockSponsorRegistry: $REGISTRY"

echo "== 3. Your policy, through the real script/Deploy.s.sol, paused =="
DEPLOYER_PRIVATE_KEY="$DEPLOYER_KEY" \
ACCOUNT_A_ADDRESS="$ACCOUNT_A" \
ACCOUNT_B_ADDRESS="$ACCOUNT_B" \
SPONSOR_REGISTRY_ADDRESS="$REGISTRY" \
UNPAUSE=false \
forge script script/Deploy.s.sol --rpc-url "$LOCAL_RPC" --broadcast --start-fresh \
  >"$WORK/deploy.txt" 2>&1 || { echo "FAIL: deploy script failed"; cat "$WORK/deploy.txt"; exit 1; }
POLICY="$(grep -E 'QuotaPolicy: 0x' "$WORK/deploy.txt" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
COUNTER="$(grep -E 'Counter: 0x' "$WORK/deploy.txt" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)"
[ -n "$POLICY" ] && [ -n "$COUNTER" ] || { echo "FAIL: could not parse deployed addresses"; cat "$WORK/deploy.txt"; exit 1; }
echo "QuotaPolicy: $POLICY"
echo "Counter:     $COUNTER"
echo "Sender A:    $ACCOUNT_A"
echo "Sender B:    $ACCOUNT_B"
echo "Unlisted C:  $ACCOUNT_C"

export LOCAL_RPC POLICY COUNTER REGISTRY ACCOUNT_A ACCOUNT_B ACCOUNT_C

# One assertion helper for every stage. It reuses scripts/pharos_rpc.py
# for ABI encoding and selectors, but points at the local addresses
# above, never at the live constants in that module.
cat > "$WORK/check.py" <<'PY'
import json, os, sys, urllib.request
sys.path.insert(0, os.path.join(os.getcwd(), "scripts"))
from pharos_rpc import CONTEXT_TYPE, addr_word, encode_context, selector, word, words_of

RPC, POLICY, COUNTER = os.environ["LOCAL_RPC"], os.environ["POLICY"], os.environ["COUNTER"]
A, B, C = os.environ["ACCOUNT_A"], os.environ["ACCOUNT_B"], os.environ["ACCOUNT_C"]
env = lambda k: int(os.environ[k])
fails = []

def call(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.load(r)
    if "error" in data:
        raise SystemExit(f"FAIL: {method} error: {data['error']}")
    return data["result"]

def view(sig, args="", to=POLICY):
    return [int(w, 16) for w in words_of(call("eth_call", [{"to": to, "data": selector(sig) + args}, "latest"]))]

def preview(sender, gas_limit=200_000, max_fee=10 * 10**9):
    data = encode_context(selector(f"preview({CONTEXT_TYPE})"), sender, 0, gas_limit,
                          max_fee, COUNTER, 0, selector("ping()"),
                          chain_id=env("EXPECTED_CHAIN_ID"))
    w = words_of(call("eth_call", [{"from": sender, "to": POLICY, "data": data}, "latest"]))
    return {"allowed": bool(int(w[0], 16)),
            "reason": bytes.fromhex(w[1]).rstrip(b"\x00").decode(),
            "upfront": int(w[2], 16), "spent": int(w[3], 16),
            "remaining": int(w[4], 16), "txs": int(w[5], 16)}

def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {got!r}" + ("" if ok else f"  (expected {want!r})"))
    if not ok:
        fails.append(name)

stage = sys.argv[1]
if stage == "configured":
    check("paused at birth", view("paused()")[0], 1)
    check("epoch", view("currentEpoch()")[0], 1)
    check("gas cap per transaction", view("maxGasLimitPerTx()")[0], env("MAX_GAS_LIMIT_PER_TX"))
    check("worst-case fee cap (wei)", view("maxUpfrontCostPerTx()")[0], env("MAX_UPFRONT_COST_PER_TX_WEI"))
    vault = view("vaultStatus()")
    check("registry locked before funding (wei)", vault[0], 0)
    check("registry gas-price cap set by the deploy script (wei)", vault[1], env("VAULT_MAX_GAS_PRICE_WEI"))
    check("registry withdraw delay (blocks)", vault[4], 256)
    check("rule A (allowed, budget, count)", view("senderRules(address)", addr_word(A)),
          [1, env("BUDGET_A_WEI"), env("MAX_TRANSACTIONS_PER_EPOCH")])
    check("rule B (allowed, budget, count)", view("senderRules(address)", addr_word(B)),
          [1, env("BUDGET_B_WEI"), env("MAX_TRANSACTIONS_PER_EPOCH")])
    check("C is not listed", view("senderRules(address)", addr_word(C))[0], 0)
    check("Counter is an allowed target", view("allowedTarget(address)", addr_word(COUNTER))[0], 1)
    for sig in ("ping()", "pingOrRevert(bool)"):
        sel = selector(sig)[2:].ljust(64, "0")
        check(f"selector {sig} allowed", view("allowedSelector(address,bytes4)", addr_word(COUNTER) + sel)[0], 1)
    check("a foreign selector is not", view("allowedSelector(address,bytes4)",
          addr_word(COUNTER) + "deadbeef".ljust(64, "0"))[0], 0)
    check("preview before funding answers honestly", preview(B)["reason"], "PAUSED")
elif stage == "funded":
    check("locked after fundAndLock (wei)", view("vaultStatus()")[0], env("LOCAL_LOCK_WEI"))
    check("still paused until the owner says otherwise", view("paused()")[0], 1)
elif stage == "live":
    check("unpaused", view("paused()")[0], 0)
    # A clean ping that fits your own numbers too, not only the defaults:
    # inside the gas cap, the fee cap, and both budgets at 10 gwei.
    gas = min(200_000, env("MAX_GAS_LIMIT_PER_TX"),
              env("MAX_UPFRONT_COST_PER_TX_WEI") // (10 * 10**9),
              env("BUDGET_A_WEI") // (10 * 10**9),
              env("BUDGET_B_WEI") // (10 * 10**9))
    if gas <= 0:
        raise SystemExit("FAIL: your caps and budgets leave no room for a ping at 10 gwei")
    got = preview(B, gas_limit=gas)
    check("B ping() preview", got["reason"], "ALLOW")
    check("  worst-case reservation is gasLimit * maxFeePerGas (wei)", got["upfront"], gas * 10 * 10**9)
    check("  B remaining budget before it (wei)", got["remaining"], env("BUDGET_B_WEI"))
    check("A ping() preview", preview(A, gas_limit=gas)["reason"], "ALLOW")
    check("C, never allowlisted", preview(C, gas_limit=gas)["reason"], "SENDER_NOT_ALLOWED")
    check("one gas above the cap", preview(B, gas_limit=env("MAX_GAS_LIMIT_PER_TX") + 1)["reason"],
          "GAS_CAP_EXCEEDED")
    check("preview wrote nothing: B usage still zero",
          view("usageOf(address)", addr_word(B))[1:], [0, env("BUDGET_B_WEI"), 0])
elif stage == "exited":
    vault = view("vaultStatus()")
    check("locked after exit and claim (wei)", vault[0], 0)
    check("nothing pending after the claim (wei)", vault[2], 0)
else:
    raise SystemExit(f"unknown stage {stage}")
if fails:
    raise SystemExit(f"FAIL: {len(fails)} check(s) failed in stage {stage}")
PY

echo "== 4. Read the configuration back from the chain =="
python3 "$WORK/check.py" configured

echo "== 5. Lock local test funds, then unpause (the live order, locally) =="
cast send --rpc-url "$LOCAL_RPC" --private-key "$DEPLOYER_KEY" \
  "$POLICY" "fundAndLock()" --value "$LOCAL_LOCK_WEI" >/dev/null
python3 "$WORK/check.py" funded
cast send --rpc-url "$LOCAL_RPC" --private-key "$DEPLOYER_KEY" \
  "$POLICY" "setPaused(bool)" false >/dev/null

echo "== 6. The contract judges: ALLOW, and reason-coded DENYs =="
python3 "$WORK/check.py" live

if [ "$PROVE_EXIT_CYCLE" = "true" ]; then
  echo "== 7. The money can always leave: full exit, delay, claim =="
  cast send --rpc-url "$LOCAL_RPC" --private-key "$DEPLOYER_KEY" \
    "$POLICY" "requestVaultExit()" >/dev/null
  cast rpc --rpc-url "$LOCAL_RPC" anvil_mine 256 >/dev/null
  cast send --rpc-url "$LOCAL_RPC" --private-key "$DEPLOYER_KEY" \
    "$POLICY" "claimVaultExit()" >/dev/null
  python3 "$WORK/check.py" exited
else
  echo "== 7. Exit cycle skipped by PROVE_EXIT_CYCLE=false =="
fi

echo ""
echo "Your deployment, on this disposable Anvil chain only:"
echo "  RPC $LOCAL_RPC  chain ID $EXPECTED_CHAIN_ID"
echo "  MockSponsorRegistry $REGISTRY"
echo "  QuotaPolicy $POLICY"
echo "  Counter $COUNTER"
echo "Anvil, not Atlantic: no live transaction, no native 0x53 send, and"
echo "the ALLOW above is preview(), not a sponsored receipt. The Atlantic"
echo "path, step by step, is docs/DEPLOY_YOUR_OWN.md."
echo ""
echo "DEPLOY YOUR OWN (LOCAL) PASSED"

if [ "${KEEP_ANVIL_RUNNING:-false}" = "true" ]; then
  echo "KEEP_ANVIL_RUNNING=true: the chain stays up at $LOCAL_RPC. Ctrl-C stops it."
  wait "$ANVIL_PID"
fi
