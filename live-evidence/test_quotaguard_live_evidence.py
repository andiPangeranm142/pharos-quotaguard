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

# Source shape of the one send path: the send method is named once, sent
# from one place, never retried, and pack validation sits after preflight
# and before the confirmation prompt in a fresh broadcast.
source = (Path(__file__).resolve().parent / "quotaguard_live_evidence.py").read_text()
assert source.count('"eth_sendRawTransaction"') == 1
assert source.count("rpc.try_call(SEND_METHOD") == 1
assert "attempts = 1 if sending else 5" in source
assert source.index("Preflight refused the run") \
    < source.index("pack_addresses = validate_pack_with_adapter()") \
    < source.index('typed_confirmation("BROADCAST QUOTAGUARD 688689")')
assert "allow_broadcast=True" in source and "args.broadcast or args.resume" in source

# --- Safeguards: plan model, send retry ban, pack gate, dummy resume ---

# Exact model the receipt assertions and the resume point are checked with.
assert q.expected_model(steps, 0, 1)["paused"] is True
assert q.expected_model(steps, 1, 1)["paused"] is False
m8 = q.expected_model(steps, 9, 1)          # through L8
assert m8["usage"]["B"] == {"epoch": 1, "spentWei": 10 * 10**15,
                            "remainingWei": 0, "transactions": 3}
assert m8["usage"]["A"]["spentWei"] == 25 * 10**14 and m8["counterCount"] == 4
m10 = q.expected_model(steps, 11, 1)        # through L10, the epoch turn
assert m10["epoch"] == 2 and all(u["spentWei"] == 0 and u["transactions"] == 0
                                 for u in m10["usage"].values())
m_all = q.expected_model(steps, 12, 1)
assert m_all["counterCount"] == 5 and m_all["usage"]["B"]["spentWei"] == 25 * 10**14

# A send is never retried at the transport layer; reads still are.
import urllib.error
attempts = []
real_urlopen, real_sleep = q.urllib.request.urlopen, q.time.sleep
q.urllib.request.urlopen = lambda *a, **k: (attempts.append(1),
    (_ for _ in ()).throw(urllib.error.URLError("dummy transport failure")))[1]
q.time.sleep = lambda *_: None
try:
    sending_rpc = q.Rpc("https://example.invalid", allow_broadcast=True)
    try:
        sending_rpc.try_call(q.SEND_METHOD, ["0x00"])
        raise AssertionError("a failed send did not raise")
    except RuntimeError as exc:
        assert "no automatic retry" in str(exc)
    assert len(attempts) == 1, f"send tried {len(attempts)} times"
    attempts.clear()
    try:
        sending_rpc.call("eth_chainId")
        raise AssertionError("a failed read did not raise")
    except RuntimeError:
        pass
    assert len(attempts) == 5, f"read tried {len(attempts)} times"
    try:
        sending_rpc.batch([(q.SEND_METHOD, ["0x00"]), ("eth_chainId", [])])
        raise AssertionError("a send was batched with a read")
    except RuntimeError as exc:
        assert "never batched" in str(exc)
finally:
    q.urllib.request.urlopen, q.time.sleep = real_urlopen, real_sleep

# The runner re-checks the adapter answer: two of three is a refusal.
real_run_adapter = q.run_adapter
q.run_adapter = lambda request: {"validated": True, "addresses": {
    "A": q.ACCOUNTS["A"], "B": q.ACCOUNTS["B"],
    "C": "0x000000000000000000000000000000000000dEaD"}}
try:
    q.validate_pack_with_adapter()
    raise AssertionError("a wrong third pack address was accepted")
except RuntimeError as exc:
    assert "all three" in str(exc)
finally:
    q.run_adapter = real_run_adapter

# Resume end to end on a dummy chain. The fake answers the same RPC shape
# the runner reads, applies each planned step exactly once, and records
# every send, so a repeated step cannot hide. No network, no keys: the
# signer, pack validation, preview, and typed confirmation are dummies.
import builtins
import copy
import json as _json
import tempfile


