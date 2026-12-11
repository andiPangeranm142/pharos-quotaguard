#!/usr/bin/env python3
"""Offline checks for the FairShare live evidence plan. No network, no keys.

The dummy chain test beside this file runs the same plan against the real
compiled contract; this file pins the arithmetic, the encoding, the gates,
and the shape of the one send path so a quiet edit cannot move a boundary.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fairshare_live_evidence as f

checks = 0


def check(name, condition):
    global checks
    if not condition:
        raise AssertionError(f"FAIL {name}")
    checks += 1
    print(f"PASS  {name}")


# Keccak-256 against published vectors and a selector the contract uses.
check("keccak empty", f.keccak256(b"").hex()
      == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
check("keccak abc", f.keccak256(b"abc").hex()
      == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")
check("keccak ping selector", f.keccak256(b"ping()")[:4].hex() == "5c36b186")
check("keccak willPay selector", f.keccak256(
    b"willPay((uint256,address,uint64,uint64,uint256,uint256,"
    b"(address,uint256,bytes)[],bytes))")[:4].hex() == "1e0cf379")

# A configuration with well-formed, unsigned voucher shapes. Signature
# validity is the contract's job and is proven on the dummy chain; here
# the fields, padding, and canonical shape are what get exercised.
POLICY = "0x1111111111111111111111111111111111111111"
SIGNER = "0x2222222222222222222222222222222222222222"


def payer_data(spec, s=2, v=27):
    words = [
        f.word(spec["campaignId"]), f.addr_word(spec["sender"]),
        f.addr_word(spec["target"]), spec["selector"][2:].ljust(64, "0"),
        f.word(spec["epoch"]), f.word(spec["generation"]),
        f.word(spec["voucherId"]), f.word(spec["maxGasLimit"]),
        f.word(spec["maxFeePerGas"]), f.word(1), f.word(s), f.word(v),
    ]
    return "0x" + "".join(words)


specs = f.voucher_specs(f.DEFAULT_ACCOUNTS, f.DEFAULT_COUNTER, 2)
config = {
    "fairShare": {"address": POLICY, "evidenceCampaignId": 2,
                  "campaignCount": 2, "campaignSigner": SIGNER},
    "vouchers": {name: payer_data(spec) for name, spec in specs.items()},
}
f.apply_config(json.loads(json.dumps(config)), source="offline test")
check("config defaults are the live registry, Counter, and pack",
      f.cfg()["registry"] == f.DEFAULT_REGISTRY
      and f.cfg()["counter"] == f.DEFAULT_COUNTER
      and f.cfg()["accounts"] == f.DEFAULT_ACCOUNTS)

# Wrong vouchers are refused before any RPC call exists to make.
for name, mutate in [
        ("high-s twin", lambda c: c["vouchers"].update(
            {"A-ping-epoch1": payer_data(specs["A-ping-epoch1"],
                                         s=f.SECP256K1_HALF_ORDER + 1)})),
        ("wrong sender", lambda c: c["vouchers"].update(
            {"C-ping-epoch1": payer_data(specs["B-ping-epoch1"])})),
        ("missing voucher", lambda c: c["vouchers"].pop("B-ping-epoch2")),
        ("short payerData", lambda c: c["vouchers"].update({"A-ping-epoch1": "0x1234"})),
        ("no policy address", lambda c: c["fairShare"].update({"address": None}))]:
    bad = json.loads(json.dumps(config))
    mutate(bad)
    try:
        f.apply_config(bad)
        raise AssertionError(f"config accepted {name}")
    except RuntimeError:
        pass
    f.apply_config(json.loads(json.dumps(config)), source="offline test")
    check(f"config refuses {name}", True)

steps = f.build_plan({"A": 30, "B": 3, "C": 6})
by_id = {s["id"]: s for s in steps}
check("fifteen steps in order",
      [s["id"] for s in steps] == [f"F{i}" for i in range(15)])
check("nonce sequence", [(s["sender"], s["nonce"]) for s in steps] == [
    ("A", 30), ("A", 31), ("B", 3), ("A", 32), ("A", 33), ("A", 34),
    ("A", 35), ("B", 4), ("C", 6), ("B", 5), ("A", 36), ("A", 37),
    ("A", 38), ("B", 6), ("B", 7)])

# The boundary arithmetic, to the wei.
R = 300_000_000_000_000
check("ordinary reservation", f.RESERVATION == R == 250_000 * 1_200_000_000)
check("floor is two reservations", f.EVIDENCE_CAMPAIGN["floorWei"] == 2 * R)
check("bucket is exactly twice one sender share",
      f.EVIDENCE_CAMPAIGN["surplusPerBucketWei"]
      == 2 * f.EVIDENCE_CAMPAIGN["surplusPerSenderWei"] == 900_000_000_000_000)
check("straddle reservation", by_id["F3"]["gasLimit"] * by_id["F3"]["maxFeePerGas"]
      == 450_000_000_000_000)
check("smallest step above the remainder is gasLimit wei",
      by_id["F4"]["gasLimit"] * by_id["F4"]["maxFeePerGas"] == R + 250_000
      and by_id["F4"]["maxFeePerGas"] == 1_200_000_001)
check("every sponsored envelope inside both caps", all(
    s["gasLimit"] * s["maxFeePerGas"] <= f.TX_COST_CAP
    and s["maxFeePerGas"] <= f.REGISTRY_CAP_EXPECTED
    and s["gasLimit"] <= f.GAS_CAP
    for s in steps if s["kind"] == "sponsored"))
check("lock floor is 40.2 over a 40 water level",
      f.MIN_LOCKED_WEI == 402 * 10**17 and f.WATER_LEVEL_WEI == 40 * f.WEI
      and f.REGISTRY_CAP_EXPECTED == 2 * f.GWEI)

# The model at the points the proof turns on.
m = lambda n: f.expected_model(steps, n, 1)
check("start: paused, epoch 1, nobody enrolled, bucket whole",
      m(0)["paused"] and m(0)["enrolled"] == 0
      and m(0)["usage"]["A"]["surplusBucketRemainingWei"] == 900_000_000_000_000)
after_f3 = m(4)
check("after straddle: A floor spent, 150e12 surplus, bucket 750e12 left",
      after_f3["usage"]["A"]["floorSpentWei"] == 2 * R
      and after_f3["usage"]["A"]["surplusSpentWei"] == 150_000_000_000_000
      and after_f3["usage"]["A"]["surplusBucketRemainingWei"] == 750_000_000_000_000)
check("the declined F4 writes nothing", m(5)["usage"] == after_f3["usage"]
      and m(5)["counterCount"] == after_f3["counterCount"])
after_f5 = m(6)
check("after exact remainder: A spent to the wei, half the bucket standing",
      after_f5["usage"]["A"]["floorRemainingWei"] == 0
      and after_f5["usage"]["A"]["surplusSpentWei"] == 450_000_000_000_000
      and after_f5["usage"]["A"]["surplusBucketRemainingWei"] == 450_000_000_000_000
      and after_f5["usage"]["A"]["transactions"] == 3)
check("B floor untouched by everything A did",
      m(7)["usage"]["B"]["floorRemainingWei"] == R)
check("after F7 B floor exact, bucket still half",
      m(8)["usage"]["B"]["floorSpentWei"] == 2 * R
      and m(8)["usage"]["B"]["surplusBucketRemainingWei"] == 450_000_000_000_000)
check("C never enrolled, full campaign wrote nothing",
      not m(9)["usage"]["C"]["enrolled"] and m(9)["enrolled"] == 2)
check("revert consumed B surplus and moved no Counter",
      m(10)["usage"]["B"]["surplusSpentWei"] == R
      and m(10)["counterCount"] == m(9)["counterCount"] == 6)
check("revocation flag turns at F10 only",
      not m(10)["aVoucherRevoked"] and m(11)["aVoucherRevoked"])
epoch2 = m(13)
check("epoch 2 views read zero while stored slots hold epoch 1",
      epoch2["epoch"] == 2 and epoch2["enrolled"] == 0
      and epoch2["usage"]["B"]["floorSpentWei"] == 0
      and epoch2["storedUsage"]["B"]["epoch"] == 1
      and epoch2["storedUsage"]["B"]["floorSpentWei"] == 2 * R
      and epoch2["storedBucket"] == {"epoch": 1, "spentWei": 750_000_000_000_000})
final = m(15)
check("left usable: B enrolled in epoch 2, Counter rose by exactly six",
      final["usage"]["B"]["enrolled"]
      and final["usage"]["B"]["floorSpentWei"] == R
      and final["counterCount"] == 7 and not final["paused"])

# Preview predictions mirror where the contract stops, zeros included.
p4 = f.expected_preview(by_id["F4"], m(4))
check("F4 preview: whole refused split named",
      p4["reason"] == "SURPLUS_SENDER_CAP" and p4["upfrontCostWei"] == R + 250_000
      and p4["fromFloorWei"] == 0 and p4["fromSurplusWei"] == R + 250_000
      and p4["surplusSenderRemainingWei"] == R and p4["transactions"] == 2)
p8 = f.expected_preview(by_id["F8"], m(8))
check("F8 preview: usage read, cost never reached",
      p8["reason"] == "CAMPAIGN_FULL" and p8["upfrontCostWei"] == 0
      and p8["floorRemainingWei"] == 2 * R and not p8["enrolled"])
for step_id, at, reason in (("F11", 11, "VOUCHER_REVOKED"),
                            ("F13", 13, "VOUCHER_EPOCH_STALE")):
    p = f.expected_preview(by_id[step_id], m(at))
    check(f"{step_id} preview: refused before usage, zeros",
          p["reason"] == reason and p["upfrontCostWei"] == 0
          and p["floorRemainingWei"] == 0 and p["transactions"] == 0)
p3 = f.expected_preview(by_id["F3"], m(3))
check("F3 preview split is 300e12 floor plus 150e12 surplus",
      (p3["fromFloorWei"], p3["fromSurplusWei"]) == (R, 150_000_000_000_000))

# Context encoding carries the 384 voucher bytes whole.
data = f.encode_context(f.SEL["preview"], f.DEFAULT_ACCOUNTS["A"], 31, 250_000,
                        f.BASE_FEE_SIGNED, f.DEFAULT_COUNTER, 0, f.SEL["ping"],
                        by_id["F1"]["payerData"])
check("context selector and word shape",
      data.startswith("0xa48ae969") and (len(data) - 10) % 64 == 0)
check("voucher bytes ride at the end, untouched",
      data.endswith(by_id["F1"]["payerData"][2:])
      and f.word(384) in data)

# Storage slots are distinct and the packing round-trips by hand.
ov = f.state_override(m(10))[POLICY]["stateDiff"]
check("override writes pause, campaign, three usage pairs, bucket, flag",
      len(ov) == 1 + 3 + 6 + 1 + 1)
slot = f.usage_base(2, f.DEFAULT_ACCOUNTS["B"])
packed = int(ov["0x" + f.word(slot)], 16)
check("usage packing: epoch, count, floor in one slot",
      packed & (2**64 - 1) == 1 and (packed >> 64) & (2**64 - 1) == 3
      and packed >> 128 == 2 * R)

# Dry mode refuses a send before any network traffic.
rpc = f.Rpc("https://example.invalid", allow_broadcast=False)
try:
    rpc.batch([(f.SEND_METHOD, ["0x00"])])
    raise AssertionError("dry mode accepted a send")
except RuntimeError as exc:
    check("dry whitelist refuses a send", "not permitted" in str(exc))
try:
    f.Rpc("https://example.invalid", allow_broadcast=True).batch(
        [(f.SEND_METHOD, ["0x00"]), ("eth_chainId", [])])
    raise AssertionError("a send was batched")
except RuntimeError as exc:
    check("a send is never batched", "never batched" in str(exc))

# Balances under the harshest reading, at the projected post-deployment
# pack: A after paying the whole deployment at a full 2 gwei worst case
# (0.002231810998788222), B after funding A, C untouched. Real settlement
# at a 1 gwei base fee leaves roughly twice that in A.
state = {"accounts": {
    "A": {"balanceWei": 2_231_810_998_788_222},
    "B": {"balanceWei": 14_391_940_999_954_941},
    "C": {"balanceWei": 3_874_564_999_134_685},
}}
rows, sufficiency = f.cost_table(steps, state)
check("A sender-paid worst case: three owner calls, three declines",
      sufficiency["A"]["senderPaidWorstCaseWei"]
      == 3 * 100_000 * 2 * f.GWEI + 2 * R + (R + 250_000))
check("B and C sender-paid worst cases",
      sufficiency["B"]["senderPaidWorstCaseWei"] == R
      and sufficiency["C"]["senderPaidWorstCaseWei"] == R)
check("projected pack covers the harshest reading, in order",
      all(v["coversSenderPaidWorstCase"] and v["sequentialAdmissionOk"]
          for v in sufficiency.values()))


def chain_state(locked, paused=True, base_fee=f.GWEI, cap=f.REGISTRY_CAP_EXPECTED):
    def account(label):
        return {"address": f.DEFAULT_ACCOUNTS[label], "balanceWei": 10**16,
                "nonce": 1, "pendingNonce": 1,
                "usage": {"epoch": 1, "enrolled": False, "floorSpentWei": 0,
                          "floorRemainingWei": 2 * R, "surplusSpentWei": 0,
                          "transactions": 0, "bucket": 0,
                          "surplusBucketRemainingWei": 900_000_000_000_000}}
    return {
        "chainId": f.CHAIN_ID, "expectedChainId": f.CHAIN_ID,
        "codeBytes": {"policy": 14278, "counter": 600, "registry": 268},
        "registryWired": f.DEFAULT_REGISTRY.lower(),
        "owner": f.DEFAULT_ACCOUNTS["A"].lower(),
        "pendingOwner": "0x" + "0" * 40, "registryCapWei": cap,
        "withdrawal": {"amountWei": 0, "readyBlock": 0},
        "maxGasLimitPerTx": f.GAS_CAP, "maxUpfrontCostPerTxWei": f.TX_COST_CAP,
        "campaignCount": 2,
        "campaign": dict(f.EVIDENCE_CAMPAIGN, signer=SIGNER.lower(), active=True,
                         epoch=1, generation=1, enrolled=0),
        "baseFeePerGasWei": base_fee, "paused": paused,
        "aVoucherRevoked": False, "registryLockedWei": locked,
        "counterCount": 1,
        "accounts": {label: account(label) for label in "ABC"},
    }


check("perfect chain at the floor clears broadcast preflight",
      f.preflight_problems(chain_state(f.MIN_LOCKED_WEI), True) == [])
check("41 PROS clears it too", f.preflight_problems(chain_state(41 * f.WEI), True) == [])
for short in (0, 40 * f.WEI, f.MIN_LOCKED_WEI - 1):
    problems = f.preflight_problems(chain_state(short), True)
    check(f"lock {short} refused on the floor alone",
          len(problems) == 1 and "safety floor" in problems[0])
check("dry reading stays available at lock zero",
      f.preflight_problems(chain_state(0), False) == [])
check("cap must be exactly 2 gwei",
      any("exactly 2 gwei" in p for p in
          f.preflight_problems(chain_state(41 * f.WEI, cap=20 * f.GWEI), True)))
check("already unpaused refused",
      any("already unpaused" in p for p in
          f.preflight_problems(chain_state(41 * f.WEI, paused=False), True)))
check("base fee above the signed fee refused, suggestion ignored",
      any("base fee" in p for p in f.preflight_problems(
          chain_state(41 * f.WEI, base_fee=f.BASE_FEE_SIGNED + 1), True))
      and f.preflight_problems(chain_state(41 * f.WEI, base_fee=f.BASE_FEE_SIGNED), True) == [])
moved = chain_state(41 * f.WEI)
moved["campaign"]["floorWei"] += 1
check("one wei of campaign drift refused",
      any("floorWei" in p for p in f.preflight_problems(moved, True)))

# Predictions: complete, fsynced once, never quietly replaced.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "predictions.json"
    doc = f.write_predictions(path, steps, 1)
    check("predictions name all fifteen steps and every reason",
          [r["id"] for r in doc["steps"]] == [f"F{i}" for i in range(15)]
          and [r["expectedPreview"]["reason"] for r in doc["steps"]
               if r["kind"] == "sponsored"] == [
              "ALLOW", "ALLOW", "ALLOW", "SURPLUS_SENDER_CAP", "ALLOW",
              "SURPLUS_SENDER_CAP", "ALLOW", "CAMPAIGN_FULL", "ALLOW",
              "VOUCHER_REVOKED", "VOUCHER_EPOCH_STALE", "ALLOW"])
    check("same predictions again are the same file",
          f.write_predictions(path, steps, 1) == doc)
    try:
        f.write_predictions(path, steps, 2)
        raise AssertionError("predictions were replaced")
    except RuntimeError as exc:
        check("different predictions stop the run", "never edited" in str(exc))

# Signing without the arming variables refuses before any key source.
saved = {k: os.environ.pop(k, None)
         for k in ("QUOTAGUARD_SIGNER_CMD", "QUOTAGUARD_PACK_PATH")}
try:
    f.sign_with_adapter(by_id["F1"])
    raise AssertionError("signing worked unarmed")
except RuntimeError as exc:
    check("unarmed signing refused", "not set" in str(exc))
finally:
    for k, v in saved.items():
        if v is not None:
            os.environ[k] = v

# Source shape of the one send path.
source = (Path(__file__).resolve().parent / "fairshare_live_evidence.py").read_text()
check("send method named once, sent from one place",
      source.count('"eth_sendRawTransaction"') == 1
      and source.count("try_call(SEND_METHOD") == 1)
check("hash fsynced before the send, in that order",
      source.index("hash is on disk, fsynced") < source.index("try_call(SEND_METHOD"))
check("predictions and pack validation before the prompt, in that order",
      source.index("doc = write_predictions") < source.index("pack_addresses = validate_pack")
      < source.index('typed_confirmation("BROADCAST'))
check("preflight before predictions, so a short lock opens nothing",
      source.index("Preflight refused the run") < source.index("doc = write_predictions"))
check("campaign params carry the runner numbers",
      f.campaign_params()["evidenceCampaign"]["floorWei"] == 2 * R
      and f.campaign_params()["lockToAskWei"] == 41 * f.WEI
      and len(f.campaign_params()["vouchersToIssue"]) == 5)

print(f"\nFairShare offline checks: {checks} passed, 0 failed. "
      "No network, no keys, nothing sent.")
