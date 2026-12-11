#!/usr/bin/env python3
"""The FairShare evidence plan against the real contract, on a local chain.

Anvil has no native type 0x53, so nothing here is a sponsored receipt and
none is claimed. What runs is the real compiled FairSharePolicy, Counter,
and registry mock, with real backend-signed EIP-712 vouchers, driven by
the real runner: its preflight, predictions, live preview check before
every step, hash-before-send state file, receipt verification, and resume.

The one piece of theatre is named and bounded. A dummy node stands where
the Pharos node would: for a sponsored envelope it calls willPay from the
sender exactly as the node builds it, executes the target only on an
approval, keeps the reservation when the target reverts, charges declines
to the sender, restores an approved sender's balance because the sponsor
paid, and reports the 0x53 type and payer Atlantic reports. Owner calls
are ordinary local transactions. Nonces are virtualized for the three
wallets, because one sponsored envelope is two local transactions here
and one transaction there. Every decision, reason, split, slot, and log
is the contract's own.

Scenarios: a lock of zero refused before anything is written or signed,
the dry run with every simulation exact, the full fifteen steps, an
unclear step that landed and is recovered from its receipt without a
resend, a mismatch refused, and an unclear step that never landed,
refused without the flag and then re-signed to the identical hash.

Local Anvil only, Anvil's unlocked accounts only, no Atlantic transaction,
no key anywhere. The dummy signer adapter encodes the request itself as
the raw bytes and never opens a pack file.
"""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fairshare_live_evidence as f

REPO = Path(__file__).resolve().parent.parent
checks = 0


def check(name, condition, detail=""):
    global checks
    if not condition:
        raise AssertionError(f"FAIL {name} {detail}")
    checks += 1
    print(f"PASS  {name}" + (f": {detail}" if detail else ""))


def selector(signature):
    return "0x" + f.keccak256(signature.encode())[:4].hex()


class Raw:
    def __init__(self, url):
        self.url = url
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        req = urllib.request.Request(
            self.url,
            data=json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                             "params": params or []}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            out = json.load(resp)
        if "error" in out:
            raise RuntimeError(f"{method} error: {out['error']}")
        return out["result"]

    def try_call(self, method, params=None):
        self.n += 1
        req = urllib.request.Request(
            self.url,
            data=json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                             "params": params or []}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)

    def send(self, tx):
        tx_hash = self.call("eth_sendTransaction", [tx])
        for _ in range(100):
            receipt = self.call("eth_getTransactionReceipt", [tx_hash])
            if receipt:
                return receipt
            time.sleep(0.05)
        raise RuntimeError(f"no local receipt for {tx_hash}")


def artifact(path):
    return json.loads((REPO / "out" / path).read_text())["bytecode"]["object"]