class FakeChain:
    def __init__(self):
        self.steps = q.build_plan({"A": 17, "B": 3, "C": 6})
        self.done = 0
        self.balances = {"A": 4335072998788222, "B": 19933940999954941,
                         "C": 3874564999134685}
        self.nonces = {"A": 17, "B": 3, "C": 6}
        self.receipts, self.txs, self.befores, self.sends = {}, {}, {}, []

    def model(self):
        return q.expected_model(self.steps, self.done, 1)

    def hash_for(self, step):
        return "0x" + format(0xABC000 + int(step["id"][1:]), "064x")

    def snapshot(self, step):
        return {"balanceWei": self.balances[step["sender"]],
                "usage": self.model()["usage"][step["sender"]],
                "counterCount": self.model()["counterCount"]}

    def apply(self, step):
        assert step["id"] == self.steps[self.done]["id"], "dummy chain out of order"
        self.befores[step["id"]] = self.snapshot(step)
        approved = step["kind"] == "sponsored" and step["expectedApproved"]
        if not approved:  # owner calls and declines pay their own gas
            self.balances[step["sender"]] -= 39_000 * q.GWEI
        self.nonces[step["sender"]] += 1
        self.done += 1
        after = self.model()
        logs = []
        if approved:
            u = after["usage"][step["sender"]]
            logs = [{"address": q.POLICY, "topics": [q.QUOTA_RESERVED_TOPIC],
                     "data": "0x" + q.word(after["epoch"])
                     + q.word(step["gasLimit"] * step["maxFeePerGas"])
                     + q.word(u["spentWei"]) + q.word(u["transactions"])}]
        tx_type = "0x53" if step["kind"] == "sponsored" else "0x2"
        receipt = {"status": hex(step["expectedStatus"]),
                   "from": q.ACCOUNTS[step["sender"]], "to": step["to"],
                   "type": tx_type, "gasUsed": hex(39_000),
                   "effectiveGasPrice": hex(q.GWEI), "logs": logs,
                   "transactionHash": self.hash_for(step)}
        tx = {"hash": self.hash_for(step), "type": tx_type,
              "from": q.ACCOUNTS[step["sender"]], "to": step["to"]}
        if step["kind"] == "sponsored":
            receipt["payer"] = tx["payer"] = q.POLICY
        self.receipts[self.hash_for(step)] = receipt
        self.txs[self.hash_for(step)] = tx

    def state(self):
        model = self.model()
        def account(label):
            return {"address": q.ACCOUNTS[label],
                    "balanceWei": self.balances[label],
                    "nonce": self.nonces[label],
                    "pendingNonce": self.nonces[label],
                    "rule": {"allowed": label != "C",
                             "budgetWei": q.BUDGETS[label],
                             "maxTransactions": q.MAX_TX_PER_EPOCH},
                    "usage": model["usage"][label]}
        return {"chainId": q.CHAIN_ID, "blockNumber": 1,
                "owner": q.ACCOUNTS["A"].lower(),
                "registryCapWei": q.REGISTRY_CAP_EXPECTED,
                "withdrawal": {"amountWei": 0, "readyBlock": 0},
                "maxGasLimitPerTx": q.GAS_CAP,
                "maxUpfrontCostPerTxWei": q.TX_COST_CAP,
                "counterAllowed": True, "pingAllowed": True,
                "pingOrRevertAllowed": True,
                "currentEpoch": model["epoch"], "paused": model["paused"],
                "counterCount": model["counterCount"],
                "gasPriceWei": q.MAX_FEE, "baseFeePerGasWei": q.GWEI,
                "registryLockedWei": 410 * q.WEI,
                "accounts": {label: account(label) for label in "ABC"}}

    def call(self, method, params=None):
        if method == "eth_getTransactionReceipt":
            return copy.deepcopy(self.receipts.get(params[0]))
        if method == "eth_getTransactionByHash":
            return copy.deepcopy(self.txs.get(params[0]))
        if method == "eth_getBalance":
            label = next(k for k, v in q.ACCOUNTS.items()
                         if v.lower() == params[0].lower())
            return hex(self.balances[label])
        if method == "eth_call":
            data, model = params[0]["data"], self.model()
            if data.startswith(q.SEL["count"]):
                return "0x" + q.word(model["counterCount"])
            if data.startswith(q.SEL["paused"]):
                return "0x" + q.word(1 if model["paused"] else 0)
            if data.startswith(q.SEL["currentEpoch"]):
                return "0x" + q.word(model["epoch"])
            if data.startswith(q.SEL["usageOf"]):
                label = next(k for k, v in q.ACCOUNTS.items()
                             if v[2:].lower() == data[-40:].lower())
                u = model["usage"][label]
                return "0x" + "".join(q.word(u[k]) for k in
                                      ("epoch", "spentWei", "remainingWei",
                                       "transactions"))
        raise AssertionError(f"dummy chain got {method}")

    def try_call(self, method, params=None):
        assert method == q.SEND_METHOD
        step_id = params[0].removeprefix("dummy-raw-")
        self.sends.append(step_id)
        step = next(s for s in self.steps if s["id"] == step_id)
        self.apply(step)
        return {"result": self.hash_for(step)}


def dummy_evidence(chain, state_before, records):
    return {"mode": "broadcast", "chainId": q.CHAIN_ID,
            "stateBefore": state_before, "plan": chain.steps,
            "steps": records}


def dummy_record(chain, step, status):
    return {"id": step["id"], "title": step["title"], "plan": step,
            "before": chain.befores.get(step["id"]) or chain.snapshot(step),
            "hash": chain.hash_for(step), "status": status}


real = (q.read_state, q.preview_call, q.sign_with_adapter,
        q.validate_pack_with_adapter, builtins.input)
