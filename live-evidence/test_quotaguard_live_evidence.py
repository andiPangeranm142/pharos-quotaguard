#!/usr/bin/env python3
"""Offline checks for the QuotaGuard live evidence plan. No network, no keys."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quotaguard_live_evidence as q

steps = q.build_plan({"A": 17, "B": 3, "C": 6})
by_id = {s["id"]: s for s in steps}

# Order and nonce sequence.
assert [s["id"] for s in steps] == [
    "L0", "L1", "L2", "L3", "L4", "L5", "L6", "L7", "L8", "L9", "L10", "L11"]
assert [(s["sender"], s["nonce"]) for s in steps] == [
    ("A", 17), ("B", 3), ("C", 6), ("A", 18), ("A", 19), ("B", 4),
    ("B", 5), ("B", 6), ("B", 7), ("B", 8), ("A", 20), ("B", 9)]

# Exact budget arithmetic for B: 0.0025 + 0.003 + 0.0045 = 0.01, no remainder.
approved_b_epoch1 = [by_id[i] for i in ("L1", "L6", "L8")]
assert sum(s["gasLimit"] * s["maxFeePerGas"] for s in approved_b_epoch1) == q.BUDGETS["B"]
assert by_id["L8"]["gasLimit"] * by_id["L8"]["maxFeePerGas"] == 45 * 10**14
assert by_id["L3"]["gasLimit"] * by_id["L3"]["maxFeePerGas"] == 25 * 10**14
assert by_id["L7"]["gasLimit"] == q.GAS_CAP + 1
for s in steps:
    if s["kind"] == "sponsored":
        assert s["gasLimit"] * s["maxFeePerGas"] <= q.TX_COST_CAP or s["id"] == "L7"
        assert s["maxFeePerGas"] <= q.REGISTRY_CAP_EXPECTED

# Context encoding shape: selector, one offset, then a whole number of words.
data = q.encode_context(q.SEL["preview"], q.ACCOUNTS["B"], 3, 250_000,
                        q.MAX_FEE, q.COUNTER, 0, q.SEL["ping"])
assert data.startswith("0xa48ae969")
assert (len(data) - 10) % 64 == 0
revert = q.encode_context(q.SEL["preview"], q.ACCOUNTS["A"], 18, 250_000,
                          q.MAX_FEE, q.COUNTER, 0, q.SEL["pingOrRevert"] + q.word(1))
assert (len(revert) - 10) % 64 == 0 and len(revert) == len(data) + 64

# State override clears only the pause slot and writes the planned usage.
ov = q.state_override(2, {"B": (1, q.BUDGETS["B"], 3)})[q.POLICY]["stateDiff"]
assert ov["0x" + q.word(1)] == "0x" + q.word(0)
assert ov["0x" + q.word(2)] == "0x" + q.word(2)
assert ov["0x" + q.word(q.USAGE_BASE_SLOT["B"] + 1)] == "0x" + q.word(q.BUDGETS["B"])

# Dry mode RPC whitelist refuses a send before any network traffic.
rpc = q.Rpc("https://example.invalid", allow_broadcast=False)
try:
    rpc.batch([("eth_sendRawTransaction", ["0x00"])])
    raise AssertionError("dry mode accepted a send")
except RuntimeError as exc:
    assert "not permitted" in str(exc)

# Cost table against the balances read on 11 Dec 2026.
state = {"accounts": {
    "A": {"balanceWei": 4335072998788222},
    "B": {"balanceWei": 19933940999954941},
    "C": {"balanceWei": 3874564999134685},
}}
rows, sufficiency = q.cost_table(steps, state)
assert sufficiency["A"]["senderPaidWorstCaseWei"] == 2400000000000001
assert sufficiency["B"]["senderPaidWorstCaseWei"] == 5400010000000000
assert sufficiency["C"]["senderPaidWorstCaseWei"] == 1200000000000000
assert all(v["coversSenderPaidWorstCase"] and v["sequentialAdmissionOk"]
           for v in sufficiency.values())
assert q.MIN_LOCKED_WEI == 402 * q.WEI

# Broadcast gates, offline. A chain state that is perfect except for the
# lock must still be refused, and only the full floor clears preflight.
def chain_state(locked_wei, paused=True):
    def account(label, allowed, budget):
        return {
            "address": q.ACCOUNTS[label], "balanceWei": 10**16,
            "nonce": 1, "pendingNonce": 1,
            "rule": {"allowed": allowed, "budgetWei": budget,
                     "maxTransactions": q.MAX_TX_PER_EPOCH},
            "usage": {"epoch": 1, "spentWei": 0, "remainingWei": budget,
                      "transactions": 0},
        }
    return {
        "chainId": q.CHAIN_ID, "owner": q.ACCOUNTS["A"].lower(),
        "registryCapWei": q.REGISTRY_CAP_EXPECTED,
        "withdrawal": {"amountWei": 0, "readyBlock": 0},
        "maxGasLimitPerTx": q.GAS_CAP, "maxUpfrontCostPerTxWei": q.TX_COST_CAP,
        "counterAllowed": True, "pingAllowed": True,
        "pingOrRevertAllowed": True, "currentEpoch": 1,
        "gasPriceWei": q.MAX_FEE, "baseFeePerGasWei": q.GWEI,
        "paused": paused, "registryLockedWei": locked_wei,
        "accounts": {"A": account("A", True, q.BUDGETS["A"]),
                     "B": account("B", True, q.BUDGETS["B"]),
                     "C": account("C", False, 0)},
    }


assert q.preflight_problems(chain_state(q.MIN_LOCKED_WEI), True) == []
for short in (0, 400 * q.WEI, q.MIN_LOCKED_WEI - 1):
    problems = q.preflight_problems(chain_state(short), True)
    assert len(problems) == 1 and "safety floor" in problems[0], problems
# The lock binds broadcast only; dry reading stays available at zero.
assert q.preflight_problems(chain_state(0), False) == []
# Already unpaused is refused too, so the plan can never run twice.
assert any("already unpaused" in p for p in
           q.preflight_problems(chain_state(q.MIN_LOCKED_WEI, paused=False), True))

# Signing without the arming variable refuses before any key source is
# touched. The adapter itself lives outside this repository (README.md).
import os
assert q.signer_gate_status()["adapterConfigured"] in (True, False)
saved = os.environ.pop("QUOTAGUARD_SIGNER_CMD", None)
try:
    q.sign_with_adapter(by_id["L1"])
    raise AssertionError("signing worked without QUOTAGUARD_SIGNER_CMD")
except RuntimeError as exc:
    assert "not set" in str(exc)
finally:
    if saved is not None:
        os.environ["QUOTAGUARD_SIGNER_CMD"] = saved

# Source shape of the one send path: eth_sendRawTransaction appears in the
# whitelist check and in broadcast only, after the typed confirmation.
source = (Path(__file__).resolve().parent / "quotaguard_live_evidence.py").read_text()
assert source.count('"eth_sendRawTransaction"') == 2
assert source.index("BROADCAST QUOTAGUARD 688689") < source.rindex('"eth_sendRawTransaction"')
assert source.index("Preflight refused the run") < source.index("BROADCAST QUOTAGUARD 688689")
assert "allow_broadcast=True" in source and "if args.broadcast:" in source

print("offline checks passed:", len(steps), "steps, broadcast gates hold")