class Chain:
    def __init__(self, port):
        anvil = Path.home() / ".foundry" / "bin" / "anvil"
        self.child = subprocess.Popen(
            [str(anvil) if anvil.exists() else "anvil", "--port", str(port),
             "--chain-id", "688689", "--base-fee", "1000000000", "--silent"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.raw = Raw(f"http://127.0.0.1:{port}")
        for _ in range(100):
            try:
                self.raw.call("eth_blockNumber")
                break
            except Exception:
                time.sleep(0.1)
        accounts = self.raw.call("eth_accounts")
        self.accounts = {"A": accounts[0], "B": accounts[1], "C": accounts[2]}
        self.backend = accounts[3]
        self.deploy_all()

    def stop(self):
        self.child.terminate()

    def deploy(self, bytecode, args=""):
        receipt = self.raw.send({"from": self.accounts["A"],
                                 "data": bytecode + args, "gas": hex(6_000_000)})
        assert int(receipt["status"], 16) == 1, receipt
        return receipt["contractAddress"]

    def call_tx(self, sender, to, data, value=0):
        receipt = self.raw.send({"from": sender, "to": to, "data": data,
                                 "value": hex(value), "gas": hex(1_000_000)})
        assert int(receipt["status"], 16) == 1, (data, receipt)
        return receipt

    def deploy_all(self):
        a = self.accounts["A"]
        self.registry = self.deploy(artifact("QuotaPolicy.t.sol/MockSponsorRegistry.json"))
        self.policy = self.deploy(
            artifact("FairSharePolicy.sol/FairSharePolicy.json"),
            f.addr_word(self.registry) + f.word(688689) + f.word(f.GAS_CAP)
            + f.word(f.TX_COST_CAP))
        self.counter = self.deploy(artifact("Counter.sol/Counter.json"))
        self.call_tx(a, self.policy,
                     selector("setVaultMaxGasPrice(uint256)") + f.word(f.REGISTRY_CAP_EXPECTED))
        create = selector("createCampaign(address,uint256,uint256,uint256,uint256,uint256,uint256)")

        def campaign(floor, bucket, sender_share, senders, txs, buckets):
            self.call_tx(a, self.policy, create + f.addr_word(self.backend)
                         + "".join(f.word(x) for x in
                                   (floor, bucket, sender_share, senders, txs, buckets)))

        # A product-sized campaign beside the evidence one, as deployed.
        campaign(1_500_000_000_000_000, 1_000_000_000_000_000,
                 500_000_000_000_000, 100, 20, 8)
        e = f.EVIDENCE_CAMPAIGN
        campaign(e["floorWei"], e["surplusPerBucketWei"], e["surplusPerSenderWei"],
                 e["maxSenders"], e["maxTransactionsPerSender"], e["bucketCount"])

    def fund(self, wei):
        # From the backend wallet, through lockFor, the way an organizer
        # lock arrives: the pack wallets and their nonces stay untouched.
        self.call_tx(self.backend, self.registry,
                     selector("lockFor(address)") + f.addr_word(self.policy), value=wei)

    def voucher(self, spec):
        typed = {
            "types": {
                "EIP712Domain": [
                    {"name": "name", "type": "string"},
                    {"name": "version", "type": "string"},
                    {"name": "chainId", "type": "uint256"},
                    {"name": "verifyingContract", "type": "address"}],
                "BudgetVoucher": [
                    {"name": "campaignId", "type": "uint256"},
                    {"name": "sender", "type": "address"},
                    {"name": "target", "type": "address"},
                    {"name": "selector", "type": "bytes4"},
                    {"name": "epoch", "type": "uint256"},
                    {"name": "generation", "type": "uint256"},
                    {"name": "voucherId", "type": "uint256"},
                    {"name": "maxGasLimit", "type": "uint256"},
                    {"name": "maxFeePerGas", "type": "uint256"}]},
            "primaryType": "BudgetVoucher",
            "domain": {"name": "QuotaGuard FairShare", "version": "fairshare",
                       "chainId": 688689, "verifyingContract": self.policy},
            "message": spec,
        }
        sig = self.raw.call("eth_signTypedData_v4",
                            [self.backend, json.dumps(typed)])[2:]
        words = [f.word(spec["campaignId"]), f.addr_word(spec["sender"]),
                 f.addr_word(spec["target"]), spec["selector"][2:].ljust(64, "0"),
                 f.word(spec["epoch"]), f.word(spec["generation"]),
                 f.word(spec["voucherId"]), f.word(spec["maxGasLimit"]),
                 f.word(spec["maxFeePerGas"]),
                 sig[0:64], sig[64:128], f.word(int(sig[128:130], 16))]
        return "0x" + "".join(words)

    def config(self):
        specs = f.voucher_specs(self.accounts, self.counter, 2)
        return {
            "fairShare": {"address": self.policy, "evidenceCampaignId": 2,
                          "campaignCount": 2, "campaignSigner": self.backend},
            "registry": self.registry, "counter": self.counter,
            "accounts": self.accounts, "rpcUrl": self.raw.url,
            "vouchers": {name: self.voucher(spec) for name, spec in specs.items()},
        }


class DummyNode:
    """The Pharos node's part, and only that part. See the module note."""

    def __init__(self, chain, fault=None):
        self.chain = chain
        self.raw = chain.raw
        self.nonces = {label: int(self.raw.call(
            "eth_getTransactionCount", [addr, "latest"]), 16)
            for label, addr in chain.accounts.items()}
        self.receipts = {}
        self.txs = {}
        self.sends = []
        self.fault = fault          # {"send": n, "mode": "landed"|"lost"}

    def batch(self, calls):
        return [self._one(method, params) for method, params in calls]

    def call(self, method, params=None):
        out = self._one(method, params or [])
        if "error" in out:
            raise RuntimeError(f"{method} error: {out['error']}")
        return out["result"]

    def try_call(self, method, params=None):
        return self._one(method, params or [])

    def _one(self, method, params):
        if method == f.SEND_METHOD:
            return {"result": self._send(params[0])}
        if method == "eth_getTransactionCount":
            for label, addr in self.chain.accounts.items():
                if addr.lower() == params[0].lower():
                    return {"result": hex(self.nonces[label])}
        if method == "eth_getTransactionReceipt" and params[0] in self.receipts:
            return {"result": copy.deepcopy(self.receipts[params[0]])}
        if method == "eth_getTransactionByHash" and params[0] in self.txs:
            return {"result": copy.deepcopy(self.txs[params[0]])}
        if method in ("eth_getTransactionReceipt", "eth_getTransactionByHash"):
            return {"result": None}
        return self.raw.try_call(method, params)

    def _send(self, raw_hex):
        number = len(self.sends) + 1
        fault = self.fault if self.fault and self.fault["send"] == number else None
        if fault and fault["mode"] == "lost":
            self.fault = None
            self.sends.append({"number": number, "applied": False})
            raise RuntimeError("dummy transport failure, nothing applied")
        tx_hash = self._apply(raw_hex)
        self.sends.append({"number": number, "applied": True, "hash": tx_hash})
        if fault and fault["mode"] == "landed":
            self.fault = None
            raise RuntimeError("dummy transport failure after inclusion")
        return tx_hash

    def _apply(self, raw_hex):
        chain, raw = self.chain, self.raw
        request = json.loads(bytes.fromhex(raw_hex[2:]))
        tx_hash = "0x" + hashlib.sha256(bytes.fromhex(raw_hex[2:])).hexdigest()
        label, sender = request["account"], chain.accounts[request["account"]]
        assert request["nonce"] == self.nonces[label], (request, self.nonces)
        before_balance = int(raw.call("eth_getBalance", [sender, "latest"]), 16)
        payer = None
        if request["kind"] == "admin":
            receipt = raw.send({"from": sender, "to": request["to"],
                                "data": request["data"], "gas": hex(500_000)})
            status, logs = int(receipt["status"], 16), receipt["logs"]
            gas_used, tx_type = int(receipt["gasUsed"], 16), "0x2"
        else:
            payer = chain.policy
            context = f.encode_context(
                f.SEL["willPay"], sender, request["nonce"], request["gasLimit"],
                int(request["maxFeePerGasWei"]), request["to"],
                int(request["valueWei"]), request["data"], request["payerData"])
            approved = bool(f.as_int(raw.call("eth_call", [
                {"from": sender, "to": chain.policy, "data": context}, "latest"])))
            decision = raw.send({"from": sender, "to": chain.policy,
                                 "data": context, "gas": hex(500_000)})
            logs, gas_used = list(decision["logs"]), int(decision["gasUsed"], 16)
            if approved:
                target = raw.send({"from": sender, "to": request["to"],
                                   "data": request["data"], "gas": hex(500_000)})
                status = int(target["status"], 16)
                logs += target["logs"]
                gas_used += int(target["gasUsed"], 16)
                # The sponsor paid. Locally the sender fronted two ordinary
                # transactions, so the dummy node puts the balance back to
                # the wei, which is the delta the runner asserts live.
                raw.call("anvil_setBalance", [sender, hex(before_balance)])
            else:
                status = 0      # an included decline, sender-paid
            tx_type = "0x53"
        self.nonces[label] += 1
        receipt = {
            "transactionHash": tx_hash, "from": sender, "to": request["to"],
            "status": hex(status), "type": tx_type, "logs": logs,
            "gasUsed": hex(gas_used), "effectiveGasPrice": hex(10**9),
            "blockNumber": raw.call("eth_blockNumber"), "contractAddress": None,
        }
        tx = {"hash": tx_hash, "from": sender, "to": request["to"],
              "type": tx_type, "nonce": hex(request["nonce"]),
              "gas": hex(request["gasLimit"]), "input": request["data"]}
        if payer:
            receipt["payer"] = payer
            tx["payer"] = payer
            tx["payerData"] = request["payerData"]
        self.receipts[tx_hash] = receipt
        self.txs[tx_hash] = tx
        return tx_hash


def arm_dummy_adapter(tmp):
    adapter = Path(tmp) / "dummy_adapter.py"
    adapter.write_text(
        "import hashlib, json, sys\n"
        "request = json.load(sys.stdin)\n"
        "if request.get('kind') == 'validatePack':\n"
        "    print(json.dumps({'validated': True,\n"
        "                      'addresses': request['expectedAddresses']}))\n"
        "else:\n"
        "    raw = json.dumps(request, sort_keys=True).encode()\n"
        "    print(json.dumps({'raw': '0x' + raw.hex(),\n"
        "                      'hash': '0x' + hashlib.sha256(raw).hexdigest()}))\n")
    os.environ["QUOTAGUARD_SIGNER_CMD"] = f"{sys.executable} {adapter}"
    f.PACK_PATH = str(Path(tmp) / "pack-never-opened.json")
    f.typed_confirmation = lambda phrase: print(f"(dummy confirmation: {phrase})")


def main():
    if not (REPO / "out" / "FairSharePolicy.sol" / "FairSharePolicy.json").exists():
        subprocess.run(["forge", "build"], cwd=REPO, check=True,
                       env=dict(os.environ, PATH=f"{Path.home()}/.foundry/bin:{os.environ['PATH']}"))
    tmp = tempfile.mkdtemp(prefix="fairshare-dummy-")
    arm_dummy_adapter(tmp)
    chains = []
    try:
        # --- lock zero, dry, then the whole run -------------------------
        chain = Chain(18811)
        chains.append(chain)
        f.apply_config(chain.config(), source="dummy chain 18811")
        node = DummyNode(chain)
        evidence = Path(tmp) / "evidence.json"
        predictions = Path(tmp) / "predictions.json"
        try:
            f.broadcast(node, evidence, predictions)
            raise AssertionError("broadcast ran at lock zero")
        except RuntimeError as exc:
            check("lock zero refused at preflight", "safety floor" in str(exc),
                  str(exc).splitlines()[-1].strip())
        check("nothing written, signed, or sent at lock zero",
              not evidence.exists() and not predictions.exists() and node.sends == [])

        chain.fund(41 * f.WEI)
        report = f.dry_run(node, Path(tmp) / "dry.json")
        sponsored = [s for s in report["simulations"] if "simulatedPreview" in s]
        check("dry: no preflight problems, no broadcast blockers",
              report["preflightProblems"] == [] and report["broadcastBlockersRightNow"] == [])
        check("dry: live preview honestly PAUSED for all twelve",
              all(s["livePreview"]["reason"] == "PAUSED" for s in sponsored))
        check("dry: every simulation equals its prediction field by field",
              len(sponsored) == 12 and all(s["simulationMatchesExactly"] for s in sponsored),
              ", ".join(f"{s['id']} {s['simulatedPreview']['reason']}" for s in sponsored))
        gas = {s["id"]: s["willPayEstimateGas"].get("gas") for s in sponsored}
        admin_gas = {s["id"]: s["estimateGas"].get("gas")
                     for s in report["simulations"] if "estimateGas" in s}
        check("dry: willPay estimates inside the envelope",
              all(g and g < f.ENVELOPE_GAS for g in gas.values()), str(gas))
        check("dry: owner estimates inside the admin limit",
              all(g and g < f.ADMIN_GAS for g in admin_gas.values()), str(admin_gas))
        check("dry: zero transactions", report["transactionsSent"] == 0 and node.sends == [])

        done = f.broadcast(node, evidence, predictions)
        check("full run: fifteen steps verified, fifteen sends, no repeats",
              done["completedSteps"] == [f"F{i}" for i in range(15)]
              and len(node.sends) == 15
              and len({s["hash"] for s in node.sends}) == 15)
        check("predictions were on disk before the run and still match",
              json.loads(predictions.read_text()) == done["predictions"])
        by_id = {r["id"]: r for r in done["steps"]}
        for step_id, reason in [("F4", "SURPLUS_SENDER_CAP"), ("F6", "SURPLUS_SENDER_CAP"),
                                ("F8", "CAMPAIGN_FULL"), ("F11", "VOUCHER_REVOKED"),
                                ("F13", "VOUCHER_EPOCH_STALE")]:
            v = by_id[step_id]["verification"]
            check(f"{step_id} declined {reason}, sender-paid, no reservation",
                  v["previewBefore"]["reason"] == reason and v["senderDeltaWei"] < 0
                  and v["budgetReserved"] is None and v["allChecksPassed"])
        v3 = by_id["F3"]["verification"]["budgetReserved"]
        check("F3 straddle log split exact",
              (v3["fromFloorWei"], v3["fromSurplusWei"])
              == (300_000_000_000_000, 150_000_000_000_000), str(v3))
        v9 = by_id["F9"]["verification"]
        check("F9 revert kept its reservation",
              v9["budgetReserved"]["fromSurplusWei"] == 300_000_000_000_000
              and v9["senderDeltaWei"] == 0
              and v9["after"]["counterCount"] == v9["before"]["counterCount"])
        check("approved sender deltas are exactly zero",
              all(by_id[i]["verification"]["senderDeltaWei"] == 0
                  for i in ("F1", "F2", "F3", "F5", "F7", "F9", "F14")))
        final = done["stateAfter"]
        check("left usable in epoch 2",
              not final["paused"] and final["campaign"]["epoch"] == 2
              and final["campaign"]["enrolled"] == 1 and final["counterCount"] == 6
              and final["accounts"]["B"]["usage"]["floorSpentWei"] == 300_000_000_000_000,
              f"counter {final['counterCount']}, locked {final['registryLockedWei']}")
        check("a completed run resumes to nothing to send",
              f.resume(node, evidence)["completedSteps"] == done["completedSteps"]
              and len(node.sends) == 15)

        # --- unclear, but it landed -------------------------------------
        chain = Chain(18812)
        chains.append(chain)
        chain.fund(41 * f.WEI)
        f.apply_config(chain.config(), source="dummy chain 18812")
        node = DummyNode(chain, fault={"send": 6, "mode": "landed"})   # F5
        evidence = Path(tmp) / "landed.json"
        try:
            f.broadcast(node, evidence, Path(tmp) / "landed-predictions.json")
            raise AssertionError("landed fault did not stop the run")
        except RuntimeError as exc:
            check("unclear F5 stopped the run without a resend",
                  "F5" in str(exc) and len(node.sends) == 6)
        record = json.loads(evidence.read_text())["steps"][-1]
        check("hash and before-state were on disk",
              record["status"] == "unknown-transport" and bool(record["hash"]))
        mismatch = Path(tmp) / "mismatch.json"
        doc = json.loads(evidence.read_text())
        doc["steps"][-1]["status"] = "mismatch"
        mismatch.write_text(json.dumps(doc))
        try:
            f.resume(node, mismatch)
            raise AssertionError("mismatch resumed")
        except RuntimeError as exc:
            check("a mismatch is never resumed automatically",
                  "never resumed automatically" in str(exc))
        done = f.resume(node, evidence)
        check("landed F5 recovered from its receipt, run completed",
              done["completedSteps"] == [f"F{i}" for i in range(15)]
              and len(node.sends) == 15
              and len({s["hash"] for s in node.sends}) == 15,
              f"{len(node.sends)} sends for fifteen steps")

        # --- unclear, and it never landed --------------------------------
        chain = Chain(18813)
        chains.append(chain)
        chain.fund(41 * f.WEI)
        f.apply_config(chain.config(), source="dummy chain 18813")
        node = DummyNode(chain, fault={"send": 10, "mode": "lost"})    # F9
        evidence = Path(tmp) / "lost.json"
        try:
            f.broadcast(node, evidence, Path(tmp) / "lost-predictions.json")
            raise AssertionError("lost fault did not stop the run")
        except RuntimeError as exc:
            check("lost F9 stopped the run", "F9" in str(exc))
        recorded_hash = json.loads(evidence.read_text())["steps"][-1]["hash"]
        try:
            f.resume(node, evidence)
            raise AssertionError("lost step re-signed without the flag")
        except RuntimeError as exc:
            check("re-signing refused without the explicit flag",
                  "--allow-resign-unclear" in str(exc))
        done = f.resume(node, evidence, allow_resign=True)
        f9 = next(r for r in done["steps"] if r["id"] == "F9")
        check("lost F9 re-signed to the identical hash, run completed",
              f9["hash"] == recorded_hash
              and done["completedSteps"] == [f"F{i}" for i in range(15)]
              and sum(1 for s in node.sends if s["applied"]) == 15)
    finally:
        for chain in chains:
            chain.stop()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nFairShare dummy chain checks: {checks} passed, 0 failed. "
          "Real contract, real vouchers, local Anvil only, no 0x53 receipt claimed.")


if __name__ == "__main__":
    main()