holder = {}
q.read_state = lambda rpc: rpc.state()
q.preview_call = lambda rpc, step, override=None, **k: {"reason": step["expectedReason"]}
q.sign_with_adapter = lambda step: {"raw": f"dummy-raw-{step['id']}",
                                    "hash": holder["chain"].hash_for(step)}
q.validate_pack_with_adapter = lambda: dict(q.ACCOUNTS)
builtins.input = lambda prompt="": ("RESUME QUOTAGUARD 688689" if "RESUME" in prompt
                                    else "BROADCAST QUOTAGUARD 688689")
try:
    with tempfile.TemporaryDirectory() as tmp:
        # 1. An unclear step that actually landed is verified from its
        # receipt and never resent; the rest of the plan completes.
        chain = holder["chain"] = FakeChain()
        state_before = chain.state()
        for s in chain.steps[:3]:
            chain.apply(s)
        path = Path(tmp) / "landed.json"
        path.write_text(_json.dumps(dummy_evidence(chain, state_before, [
            dummy_record(chain, chain.steps[0], "verified"),
            dummy_record(chain, chain.steps[1], "verified"),
            dummy_record(chain, chain.steps[2], "unknown-timeout")])))
        out = q.resume(chain, path)
        assert chain.sends == [f"L{i}" for i in range(3, 12)], chain.sends
        assert out["completedSteps"] == [f"L{i}" for i in range(12)]
        assert out["nextStep"] is None and out["stateAfter"]["counterCount"] == 5
        assert all(r["verification"]["allChecksPassed"]
                   for r in out["steps"] if "verification" in r)
        assert out["steps"][2]["status"] == "verified" and "recoveredAtUnix" in out["steps"][2]

        # 2. An unclear step with no receipt and no transaction needs the
        # explicit flag, then re-signs to the identical hash only.
        chain = holder["chain"] = FakeChain()
        state_before = chain.state()
        chain.apply(chain.steps[0])
        path = Path(tmp) / "lost.json"
        path.write_text(_json.dumps(dummy_evidence(chain, state_before, [
            dummy_record(chain, chain.steps[0], "verified"),
            dummy_record(chain, chain.steps[1], "unknown-transport")])))
        try:
            q.resume(chain, path)
            raise AssertionError("unclear step resumed without the flag")
        except RuntimeError as exc:
            assert "--allow-resign-unclear" in str(exc)
        assert chain.sends == []
        out = q.resume(chain, path, allow_resign=True)
        assert chain.sends == [f"L{i}" for i in range(1, 12)], chain.sends
        assert out["steps"][1]["hash"] == chain.hash_for(chain.steps[1])
        assert out["completedSteps"] == [f"L{i}" for i in range(12)]

        # 3. A mismatch is never resumed automatically.
        chain = holder["chain"] = FakeChain()
        state_before = chain.state()
        chain.apply(chain.steps[0])
        bad = dummy_record(chain, chain.steps[0], "mismatch")
        bad["verification"] = {"checks": {"status": False}}
        path = Path(tmp) / "mismatch.json"
        path.write_text(_json.dumps(dummy_evidence(chain, state_before, [bad])))
        try:
            q.resume(chain, path, allow_resign=True)
            raise AssertionError("a mismatch was resumed")
        except RuntimeError as exc:
            assert "never resumed automatically" in str(exc)
        assert chain.sends == []

        # 4. A chain that is not exactly at the recorded point refuses.
        chain = holder["chain"] = FakeChain()
        state_before = chain.state()
        chain.apply(chain.steps[0])
        chain.nonces["B"] += 1  # somebody else used the wallet
        path = Path(tmp) / "moved.json"
        path.write_text(_json.dumps(dummy_evidence(chain, state_before, [
            dummy_record(chain, chain.steps[0], "verified")])))
        try:
            q.resume(chain, path)
            raise AssertionError("a moved chain was resumed")
        except RuntimeError as exc:
            assert "B nonce" in str(exc)
        assert chain.sends == []

        # 5. A preview stop with no record resumes from that step.
        chain = holder["chain"] = FakeChain()
        state_before = chain.state()
        chain.apply(chain.steps[0])
        evidence = dummy_evidence(chain, state_before, [
            dummy_record(chain, chain.steps[0], "verified")])
        evidence["stopped"] = {"at": "L1", "livePreview": {"reason": "PAUSED"}}
        path = Path(tmp) / "stopped.json"
        path.write_text(_json.dumps(evidence))
        out = q.resume(chain, path)
        assert chain.sends == [f"L{i}" for i in range(1, 12)]
        assert out["completedSteps"] == [f"L{i}" for i in range(12)]
finally:
    (q.read_state, q.preview_call, q.sign_with_adapter,
     q.validate_pack_with_adapter, builtins.input) = real


print("offline checks passed:", len(steps),
      "steps, broadcast gates, pack gate, send retry ban, dummy resume 5 of 5")
