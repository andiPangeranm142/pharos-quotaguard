#!/usr/bin/env python3
"""QuotaGuard live evidence runner for Pharos Atlantic (chain 688689).

Default mode is a dry run: read-only RPC calls only. It checks the chain,
the registry vault, the policy rules and the three pack wallets, simulates
every planned case with eth_call state overrides (the pause slot is cleared
inside the simulation only), measures willPay gas with eth_estimateGas, and
writes a JSON report. No key is read in dry mode and nothing is signed.

Broadcast mode needs --broadcast plus a typed confirmation, a locked vault
above the safety floor, and QUOTAGUARD_SIGNER_CMD pointing at the signer
signer adapter (see README.md in this folder). All three stand together: the flag
alone signs nothing, and preflight refuses before the confirmation prompt
while the lock is short. Transactions run one at a time, each receipt is
waited for and verified independently before the next step, any unexpected
result stops the run, and a transaction whose outcome is unclear is never
resent automatically.

Standard library only. No third-party code is imported by this file.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RPC_URL = os.environ.get("PHAROS_RPC_URL", "https://atlantic.dplabs-internal.com")
CHAIN_ID = 688689
POLICY = "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05"
REGISTRY = "0x6971878d08a820dcd2ac83a879752788ade4f6c5"
COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d"
ACCOUNTS = {
    "A": "0xeC7C73F62887D5945E03Aa657f379897a43C22e7",
    "B": "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa",
    "C": "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d",
}
# The address pack lives outside this repository and is never committed.
# Dry mode does not need it; broadcast refuses to sign without it.
PACK_PATH = os.environ.get("QUOTAGUARD_PACK_PATH", "")
HERE = Path(__file__).resolve().parent

WEI = 10**18
GWEI = 10**9
MAX_FEE = 10 * GWEI            # signed maxFeePerGas for ordinary steps
EXACT_BUDGET_FEE = 18 * GWEI   # 250000 * 18 gwei = 0.0045, B's exact remainder
TIP = 0
REGISTRY_CAP_EXPECTED = 20 * GWEI
# Water level at a 20 gwei cap is about 400 PROS (kit docs: block maximum
# transaction count times per-transaction gas limit times the payer cap;
# about 200 PROS at 10 gwei). The exact block parameters are not published,
# so the run refuses to start below 402 PROS locked: the published floor,
# plus room for the rounding in "about", plus more than a hundred times the
# worst-case fee draw of this whole plan (about 0.015 PROS). The requested
# lock is about 410 PROS, so this floor should never be the binding limit.
MIN_LOCKED_WEI = 402 * WEI

BUDGETS = {"A": 20 * 10**15, "B": 10 * 10**15, "C": 0}   # 0.02 / 0.01 / none
MAX_TX_PER_EPOCH = 25
GAS_CAP = 300_000
TX_COST_CAP = 6 * 10**15       # 0.006

SEL = {
    "paused": "0x5c975abb", "owner": "0x8da5cb5b", "currentEpoch": "0x76671808",
    "maxGasLimitPerTx": "0xac42f2d4", "maxUpfrontCostPerTx": "0xfc0f7574",
    "usageOf": "0x634dab75", "senderRules": "0x64c231f4",
    "allowedTarget": "0x5f39f892", "allowedSelector": "0x658e4bd2",
    "vaultStatus": "0x24a8166e", "lockedBalanceOf": "0x59355736",
    "maxGasPriceOf": "0xf96f3820", "withdrawalOf": "0x14bf9d2b",
    "getWithdrawDelayBlocks": "0xa292acb5", "setPaused": "0x16c38b3c",
    "count": "0x06661abd", "preview": "0xa48ae969", "willPay": "0x1e0cf379",
    "ping": "0x5c36b186", "pingOrRevert": "0x3f8977bf",
}
# advanceEpoch(), checked with cast sig.
SEL["advanceEpoch"] = "0x3cf80e6c"
QUOTA_RESERVED_TOPIC = "0xf2c7897f2676a025dfeb4d6c5b5845aedbaa0452b5f430fcb3fd34fdc872469e"

# QuotaPolicy storage layout, read from the deployed source and confirmed
# against live slots: 0 owner, 1 pendingOwner with paused packed at byte
# offset 20, 2 currentEpoch, 3 maxGasLimitPerTx, 4 maxUpfrontCostPerTx,
# 5 senderRules, 6 _usage, 7 allowedTarget, 8 allowedSelector.
# _usage[sender] base slot = keccak256(abi.encode(sender, 6)); fields are
# epoch, spentWei, transactions in consecutive slots.
USAGE_BASE_SLOT = {
    "A": 0x267EA7CBB3921A07DC4D28AB37AEF88B7B707713642B1D1379638F7233BFB2A2,
    "B": 0xB0147DC07EEC94EABC6C37B48FAA1A0F8DB9514653C25E1F686FE6033BBA03E1,
    "C": 0x84BE477FC75E27F8D8D0539B954E0F6D5EB31361C22D3063CCBF7B17F494454B,
}

READ_ONLY_METHODS = {
    "eth_chainId", "eth_blockNumber", "eth_gasPrice", "eth_getBlockByNumber",
    "eth_getBalance", "eth_getTransactionCount", "eth_getStorageAt",
    "eth_getCode", "eth_call", "eth_estimateGas", "eth_getTransactionByHash",
    "eth_getTransactionReceipt",
}


class Rpc:
    def __init__(self, url, allow_broadcast=False):
        self.url = url
        self.allow_broadcast = allow_broadcast

    def batch(self, calls):
        for method, _ in calls:
            if method not in READ_ONLY_METHODS and not (
                self.allow_broadcast and method == "eth_sendRawTransaction"
            ):
                raise RuntimeError(f"RPC method not permitted in this mode: {method}")
        body = [
            {"jsonrpc": "2.0", "id": i + 1, "method": m, "params": p}
            for i, (m, p) in enumerate(calls)
        ]
        last = None
        for attempt in range(5):
            try:
                req = urllib.request.Request(
                    self.url,
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.load(resp)
                by_id = {x["id"]: x for x in data}
                return [by_id[i + 1] for i in range(len(calls))]
            except Exception as exc:  # transport only; RPC errors stay visible
                last = exc
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"RPC transport failed after retries: {last}")

    def call(self, method, params=None):
        out = self.batch([(method, params or [])])[0]
        if "error" in out:
            raise RuntimeError(f"{method} error: {out['error']}")
        return out["result"]

    def try_call(self, method, params=None):
        out = self.batch([(method, params or [])])[0]
        return out


def word(value):
    return format(int(value), "064x")


def addr_word(address):
    return address[2:].lower().rjust(64, "0")


def words_of(hexdata):
    h = hexdata[2:] if hexdata.startswith("0x") else hexdata
    return [h[i:i + 64] for i in range(0, len(h), 64) if h[i:i + 64]]


def as_int(hexdata):
    return int(hexdata, 16) if hexdata and hexdata != "0x" else 0


def reason_text(word_hex):
    raw = bytes.fromhex(word_hex)
    return raw.rstrip(b"\x00").decode("ascii", "replace")


def encode_context(selector, sender, nonce, gas_limit, max_fee, to, value, data_hex):
    """ABI-encode preview/willPay PaymentContext (8 fields, one call)."""
    data = data_hex[2:]
    data_padded = data.ljust(((len(data) + 63) // 64) * 64 or 64, "0") if data else ""
    call_elem = (
        addr_word(to) + word(value) + word(0x60)
        + word(len(data) // 2) + data_padded
    )
    calls = word(1) + word(0x20) + call_elem
    payer_data = word(0)
    head_size = 8 * 32
    ctx = (
        word(CHAIN_ID) + addr_word(sender) + word(nonce) + word(gas_limit)
        + word(max_fee) + word(TIP)
        + word(head_size) + word(head_size + len(calls) // 2)
        + calls + payer_data
    )
    return selector + word(0x20) + ctx


def state_override(epoch, usage, unpaused=True):
    """Override pause, epoch and per-sender usage inside a simulation only."""
    diff = {}
    if unpaused:
        # Slot 1 holds pendingOwner (zero on chain) plus paused at offset 20.
        diff["0x" + word(1)] = "0x" + word(0)
    diff["0x" + word(2)] = "0x" + word(epoch)
    for label, (u_epoch, spent, txs) in usage.items():
        base = USAGE_BASE_SLOT[label]
        diff["0x" + word(base)] = "0x" + word(u_epoch)
        diff["0x" + word(base + 1)] = "0x" + word(spent)
        diff["0x" + word(base + 2)] = "0x" + word(txs)
    return {POLICY: {"stateDiff": diff}}


def build_plan(nonces):
    """The full ordered plan. Usage snapshots are the state before each step."""
    ping = SEL["ping"]
    revert = SEL["pingOrRevert"] + word(1)
    n = dict(nonces)
    steps = []

    def admin(step_id, title, data, gas):
        steps.append({
            "id": step_id, "kind": "admin", "title": title, "sender": "A",
            "to": POLICY, "data": data, "value": 0, "gasLimit": gas,
            "maxFeePerGas": MAX_FEE, "nonce": n["A"], "expectedStatus": 1,
            "feePayer": "sender",
        })
        n["A"] += 1

    def sponsored(step_id, title, sender, data, gas, fee, value, reason,
                  status, approved, epoch, usage_before, note):
        steps.append({
            "id": step_id, "kind": "sponsored", "title": title, "sender": sender,
            "to": COUNTER, "data": data, "value": value, "gasLimit": gas,
            "maxFeePerGas": fee, "nonce": n[sender],
            "expectedReason": reason, "expectedStatus": status,
            "expectedApproved": approved,
            "feePayer": "sponsor" if approved else "sender",
            "simEpoch": epoch,
            "simUsage": {k: list(v) for k, v in usage_before.items()},
            "note": note,
        })
        n[sender] += 1

    e = 1
    usage = {"A": (0, 0, 0), "B": (0, 0, 0), "C": (0, 0, 0)}
    admin("L0", "Owner unpauses the policy", SEL["setPaused"] + word(0), 60_000)

    sponsored("L1", "B ping, sponsored success, sender delta must be 0",
              "B", ping, 250_000, MAX_FEE, 0, "ALLOW", 1, True, e, usage,
              "Reserves 0.0025 of B's 0.01 budget.")
    usage["B"] = (e, 25 * 10**14, 1)
    sponsored("L2", "C ping, sender never allowlisted",
              "C", ping, 120_000, MAX_FEE, 0, "SENDER_NOT_ALLOWED", 0, False, e, usage,
              "Included decline; C pays its own gas.")
    sponsored("L3", "A pingOrRevert(true), approved then target reverts",
              "A", revert, 250_000, MAX_FEE, 0, "ALLOW", 0, True, e, usage,
              "QuotaReserved stays in the reverted receipt; A spend rises by 0.0025.")
    usage["A"] = (e, 25 * 10**14, 1)
    sponsored("L4", "A ping with value tampered to 1 wei",
              "A", ping, 120_000, MAX_FEE, 1, "NONZERO_VALUE", 0, False, e, usage,
              "Included decline; A pays gas, the 1 wei is not delivered.")
    sponsored("L5", "B calls a foreign selector 0xdeadbeef",
              "B", "0xdeadbeef", 120_000, MAX_FEE, 0, "SELECTOR_NOT_ALLOWED", 0, False, e, usage,
              "Included decline; B pays its own gas.")
    sponsored("L6", "B ping at the exact gas cap, 300000",
              "B", ping, 300_000, MAX_FEE, 0, "ALLOW", 1, True, e, usage,
              "Inclusive boundary. B spend reaches 0.0055, remainder 0.0045.")
    usage["B"] = (e, 55 * 10**14, 2)
    sponsored("L7", "B ping one gas above the cap, 300001",
              "B", ping, 300_001, MAX_FEE, 0, "GAS_CAP_EXCEEDED", 0, False, e, usage,
              "On chain, not preview only: B can cover the 0.00300001 upfront.")
    sponsored("L8", "B ping spending the exact remaining budget",
              "B", ping, 250_000, EXACT_BUDGET_FEE, 0, "ALLOW", 1, True, e, usage,
              "250000 * 18 gwei = 0.0045 exactly. The plus-1-wei twin is "
              "preview only, because no realistic gas and fee pair inside "
              "the 20 gwei registry cap lands one wei above the remainder.")
    usage["B"] = (e, 10 * 10**15, 3)
    sponsored("L9", "B ping after the budget is exactly spent",
              "B", ping, 120_000, MAX_FEE, 0, "QUOTA_EXCEEDED", 0, False, e, usage,
              "Proves the exhausted state on chain before the epoch turns.")
    admin("L10", "Owner advances the epoch", SEL["advanceEpoch"], 60_000)
    e = 2
    sponsored("L11", "B ping in the fresh epoch",
              "B", ping, 250_000, MAX_FEE, 0, "ALLOW", 1, True, e, usage,
              "Old usage slots still hold epoch 1 numbers and are ignored. "
              "The system is left usable, with B at 0.0025 of a fresh 0.01.")
    return steps


def preview_call(rpc, step, override=None, gas_limit=None, max_fee=None):
    data = encode_context(
        SEL["preview"], ACCOUNTS[step["sender"]], step["nonce"],
        gas_limit if gas_limit is not None else step["gasLimit"],
        max_fee if max_fee is not None else step["maxFeePerGas"],
        step["to"], step["value"], step["data"],
    )
    params = [{"from": ACCOUNTS[step["sender"]], "to": POLICY, "data": data}, "latest"]
    if override:
        params.append(override)
    out = rpc.try_call("eth_call", params)
    if "error" in out:
        return {"error": out["error"]}
    w = words_of(out["result"])
    return {
        "allowed": bool(int(w[0], 16)), "reason": reason_text(w[1]),
        "upfrontCostWei": int(w[2], 16), "spentWei": int(w[3], 16),
        "remainingWei": int(w[4], 16), "transactions": int(w[5], 16),
    }


def estimate(rpc, tx, override=None):
    params = [tx, "latest"]
    if override:
        params.append(override)
    out = rpc.try_call("eth_estimateGas", params)
    if "error" in out:
        return {"error": str(out["error"])[:300]}
    return {"gas": int(out["result"], 16)}


def read_state(rpc):
    calls = [
        ("eth_chainId", []), ("eth_blockNumber", []), ("eth_gasPrice", []),
        ("eth_getBlockByNumber", ["latest", False]),
        ("eth_call", [{"to": POLICY, "data": SEL["paused"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["owner"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["currentEpoch"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["maxGasLimitPerTx"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["maxUpfrontCostPerTx"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["vaultStatus"]}, "latest"]),
        ("eth_call", [{"to": REGISTRY, "data": SEL["lockedBalanceOf"] + addr_word(POLICY)}, "latest"]),
        ("eth_call", [{"to": REGISTRY, "data": SEL["maxGasPriceOf"] + addr_word(POLICY)}, "latest"]),
        ("eth_call", [{"to": REGISTRY, "data": SEL["withdrawalOf"] + addr_word(POLICY)}, "latest"]),
        ("eth_call", [{"to": COUNTER, "data": SEL["count"]}, "latest"]),
        ("eth_call", [{"to": POLICY, "data": SEL["allowedTarget"] + addr_word(COUNTER)}, "latest"]),
    ]
    for sel in (SEL["ping"], SEL["pingOrRevert"]):
        calls.append(("eth_call", [{
            "to": POLICY,
            "data": SEL["allowedSelector"] + addr_word(COUNTER) + sel[2:].ljust(64, "0"),
        }, "latest"]))
    for label in "ABC":
        a = ACCOUNTS[label]
        calls += [
            ("eth_getBalance", [a, "latest"]),
            ("eth_getTransactionCount", [a, "latest"]),
            ("eth_getTransactionCount", [a, "pending"]),
            ("eth_call", [{"to": POLICY, "data": SEL["senderRules"] + addr_word(a)}, "latest"]),
            ("eth_call", [{"to": POLICY, "data": SEL["usageOf"] + addr_word(a)}, "latest"]),
        ]
    out = rpc.batch(calls)
    for (m, _), o in zip(calls, out):
        if "error" in o:
            raise RuntimeError(f"{m} error: {o['error']}")
    r = [o["result"] for o in out]
    block = r[3]
    vault = [int(x, 16) for x in words_of(r[9])]
    withdrawal = [int(x, 16) for x in words_of(r[12])]
    state = {
        "chainId": int(r[0], 16), "blockNumber": int(r[1], 16),
        "gasPriceWei": int(r[2], 16),
        "baseFeePerGasWei": int(block["baseFeePerGas"], 16) if block.get("baseFeePerGas") else None,
        "paused": bool(as_int(r[4])),
        "owner": "0x" + words_of(r[5])[0][-40:],
        "currentEpoch": as_int(r[6]),
        "maxGasLimitPerTx": as_int(r[7]),
        "maxUpfrontCostPerTxWei": as_int(r[8]),
        "vaultStatus": {
            "lockedWei": vault[0], "maxGasPriceWei": vault[1],
            "pendingExitWei": vault[2], "exitReadyBlock": vault[3],
            "withdrawDelayBlocks": vault[4],
        },
        "registryLockedWei": as_int(r[10]),
        "registryCapWei": as_int(r[11]),
        "withdrawal": {"amountWei": withdrawal[0], "readyBlock": withdrawal[1]},
        "counterCount": as_int(r[13]),
        "counterAllowed": bool(as_int(r[14])),
        "pingAllowed": bool(as_int(r[15])),
        "pingOrRevertAllowed": bool(as_int(r[16])),
        "accounts": {},
    }
    i = 17
    for label in "ABC":
        rule = words_of(r[i + 3]); usage = [int(x, 16) for x in words_of(r[i + 4])]
        state["accounts"][label] = {
            "address": ACCOUNTS[label],
            "balanceWei": int(r[i], 16),
            "nonce": int(r[i + 1], 16),
            "pendingNonce": int(r[i + 2], 16),
            "rule": {"allowed": bool(int(rule[0], 16)), "budgetWei": int(rule[1], 16),
                     "maxTransactions": int(rule[2], 16)},
            "usage": {"epoch": usage[0], "spentWei": usage[1],
                      "remainingWei": usage[2], "transactions": usage[3]},
        }
        i += 5
    return state


def preflight_problems(state, for_broadcast):
    p = []
    if state["chainId"] != CHAIN_ID:
        p.append(f"chainId {state['chainId']} is not {CHAIN_ID}")
    if state["owner"].lower() != ACCOUNTS["A"].lower():
        p.append("policy owner is not account A")
    if state["registryCapWei"] != REGISTRY_CAP_EXPECTED:
        p.append(f"registry cap {state['registryCapWei']} is not 20 gwei")
    if state["withdrawal"]["amountWei"] != 0:
        p.append("a registry exit is pending; sponsorship would be refused")
    if state["maxGasLimitPerTx"] != GAS_CAP or state["maxUpfrontCostPerTxWei"] != TX_COST_CAP:
        p.append("policy gas or cost cap differs from the plan")
    if not (state["counterAllowed"] and state["pingAllowed"] and state["pingOrRevertAllowed"]):
        p.append("counter target or selector allowlist is incomplete")
    for label in "AB":
        a = state["accounts"][label]
        if not a["rule"]["allowed"] or a["rule"]["budgetWei"] != BUDGETS[label] \
                or a["rule"]["maxTransactions"] != MAX_TX_PER_EPOCH:
            p.append(f"sender rule for {label} differs from the plan")
        if a["usage"]["spentWei"] != 0 or a["usage"]["transactions"] != 0:
            p.append(f"{label} already has usage in epoch {state['currentEpoch']}; "
                     "the exact-budget arithmetic in this plan no longer holds")
    if state["accounts"]["C"]["rule"]["allowed"]:
        p.append("C is allowlisted; the decline case would not prove anything")
    if state["currentEpoch"] != 1:
        p.append(f"current epoch is {state['currentEpoch']}, plan assumes 1")
    for label in "ABC":
        a = state["accounts"][label]
        if a["nonce"] != a["pendingNonce"]:
            p.append(f"{label} has pending transactions")
    if state["gasPriceWei"] > MAX_FEE:
        p.append("eth_gasPrice is above the signed 10 gwei; replan fees first")
    if state["baseFeePerGasWei"] and state["baseFeePerGasWei"] > MAX_FEE:
        p.append("base fee is above the signed 10 gwei; replan fees first")
    if for_broadcast:
        if not state["paused"]:
            p.append("policy is already unpaused; this plan starts from paused")
        if state["registryLockedWei"] < MIN_LOCKED_WEI:
            p.append(
                f"locked {state['registryLockedWei'] / WEI} PROS is below the "
                f"{MIN_LOCKED_WEI / WEI:.0f} PROS safety floor (water level "
                "about 400 PROS at the 20 gwei cap)"
            )
    return p


def cost_table(steps, state):
    rows = []
    for s in steps:
        upfront = s["gasLimit"] * s["maxFeePerGas"]
        rows.append({
            "id": s["id"], "sender": s["sender"], "kind": s["kind"],
            "gasLimit": s["gasLimit"], "maxFeePerGasWei": s["maxFeePerGas"],
            "upfrontWei": upfront, "valueWei": s["value"],
            "feePayer": s["feePayer"],
            "budgetWei": BUDGETS[s["sender"]] if s["kind"] == "sponsored" else None,
            "withinTxCostCap": upfront <= TX_COST_CAP if s["kind"] == "sponsored" else None,
        })
    sufficiency = {}
    for label in "ABC":
        balance = state["accounts"][label]["balanceWei"]
        sender_paid = [r for r in rows if r["sender"] == label and r["feePayer"] == "sender"]
        worst = sum(r["upfrontWei"] + r["valueWei"] for r in sender_paid)
        # Sequential admission under the harshest reading: every sender-paid
        # step burns its whole gas limit at its whole max fee, in order.
        running, admission_ok, detail = balance, True, []
        for s in steps:
            if s["sender"] != label:
                continue
            need = s["gasLimit"] * s["maxFeePerGas"] + s["value"]
            ok = running >= need
            detail.append({"id": s["id"], "balanceBeforeWei": running,
                           "upfrontNeededWei": need, "admissionOk": ok,
                           "feePayer": s["feePayer"]})
            admission_ok = admission_ok and ok
            if s["feePayer"] == "sender":
                running -= need
        sufficiency[label] = {
            "balanceWei": balance,
            "senderPaidWorstCaseWei": worst,
            "headroomWei": balance - worst,
            "coversSenderPaidWorstCase": balance >= worst,
            "sequentialAdmissionOk": admission_ok,
            "sequentialDetail": detail,
        }
    return rows, sufficiency



def dry_run(rpc, out_path):
    state = read_state(rpc)
    problems = preflight_problems(state, for_broadcast=False)
    broadcast_blockers = preflight_problems(state, for_broadcast=True)
    nonces = {k: state["accounts"][k]["nonce"] for k in "ABC"}
    steps = build_plan(nonces)
    rows, sufficiency = cost_table(steps, state)

    simulations = []
    for s in steps:
        entry = {"id": s["id"], "title": s["title"], "kind": s["kind"]}
        if s["kind"] == "admin":
            entry["estimateGas"] = estimate(rpc, {
                "from": ACCOUNTS["A"], "to": POLICY, "data": s["data"]})
            entry["note"] = ("Estimate is against live state. advanceEpoch "
                             "costs the same whenever it runs.")
        else:
            override = state_override(
                s["simEpoch"], {k: tuple(v) for k, v in s["simUsage"].items()})
            entry["livePreviewPaused"] = preview_call(rpc, s)
            entry["simulatedPreview"] = preview_call(rpc, s, override)
            entry["expectedReason"] = s["expectedReason"]
            entry["simulationMatches"] = (
                entry["simulatedPreview"].get("reason") == s["expectedReason"])
            willpay_data = encode_context(
                SEL["willPay"], ACCOUNTS[s["sender"]], s["nonce"], s["gasLimit"],
                s["maxFeePerGas"], s["to"], s["value"], s["data"])
            entry["willPayEstimateGas"] = estimate(
                rpc, {"from": ACCOUNTS[s["sender"]], "to": POLICY,
                      "data": willpay_data}, override)
            if s["data"] == SEL["ping"]:
                entry["targetEstimateGas"] = estimate(
                    rpc, {"from": ACCOUNTS[s["sender"]], "to": COUNTER,
                          "data": s["data"]})
        simulations.append(entry)

    # Exact budget and one wei more, preview only, at the L8 state.
    l8 = next(s for s in steps if s["id"] == "L8")
    override = state_override(1, {k: tuple(v) for k, v in l8["simUsage"].items()})
    remainder = BUDGETS["B"] - 55 * 10**14
    boundary = {
        "stateBefore": "B spent 0.0055 of 0.01, remainder 0.0045",
        "exactRealistic": preview_call(rpc, l8, override),
        "exactOneGasShape": preview_call(rpc, l8, override, gas_limit=1, max_fee=remainder),
        "plusOneWei": preview_call(rpc, l8, override, gas_limit=1, max_fee=remainder + 1),
        "whyPreviewOnly": (
            "One wei above the remainder cannot be expressed by a realistic "
            "gas limit and fee pair under the 20 gwei registry cap, and a "
            "1-gas envelope would be refused by the node before the policy "
            "ever saw it. The exact spend and the exhausted decline both "
            "run on chain as L8 and L9."
        ),
    }

    report = {
        "mode": "dry", "chainId": CHAIN_ID, "rpcUrl": RPC_URL,
        "checkedAtUnix": int(time.time()), "state": state,
        "preflightProblems": problems,
        "broadcastBlockersRightNow": broadcast_blockers,
        "minLockedWei": MIN_LOCKED_WEI,
        "plan": steps, "costTable": rows, "balanceSufficiency": sufficiency,
        "simulations": simulations, "budgetBoundaryPreview": boundary,
        "signerGate": signer_gate_status(),
        "transactionsSent": 0,
    }
    out_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def signer_gate_status():
    cmd = os.environ.get("QUOTAGUARD_SIGNER_CMD", "")
    return {
        "adapterConfigured": bool(cmd),
        "encoderModule": "the Pharos starter kit 0x53 encoder (Apache-2.0)",
        "note": (
            "The adapter reads one JSON request on stdin and prints only "
            "raw and hash. Sponsored steps go through the starter kit 0x53 "
            "encoder, imported as shipped; owner steps are ordinary type-2 "
            "transactions. Pack mode loads the one named account at signing "
            "time and refuses unless the derived address matches the "
            "expected address in the request. Dummy mode exists for offline "
            "tests only, never opens the pack file, and this runner never "
            "asks for it. The adapter stays outside this repository "
            "because it imports the organizer kit tree and reads the "
            "private address pack; its full contract is in README.md "
            "here, and QUOTAGUARD_SIGNER_CMD points at it. The lock "
            "floor and the typed confirmation still stand in front."
        ),
    }


def sign_with_adapter(step):
    cmd = os.environ.get("QUOTAGUARD_SIGNER_CMD", "")
    if not cmd:
        raise RuntimeError(
            "Signer adapter gate: QUOTAGUARD_SIGNER_CMD is not set. "
            "No transaction was signed or sent. See README.md.")
    if not PACK_PATH:
        raise RuntimeError(
            "Signer adapter gate: QUOTAGUARD_PACK_PATH is not set. "
            "No transaction was signed or sent. See README.md.")
    request = {
        "chainId": CHAIN_ID, "kind": step["kind"], "account": step["sender"],
        "expectedAddress": ACCOUNTS[step["sender"]],
        "packPath": PACK_PATH, "nonce": step["nonce"],
        "gasLimit": step["gasLimit"], "maxFeePerGasWei": str(step["maxFeePerGas"]),
        "maxPriorityFeePerGasWei": str(TIP), "to": step["to"],
        "valueWei": str(step["value"]), "data": step["data"],
        "payer": POLICY if step["kind"] == "sponsored" else None,
        "payerData": "0x",
    }
    proc = subprocess.run(cmd, shell=True, input=json.dumps(request),
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"signer adapter failed: {proc.stderr[:400]}")
    signed = json.loads(proc.stdout)
    if not signed.get("raw") or not signed.get("hash"):
        raise RuntimeError("signer adapter must return raw and hash")
    return signed


def usage_now(rpc, label):
    out = rpc.call("eth_call", [{
        "to": POLICY, "data": SEL["usageOf"] + addr_word(ACCOUNTS[label])}, "latest"])
    w = [int(x, 16) for x in words_of(out)]
    return {"epoch": w[0], "spentWei": w[1], "remainingWei": w[2], "transactions": w[3]}


def verify_receipt(rpc, step, tx_hash, before):
    """Fetch the receipt twice and check it against the plan, field by field."""
    receipt = rpc.call("eth_getTransactionReceipt", [tx_hash])
    again = rpc.call("eth_getTransactionReceipt", [tx_hash])
    tx = rpc.call("eth_getTransactionByHash", [tx_hash])
    checks = {}
    checks["receiptStable"] = receipt == again
    checks["status"] = int(receipt["status"], 16) == step["expectedStatus"]
    checks["from"] = receipt["from"].lower() == ACCOUNTS[step["sender"]].lower()
    checks["to"] = (receipt.get("to") or "").lower() == step["to"].lower()
    if step["kind"] == "sponsored":
        checks["type0x53"] = receipt.get("type") == "0x53" or (tx or {}).get("type") == "0x53"
        logs = [l for l in receipt.get("logs", [])
                if l["address"].lower() == POLICY.lower()
                and l["topics"] and l["topics"][0].lower() == QUOTA_RESERVED_TOPIC]
        checks["quotaReservedLog"] = bool(logs) == step["expectedApproved"]
        reserved = None
        if logs:
            w = [int(x, 16) for x in words_of(logs[0]["data"])]
            reserved = {"epoch": w[0], "upfrontCostWei": w[1],
                        "spentWei": w[2], "transactions": w[3]}
            checks["reservedUpfront"] = (
                w[1] == step["gasLimit"] * step["maxFeePerGas"])
    else:
        reserved = None
    after_balance = int(rpc.call("eth_getBalance", [ACCOUNTS[step["sender"]], "latest"]), 16)
    delta = after_balance - before["balanceWei"]
    if step["kind"] == "sponsored" and step["expectedApproved"]:
        checks["senderDeltaZero"] = delta == 0
    if step["feePayer"] == "sender":
        checks["senderPaidGas"] = delta < 0
    return {
        "hash": tx_hash, "receipt": receipt, "transaction": tx,
        "gasUsed": int(receipt["gasUsed"], 16),
        "effectiveGasPriceWei": int(receipt.get("effectiveGasPrice", "0x0"), 16),
        "senderBalanceBeforeWei": before["balanceWei"],
        "senderBalanceAfterWei": after_balance, "senderDeltaWei": delta,
        "usageBefore": before["usage"], "usageAfter": usage_now(rpc, step["sender"]),
        "quotaReserved": reserved, "checks": checks,
        "allChecksPassed": all(checks.values()),
    }


def broadcast(rpc, evidence_path):
    if evidence_path.exists():
        raise RuntimeError(
            f"{evidence_path} already exists. Inspect it first; a step with "
            "an unclear outcome must be resolved by hand, never resent.")
    state = read_state(rpc)
    problems = preflight_problems(state, for_broadcast=True)
    if problems:
        raise RuntimeError("Preflight refused the run:\n- " + "\n- ".join(problems))
    if not os.environ.get("QUOTAGUARD_SIGNER_CMD", ""):
        raise RuntimeError(
            "QUOTAGUARD_SIGNER_CMD is not set, so nothing can be signed. "
            "Arm it with 'node quotaguard_signer_adapter.mjs' first. "
            "Nothing was sent.")
    steps = build_plan({k: state["accounts"][k]["nonce"] for k in "ABC"})
    rows, sufficiency = cost_table(steps, state)
    for label, s in sufficiency.items():
        if not (s["coversSenderPaidWorstCase"] and s["sequentialAdmissionOk"]):
            raise RuntimeError(f"Balance check failed for {label}: {s}")
    print("Plan, in order:")
    for s in steps:
        print(f"  {s['id']} {s['sender']} gas {s['gasLimit']} "
              f"maxFee {s['maxFeePerGas'] / GWEI:.0f} gwei  {s['title']}")
    print(f"Locked: {state['registryLockedWei'] / WEI} PROS. "
          "One transaction at a time, stop on any surprise.")
    typed = input("Type BROADCAST QUOTAGUARD 688689 to continue: ").strip()
    if typed != "BROADCAST QUOTAGUARD 688689":
        raise RuntimeError("Confirmation did not match. Nothing was sent.")

    evidence = {"mode": "broadcast", "chainId": CHAIN_ID,
                "startedAtUnix": int(time.time()), "stateBefore": state,
                "costTable": rows, "steps": []}

    def save():
        evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")

    for step in steps:
        if step["kind"] == "sponsored":
            live = preview_call(rpc, step)
            if live.get("reason") != step["expectedReason"]:
                evidence["stopped"] = {"at": step["id"], "livePreview": live}
                save()
                raise RuntimeError(
                    f"{step['id']}: live preview {live} does not match "
                    f"{step['expectedReason']}. Stopped before sending.")
        before = {
            "balanceWei": int(rpc.call(
                "eth_getBalance", [ACCOUNTS[step["sender"]], "latest"]), 16),
            "usage": usage_now(rpc, step["sender"]),
            "counterCount": as_int(rpc.call(
                "eth_call", [{"to": COUNTER, "data": SEL["count"]}, "latest"])),
        }
        signed = sign_with_adapter(step)
        record = {"id": step["id"], "title": step["title"], "plan": step,
                  "before": before, "hash": signed["hash"], "status": "signed"}
        evidence["steps"].append(record)
        save()  # hash is on disk before the network ever sees the bytes
        sent = rpc.try_call("eth_sendRawTransaction", [signed["raw"]])
        if "error" in sent:
            record["status"] = "send-error"
            record["sendError"] = sent["error"]
            save()
            raise RuntimeError(
                f"{step['id']}: send returned {sent['error']}. The outcome "
                "may still be inclusion, so the run stops and this step is "
                "never resent automatically. Check the recorded hash.")
        record["status"] = "submitted"
        save()
        receipt = None
        deadline = time.time() + 180
        while time.time() < deadline:
            receipt = rpc.call("eth_getTransactionReceipt", [signed["hash"]])
            if receipt:
                break
            time.sleep(3)
        if not receipt:
            record["status"] = "unknown-timeout"
            save()
            raise RuntimeError(
                f"{step['id']}: no receipt in 180 seconds. Outcome unclear; "
                "stopped without resending. Check the recorded hash.")
        record["verification"] = verify_receipt(rpc, step, signed["hash"], before)
        record["status"] = "verified" if record["verification"]["allChecksPassed"] else "mismatch"
        save()
        if record["status"] != "verified":
            raise RuntimeError(
                f"{step['id']}: receipt checks failed "
                f"{record['verification']['checks']}. Stopped.")
        print(f"{step['id']} verified  {signed['hash']}")
    evidence["stateAfter"] = read_state(rpc)
    save()
    print(f"Evidence written to {evidence_path}")
    return evidence


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--broadcast", action="store_true",
                    help="send transactions; default is a read-only dry run")
    ap.add_argument("--out", default=None, help="output JSON path")
    args = ap.parse_args()
    if args.broadcast:
        rpc = Rpc(RPC_URL, allow_broadcast=True)
        out = Path(args.out) if args.out else HERE / "evidence-live.json"
        broadcast(rpc, out)
        return
    rpc = Rpc(RPC_URL, allow_broadcast=False)
    out = Path(args.out) if args.out else HERE / "dry-run-report.json"
    report = dry_run(rpc, out)
    s = report["state"]
    print(f"Dry run only. Transactions sent: 0. Report: {out}")
    print(f"Chain {s['chainId']} block {s['blockNumber']} paused {s['paused']} "
          f"epoch {s['currentEpoch']} locked {s['registryLockedWei'] / WEI} PROS "
          f"cap {s['registryCapWei'] / GWEI:.0f} gwei counter {s['counterCount']}")
    for label in "ABC":
        a = s["accounts"][label]
        print(f"  {label} {a['balanceWei'] / WEI:.15f} PHRS nonce {a['nonce']} "
              f"budget {a['rule']['budgetWei'] / WEI} spent {a['usage']['spentWei'] / WEI}")
    print("Preflight problems:", report["preflightProblems"] or "none")
    print("Broadcast blockers right now:")
    for b in report["broadcastBlockersRightNow"]:
        print("  -", b)
    for sim in report["simulations"]:
        if "simulatedPreview" in sim:
            print(f"  {sim['id']} simulated {sim['simulatedPreview'].get('reason')} "
                  f"expected {sim['expectedReason']} match {sim['simulationMatches']} "
                  f"willPayGas {sim['willPayEstimateGas']}")
        else:
            print(f"  {sim['id']} admin estimate {sim['estimateGas']}")
    print("Budget boundary:", json.dumps(
        {k: (v.get("reason") if isinstance(v, dict) else v)
         for k, v in report["budgetBoundaryPreview"].items()
         if k != "whyPreviewOnly"}))
    print("Signer adapter configured:", report["signerGate"]["adapterConfigured"])


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        sys.exit(1)
