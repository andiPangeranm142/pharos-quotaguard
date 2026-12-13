#!/usr/bin/env python3
"""QuotaGuard FairShare live evidence runner for Pharos Atlantic (688689).

Default mode is a dry run: read-only RPC calls only. It checks the chain,
the registry vault, the policy, the evidence campaign, and the three pack
wallets, validates every standing voucher field by field, simulates every
sponsored case with eth_call state overrides (the pause slot, the campaign
epoch and enrollment, the packed usage and bucket slots, and the revocation
flag are set inside the simulation only), asserts each simulated preview
against the plan arithmetic down to the wei, measures willPay gas, and
writes a JSON report plus the prediction file described below. No key is
read in dry mode and nothing is signed.

Nothing about the deployment is hardcoded here, even though FairShare is
deployed on Atlantic at 0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD
(deployments/atlantic-2026-12-12.json). One configuration file carries the policy
address, the evidence campaign id, the campaign signer, and the five signed
vouchers as payerData (public bytes, bound to one sender each; see
fairshare-config.TEMPLATE.json and FAIRSHARE_RUNBOOK.md in this folder).
The registry, Counter, and pack addresses default to the live Atlantic ones
and may be named in the same file for a disposable local chain.
--campaign-params prints the exact evidence campaign and voucher shapes
this plan is built on, so the deployment creates them from the runner's own
numbers instead of a copy.

Predictions come before transactions. The full prediction for every step
(reason, status, floor and surplus split, usage of all three senders and
the bucket before and after, Counter count, sender delta rule) is written
to its own JSON file and fsynced before the confirmation prompt, and a
prediction file that already exists with different content stops the run.
Before each sponsored step the live preview() must equal the prediction
field by field, not merely agree on the reason.

Broadcast mode needs --broadcast plus a typed confirmation, a locked vault
above the safety floor, and QUOTAGUARD_SIGNER_CMD pointing at the signer
adapter (the same adapter contract as quotaguard_live_evidence.py; the
request now carries the 384 voucher bytes as payerData). All of it stands
together: the flag alone signs nothing, and preflight refuses before the
confirmation prompt while the lock is short. Transactions run one at a
time, each hash is on disk and fsynced before the bytes reach the network,
each receipt is waited for and verified independently before the next
step, any unexpected result stops the run, and a transaction whose outcome
is unclear is never resent automatically. All three pack addresses are
validated through the adapter after preflight and before the prompt, a
send is never retried at the transport layer, and --resume continues the
recorded state file without ever repeating a step that has a receipt.

Standard library only. No third-party code is imported by this file, which
is why Keccak-256 below is written out: hashlib ships NIST SHA3, and
storage slots need the original Keccak padding.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAIN_ID = 688689
RPC_URL = os.environ.get("PHAROS_RPC_URL", "https://atlantic.dplabs-internal.com")
# The address pack lives outside this repository and is never committed.
# Dry mode does not need it; broadcast refuses to sign without it.
PACK_PATH = os.environ.get("QUOTAGUARD_PACK_PATH", "")

WEI = 10**18
GWEI = 10**9

# Live Atlantic defaults. The policy has no default on purpose.
DEFAULT_REGISTRY = "0x6971878d08a820dcd2ac83a879752788ade4f6c5"
DEFAULT_COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d"
DEFAULT_ACCOUNTS = {
    "A": "0xeC7C73F62887D5945E03Aa657f379897a43C22e7",
    "B": "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa",
    "C": "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d",
}

# Fees. The registry cap is 2 gwei, the live base fee read on 12 Dec 2026
# was 1 gwei, and eth_gasPrice said 10 gwei: a suggestion, not the price
# receipts settle at (docs/CAP_AND_WATER_LEVEL.md). Envelopes therefore
# sign close to the base fee with honest headroom, and preflight gates on
# the base fee, never on the suggestion. The straddle signs 1.8 gwei on
# purpose, because its reservation has to cross the floor exactly.
BASE_FEE_SIGNED = 1_200_000_000        # 1.2 gwei, ordinary sponsored steps
STRADDLE_FEE = 1_800_000_000           # 1.8 gwei, the floor crossing
# One wei per gas above the exact-remainder fee. On chain a reservation is
# gasLimit times maxFeePerGas and the fee must reach the base fee, so the
# smallest step above an exact remainder is gasLimit wei, here 250,000 wei,
# not 1 wei. The 1 wei edge is local test proof and is claimed as such.
SMALLEST_OVER_FEE = BASE_FEE_SIGNED + 1
ADMIN_FEE = 2 * GWEI
TIP = 0
REGISTRY_CAP_EXPECTED = 2 * GWEI
# Water level at a 2 gwei cap is 40 PROS on the published rule (twenty
# billion gas times the cap; about 200 PROS at 10 gwei, about 400 at 20).
# The exact block parameters are not published, so the run refuses to start
# below 40.2 PROS locked: the published level, plus the same half percent
# of room for the rounding in "about" that the 20 gwei runner carries at
# 402, plus more than a hundred times the worst-case fee draw of this whole
# plan. The requested lock is 41 PROS, the organizers' own 2.5 percent
# margin, so this floor should never be the binding limit. A lock between
# 40 and 40.2 needs the exact water level from the organizer first.
WATER_LEVEL_WEI = 40 * WEI
MIN_LOCKED_WEI = 402 * 10**17          # 40.2 PROS

GAS_CAP = 300_000
TX_COST_CAP = 600_000_000_000_000      # 300,000 gas times the 2 gwei cap
ENVELOPE_GAS = 250_000
ADMIN_GAS = 100_000

# The evidence campaign, sized so every boundary is reachable exactly with
# realistic envelopes. One ordinary reservation is 250,000 times 1.2 gwei,
# 300,000,000,000,000 wei. The floor holds two of them. A spends one, then
# crosses the rest of the floor with a 1.8 gwei straddle that takes
# 150,000,000,000,000 of surplus, which leaves exactly one ordinary
# reservation in A's surplus share. The bucket is exactly twice one
# sender's surplus share, the most the contract allows one sender to hold,
# so A exhausting itself still leaves half the bucket standing. Two slots:
# A and B enroll, and C's perfectly valid voucher arrives to a full
# campaign. One bucket, because buckets exist to keep a large campaign
# parallel, not to multiply a two-person budget on paper.
EVIDENCE_CAMPAIGN = {
    "floorWei": 600_000_000_000_000,
    "surplusPerBucketWei": 900_000_000_000_000,
    "surplusPerSenderWei": 450_000_000_000_000,
    "maxSenders": 2,
    "maxTransactionsPerSender": 25,
    "bucketCount": 1,
}
RESERVATION = ENVELOPE_GAS * BASE_FEE_SIGNED   # 300,000,000,000,000

SEL = {
    "paused": "0x5c975abb", "owner": "0x8da5cb5b", "pendingOwner": "0xe30c3978",
    "maxGasLimitPerTx": "0xac42f2d4", "maxUpfrontCostPerTx": "0xfc0f7574",
    "campaignCount": "0x7274e30d", "campaigns": "0x141961bc",
    "usageOf": "0x488c3f47", "voucherRevoked": "0x942b5e7b",
    "revokeVoucher": "0xf232afa4", "advanceCampaignEpoch": "0x49d510eb",
    "expectedChainId": "0x866dc50c", "registry": "0x7b103999",
    "vaultStatus": "0x24a8166e", "lockedBalanceOf": "0x59355736",
    "maxGasPriceOf": "0xf96f3820", "withdrawalOf": "0x14bf9d2b",
    "setPaused": "0x16c38b3c", "count": "0x06661abd",
    "preview": "0xa48ae969", "willPay": "0x1e0cf379",
    "ping": "0x5c36b186", "pingOrRevert": "0x3f8977bf",
}
BUDGET_RESERVED_TOPIC = "0xad70df385bf4eca5d0537f814c3d72dd142999632bda205bde8e566ea4886540"
SENDER_ENROLLED_TOPIC = "0xe0cce5fb57406f8d38344309b3703863c618d4dd823ca11a35bbbd367765cb55"
SECP256K1_HALF_ORDER = 0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0

SEND_METHOD = "eth_sendRawTransaction"
READ_ONLY_METHODS = {
    "eth_chainId", "eth_blockNumber", "eth_gasPrice", "eth_getBlockByNumber",
    "eth_getBalance", "eth_getTransactionCount", "eth_getStorageAt",
    "eth_getCode", "eth_call", "eth_estimateGas", "eth_getTransactionByHash",
    "eth_getTransactionReceipt",
}


# ----------------------------------------------------------------------
# Keccak-256, written out because storage slots need it and hashlib
# ships the NIST padding instead. Pinned to published vectors in the
# offline test, and to the real contract's slots in the dummy chain test.
# ----------------------------------------------------------------------

_KECCAK_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_KECCAK_ROT = [
    [0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56], [27, 20, 39, 8, 14],
]
_MASK64 = (1 << 64) - 1


def _rotl(value, shift):
    shift %= 64
    if shift == 0:
        return value & _MASK64
    return ((value << shift) | (value >> (64 - shift))) & _MASK64


def _keccak_f(state):
    for rc in _KECCAK_RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20]
             for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotl(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rotl(state[x + 5 * y], _KECCAK_ROT[x][y])
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = b[x + 5 * y] ^ (
                    (~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y]) & _MASK64
        state[0] ^= rc
    return state


def keccak256(data):
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)
    state = [0] * 25
    for off in range(0, len(padded), rate):
        block = padded[off:off + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], "little")
        _keccak_f(state)
    out = b"".join(state[i].to_bytes(8, "little") for i in range(4))
    return out[:32]


# ----------------------------------------------------------------------
# Configuration: the deployment record the runner is pointed at.
# ----------------------------------------------------------------------

CFG = None


def cfg():
    if CFG is None:
        raise RuntimeError(
            "No FairShare configuration is loaded. Point --config at the "
            "deployment record (fairshare-config.TEMPLATE.json shows the "
            "shape), or run --campaign-params for the numbers alone.")
    return CFG


def _address(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise RuntimeError(f"configuration field {name} is not an address: {value!r}")
    return value


def voucher_specs(accounts=None, counter=None, campaign_id=None):
    """The five standing vouchers the plan spends, field by field.

    One voucher binds one selector, so B's revert carries its own, and the
    fresh-epoch voucher is issued ahead of the run for epoch 2: the epoch
    turn is planned, so its number is known, and issuing it early keeps the
    backend out of the run entirely. Ceilings are the policy gas cap and
    the registry fee cap, wider than any single envelope here, so a voucher
    never has to be reissued to fit the plan it was issued for.
    """
    accounts = accounts or (cfg()["accounts"] if CFG else DEFAULT_ACCOUNTS)
    counter = counter or (cfg()["counter"] if CFG else DEFAULT_COUNTER)
    campaign_id = campaign_id if campaign_id is not None else (
        cfg()["campaignId"] if CFG else 2)

    def spec(sender, selector, epoch, voucher_id):
        return {
            "campaignId": campaign_id, "sender": accounts[sender],
            "target": counter, "selector": SEL[selector], "epoch": epoch,
            "generation": 1, "voucherId": voucher_id,
            "maxGasLimit": GAS_CAP, "maxFeePerGas": REGISTRY_CAP_EXPECTED,
        }

    return {
        "A-ping-epoch1": spec("A", "ping", 1, 1),
        "B-ping-epoch1": spec("B", "ping", 1, 1),
        "C-ping-epoch1": spec("C", "ping", 1, 1),
        "B-revert-epoch1": spec("B", "pingOrRevert", 1, 2),
        "B-ping-epoch2": spec("B", "ping", 2, 3),
    }


def parse_voucher(payer_data, name):
    if not isinstance(payer_data, str) or not re.fullmatch(r"0x[0-9a-fA-F]{768}", payer_data):
        raise RuntimeError(f"voucher {name} is not 384 bytes of hex payerData")
    w = [payer_data[2 + i * 64:2 + (i + 1) * 64] for i in range(12)]
    return {
        "campaignId": int(w[0], 16),
        "sender": "0x" + w[1][-40:], "target": "0x" + w[2][-40:],
        "selector": "0x" + w[3][:8], "epoch": int(w[4], 16),
        "generation": int(w[5], 16), "voucherId": int(w[6], 16),
        "maxGasLimit": int(w[7], 16), "maxFeePerGas": int(w[8], 16),
        "r": int(w[9], 16), "s": int(w[10], 16), "v": int(w[11], 16),
        "_words": w,
    }


def validate_vouchers(vouchers, accounts, counter, campaign_id):
    """Every voucher field against its spec, before any RPC call.

    The signature itself is proven by the contract: dry simulations and the
    live preview before each step run the real ecrecover, so a voucher
    signed by the wrong key or edited after signing stops the run as
    VOUCHER_SIGNATURE_INVALID instead of being discovered on chain. What
    is checked here is everything that needs no chain: exact fields, clean
    padding, canonical v, and a low s, because the contract refuses the
    malleable twin outright.
    """
    specs = voucher_specs(accounts, counter, campaign_id)
    if set(vouchers) != set(specs):
        raise RuntimeError(
            f"configuration vouchers {sorted(vouchers)} are not the five "
            f"the plan spends {sorted(specs)}")
    for name, spec in specs.items():
        got = parse_voucher(vouchers[name], name)
        for field in ("campaignId", "epoch", "generation", "voucherId",
                      "maxGasLimit", "maxFeePerGas"):
            if got[field] != spec[field]:
                raise RuntimeError(
                    f"voucher {name} {field} is {got[field]}, the plan wants {spec[field]}")
        for field in ("sender", "target", "selector"):
            if got[field].lower() != spec[field].lower():
                raise RuntimeError(
                    f"voucher {name} {field} is {got[field]}, the plan wants {spec[field]}")
        w = got["_words"]
        if w[1][:24].strip("0") or w[2][:24].strip("0") or w[3][8:].strip("0"):
            raise RuntimeError(f"voucher {name} carries garbage in its padding")
        if got["v"] not in (27, 28) or got["r"] == 0 or got["s"] == 0 \
                or got["s"] > SECP256K1_HALF_ORDER:
            raise RuntimeError(f"voucher {name} signature is not canonical low-s")
    return specs


def apply_config(raw, source="configuration"):
    global CFG
    fair = raw.get("fairShare") or {}
    accounts = dict(DEFAULT_ACCOUNTS)
    accounts.update(raw.get("accounts") or {})
    config = {
        "source": source,
        "policy": _address(fair.get("address"), "fairShare.address"),
        "campaignId": int(fair.get("evidenceCampaignId", 2)),
        "campaignCount": int(fair.get("campaignCount", 2)),
        "campaignSigner": _address(fair.get("campaignSigner"), "fairShare.campaignSigner"),
        "registry": _address(raw.get("registry", DEFAULT_REGISTRY), "registry"),
        "counter": _address(raw.get("counter", DEFAULT_COUNTER), "counter"),
        "accounts": {label: _address(accounts[label], f"accounts.{label}") for label in "ABC"},
        "vouchers": raw.get("vouchers") or {},
        "rpcUrl": raw.get("rpcUrl") or RPC_URL,
        "chainId": int(raw.get("chainId", CHAIN_ID)),
    }
    if config["chainId"] != CHAIN_ID:
        raise RuntimeError(f"configuration chainId {config['chainId']} is not {CHAIN_ID}")
    if len({a.lower() for a in config["accounts"].values()}) != 3:
        raise RuntimeError("configuration accounts A, B, and C are not three wallets")
    validate_vouchers(config["vouchers"], config["accounts"],
                      config["counter"], config["campaignId"])
    CFG = config
    return config


def load_config(path):
    if path is None:
        path = os.environ.get("FAIRSHARE_CONFIG") or None
    if path is None and (HERE / "fairshare-deployment.json").exists():
        path = HERE / "fairshare-deployment.json"
    if path is None:
        raise RuntimeError(
            "No FairShare configuration file was found beside this runner. "
            "Pass --config with the deployment record (shape in "
            "fairshare-config.TEMPLATE.json), or run --campaign-params. "
            "Nothing was read from a chain and nothing was sent.")
    path = Path(path)
    # The file name, never an absolute local path: reports from this runner
    # are published, and a home directory is nobody's evidence.
    return apply_config(json.loads(path.read_text()), source=path.name)


class Rpc:
    def __init__(self, url, allow_broadcast=False):
        self.url = url
        self.allow_broadcast = allow_broadcast

    def batch(self, calls):
        methods = [method for method, _ in calls]
        for method in methods:
            if method not in READ_ONLY_METHODS and not (
                self.allow_broadcast and method == SEND_METHOD
            ):
                raise RuntimeError(f"RPC method not permitted in this mode: {method}")
        sending = SEND_METHOD in methods
        if sending and len(calls) != 1:
            raise RuntimeError("a transaction send is never batched with other calls")
        body = [
            {"jsonrpc": "2.0", "id": i + 1, "method": m, "params": p}
            for i, (m, p) in enumerate(calls)
        ]
        # Reads may retry a transport failure; a send may not. Resending
        # identical raw bytes could never spend twice, but an "already
        # known" answer to a blind retry would stall a healthy run, and
        # the honest state after a lost send response is "unclear", which
        # the resume path resolves from the hash already on disk.
        attempts = 1 if sending else 5
        last = None
        for attempt in range(attempts):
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
                if attempt + 1 < attempts:
                    time.sleep(2 * (attempt + 1))
        if sending:
            raise RuntimeError(
                f"{SEND_METHOD} transport failed with no automatic retry, "
                f"so the outcome is unclear: {last}")
        raise RuntimeError(f"RPC transport failed after retries: {last}")

    def call(self, method, params=None):
        out = self.batch([(method, params or [])])[0]
        if "error" in out:
            raise RuntimeError(f"{method} error: {out['error']}")
        return out["result"]

    def try_call(self, method, params=None):
        return self.batch([(method, params or [])])[0]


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
    return bytes.fromhex(word_hex).rstrip(b"\x00").decode("ascii", "replace")


def encode_context(selector, sender, nonce, gas_limit, max_fee, to, value,
                   data_hex, payer_data="0x"):
    """ABI-encode preview/willPay PaymentContext (8 fields, one call)."""
    def dynamic(hex_bytes):
        h = hex_bytes[2:]
        padded = h.ljust(((len(h) + 63) // 64) * 64, "0") if h else ""
        return word(len(h) // 2) + padded

    call_elem = addr_word(to) + word(value) + word(0x60) + dynamic(data_hex)
    calls = word(1) + word(0x20) + call_elem
    head_size = 8 * 32
    ctx = (
        word(CHAIN_ID) + addr_word(sender) + word(nonce) + word(gas_limit)
        + word(max_fee) + word(TIP)
        + word(head_size) + word(head_size + len(calls) // 2)
        + calls + dynamic(payer_data)
    )
    return selector + word(0x20) + ctx


# FairSharePolicy storage layout, read from the compiled contract
# (forge inspect storage-layout): 0 owner, 1 pendingOwner with paused
# packed at byte offset 20, 2 maxGasLimitPerTx, 3 maxUpfrontCostPerTx,
# 4 campaignCount, 5 campaigns, 6 _usage, 7 _buckets, 8 voucherRevoked.
# A Campaign is ten slots from keccak256(abi.encode(id, 5)): signer with
# active at offset 20, epoch, generation, floorWei, surplusPerBucketWei,
# surplusPerSenderWei, maxSenders, enrolled, maxTransactionsPerSender,
# bucketCount. Usage packs into two slots, epoch and transactions as
# uint64 under a uint128 floor, then the uint128 surplus. A Bucket is one
# slot, uint64 epoch under a uint128 spend. The dummy chain test runs
# these overrides against the real compiled contract, so a wrong slot or
# a wrong shift fails there, not on Atlantic.

def _slot(*parts):
    data = b""
    for part in parts:
        if isinstance(part, str):        # an address
            data += bytes(12) + bytes.fromhex(part[2:])
        else:
            data += int(part).to_bytes(32, "big")
    return int.from_bytes(keccak256(data), "big")


def campaign_base(campaign_id):
    return _slot(campaign_id, 5)


def usage_base(campaign_id, sender):
    return _slot(sender, _slot(campaign_id, 6))


def bucket_base(campaign_id, bucket):
    return _slot(bucket, _slot(campaign_id, 7))


def revoked_slot(campaign_id, sender, voucher_id):
    return _slot(voucher_id, _slot(sender, _slot(campaign_id, 8)))


def state_override(model):
    """The exact plan state, inside an eth_call simulation only.

    Stored slots, not views: after the epoch turn the old usage and bucket
    slots still hold epoch 1 numbers, and the simulation keeps them there
    so the lazy reset is what gets exercised, exactly as on chain.
    """
    c = cfg()
    cid = c["campaignId"]
    diff = {"0x" + word(1): "0x" + word((1 << 160) if model["paused"] else 0)}
    base = campaign_base(cid)
    diff["0x" + word(base + 1)] = "0x" + word(model["epoch"])
    diff["0x" + word(base + 2)] = "0x" + word(model["generation"])
    diff["0x" + word(base + 7)] = "0x" + word(model["enrolled"])
    for label in "ABC":
        stored = model["storedUsage"][label]
        slot = usage_base(cid, c["accounts"][label])
        diff["0x" + word(slot)] = "0x" + word(
            stored["epoch"] | (stored["transactions"] << 64)
            | (stored["floorSpentWei"] << 128))
        diff["0x" + word(slot + 1)] = "0x" + word(stored["surplusSpentWei"])
    bucket = model["storedBucket"]
    diff["0x" + word(bucket_base(cid, 0))] = "0x" + word(
        bucket["epoch"] | (bucket["spentWei"] << 64))
    diff["0x" + word(revoked_slot(cid, c["accounts"]["A"], 1))] = "0x" + word(
        1 if model["aVoucherRevoked"] else 0)
    return {c["policy"]: {"stateDiff": diff}}


def build_plan(nonces):
    """The full ordered plan. Fifteen steps, three of them owner calls.

    Every sponsored envelope is 250,000 gas. Measured locally, a first
    FairShare willPay uses 128,150 gas, later approvals 88,279, and
    Counter.ping 45,059, each including intrinsic gas, so 250,000 carries
    headroom under the 300,000 cap for the node's own frame accounting,
    which has not been measured live and is not claimed here.
    """
    c = cfg()
    cid = c["campaignId"]
    ping = SEL["ping"]
    revert = SEL["pingOrRevert"] + word(1)
    n = dict(nonces)
    steps = []

    def admin(step_id, title, data, note):
        steps.append({
            "id": step_id, "kind": "admin", "title": title, "sender": "A",
            "to": c["policy"], "data": data, "value": 0, "gasLimit": ADMIN_GAS,
            "maxFeePerGas": ADMIN_FEE, "nonce": n["A"], "expectedStatus": 1,
            "feePayer": "sender", "voucher": None, "payerData": "0x", "note": note,
        })
        n["A"] += 1

    def sponsored(step_id, title, sender, data, fee, voucher, reason, status,
                  approved, note):
        steps.append({
            "id": step_id, "kind": "sponsored", "title": title, "sender": sender,
            "to": c["counter"], "data": data, "value": 0, "gasLimit": ENVELOPE_GAS,
            "maxFeePerGas": fee, "nonce": n[sender],
            "expectedReason": reason, "expectedStatus": status,
            "expectedApproved": approved,
            "feePayer": "sponsor" if approved else "sender",
            "voucher": voucher, "payerData": c["vouchers"][voucher], "note": note,
        })
        n[sender] += 1

    admin("F0", "Owner unpauses the policy", SEL["setPaused"] + word(0),
          "Only after the lock clears the floor in preflight.")
    sponsored("F1", "A ping on a standing voucher, sponsored success",
              "A", ping, BASE_FEE_SIGNED, "A-ping-epoch1", "ALLOW", 1, True,
              "No onboarding transaction ever happened: this one call "
              "enrolls A and reserves 300,000,000,000,000 wei from A's "
              "600,000,000,000,000 floor. Sender delta must be 0.")
    sponsored("F2", "B ping, the clean control",
              "B", ping, BASE_FEE_SIGNED, "B-ping-epoch1", "ALLOW", 1, True,
              "Same envelope, same reservation, B's own floor. Both slots "
              "of the campaign are now taken.")
    sponsored("F3", "A ping straddling floor and surplus",
              "A", ping, STRADDLE_FEE, "A-ping-epoch1", "ALLOW", 1, True,
              "250,000 times 1.8 gwei is 450,000,000,000,000: the last "
              "300,000,000,000,000 of A's floor plus exactly "
              "150,000,000,000,000 of shared surplus, in one call.")
    sponsored("F4", "A ping one wei of fee above the exact surplus remainder",
              "A", ping, SMALLEST_OVER_FEE, "A-ping-epoch1",
              "SURPLUS_SENDER_CAP", 0, False,
              "A's surplus remainder is 300,000,000,000,000. This envelope "
              "reserves 300,000,250,000,000, the smallest step above it a "
              "real chain can express, 250,000 wei, one wei of fee per gas. "
              "Declined whole: no partial reservation, usage untouched, "
              "A pays its own gas.")
    sponsored("F5", "A ping spending the exact remaining surplus",
              "A", ping, BASE_FEE_SIGNED, "A-ping-epoch1", "ALLOW", 1, True,
              "The same envelope F4 overshot, at the exact fee. A's floor "
              "and surplus share are now both spent to the wei, and half "
              "the bucket is still standing, because no campaign this "
              "contract creates lets one sender hold more than half.")
    sponsored("F6", "A ping after exact exhaustion",
              "A", ping, BASE_FEE_SIGNED, "A-ping-epoch1",
              "SURPLUS_SENDER_CAP", 0, False,
              "The next step after the exact remainder, declined whole. "
              "The exhausted state is proven on chain, not inferred.")
    sponsored("F7", "B ping, the floor nobody else could spend",
              "B", ping, BASE_FEE_SIGNED, "B-ping-epoch1", "ALLOW", 1, True,
              "The no-starvation receipt. A has drained everything A can "
              "reach, and B still draws the exact rest of B's guaranteed "
              "floor, 300,000,000,000,000, untouched by all of it.")
    sponsored("F8", "C ping with a valid voucher, campaign full",
              "C", ping, BASE_FEE_SIGNED, "C-ping-epoch1",
              "CAMPAIGN_FULL", 0, False,
              "C's voucher is genuine, signed by the campaign backend for "
              "this campaign, target, and epoch. Both guaranteed floors "
              "are taken, so admission closes instead of diluting them.")
    sponsored("F9", "B pingOrRevert(true), approved then the target reverts",
              "B", revert, BASE_FEE_SIGNED, "B-revert-epoch1", "ALLOW", 0, True,
              "BudgetReserved stays in the reverted receipt and B's surplus "
              "spend rises by the whole worst case. A reverting call is "
              "not a free call.")
    admin("F10", "Owner revokes A's ping voucher",
          SEL["revokeVoucher"] + word(cid) + addr_word(c["accounts"]["A"]) + word(1),
          "One flag, one voucher id. Spent budget stays spent.")
    sponsored("F11", "A ping on the revoked voucher",
              "A", ping, BASE_FEE_SIGNED, "A-ping-epoch1",
              "VOUCHER_REVOKED", 0, False,
              "The same bytes that sponsored F1, F3, and F5, refused by "
              "name. Revocation without a clock.")
    admin("F12", "Owner advances the campaign epoch",
          SEL["advanceCampaignEpoch"] + word(cid),
          "Voucher expiry without a clock: every floor, bucket, count, "
          "and enrollment resets lazily.")
    sponsored("F13", "B ping on last epoch's voucher",
              "B", ping, BASE_FEE_SIGNED, "B-ping-epoch1",
              "VOUCHER_EPOCH_STALE", 0, False,
              "Genuine signature, dead epoch. The old slots still hold "
              "epoch 1 numbers and none of them can be spent again.")
    sponsored("F14", "B ping in the fresh epoch",
              "B", ping, BASE_FEE_SIGNED, "B-ping-epoch2", "ALLOW", 1, True,
              "A fresh standing voucher, a refilled floor, B enrolled "
              "again. The system is left usable, not spent for the proof.")
    return steps


def _view(model, label):
    """usageOf as the contract reports it, derived from the stored slots."""
    stored = model["storedUsage"][label]
    current = stored if stored["epoch"] == model["epoch"] else {
        "epoch": 0, "floorSpentWei": 0, "surplusSpentWei": 0, "transactions": 0}
    bucket = model["storedBucket"]
    bucket_spent = bucket["spentWei"] if bucket["epoch"] == model["epoch"] else 0
    return {
        "epoch": model["epoch"],
        "enrolled": model["epoch"] != 0 and current["epoch"] == model["epoch"],
        "floorSpentWei": current["floorSpentWei"],
        "floorRemainingWei": max(EVIDENCE_CAMPAIGN["floorWei"] - current["floorSpentWei"], 0),
        "surplusSpentWei": current["surplusSpentWei"],
        "transactions": current["transactions"],
        "bucket": 0,
        "surplusBucketRemainingWei": max(
            EVIDENCE_CAMPAIGN["surplusPerBucketWei"] - bucket_spent, 0),
    }


def _snapshot(model):
    return {
        "paused": model["paused"], "epoch": model["epoch"],
        "generation": model["generation"], "enrolled": model["enrolled"],
        "counterCount": model["counterCount"],
        "aVoucherRevoked": model["aVoucherRevoked"],
        "usage": {label: _view(model, label) for label in "ABC"},
        "storedUsage": {k: dict(v) for k, v in model["storedUsage"].items()},
        "storedBucket": dict(model["storedBucket"]),
    }


def expected_model(steps, done_count, initial_counter):
    """Exact policy state after the first done_count steps, from the plan.

    Stored slots are tracked beside the views, because the epoch turn is
    lazy: usageOf reads zero in epoch 2 while the slots still hold epoch 1
    numbers, and a resume check that confused the two would either refuse
    a healthy chain or accept a moved one. Only an approved sponsored step
    reserves, floor first, and only an approved step that also succeeds
    moves the Counter.
    """
    model = {
        "paused": True, "epoch": 1, "generation": 1, "enrolled": 0,
        "counterCount": initial_counter, "aVoucherRevoked": False,
        "storedUsage": {label: {"epoch": 0, "floorSpentWei": 0,
                                "surplusSpentWei": 0, "transactions": 0}
                        for label in "ABC"},
        "storedBucket": {"epoch": 0, "spentWei": 0},
    }
    for step in steps[:done_count]:
        if step["id"] == "F0":
            model["paused"] = False
        elif step["id"] == "F10":
            model["aVoucherRevoked"] = True
        elif step["id"] == "F12":
            model["epoch"] = 2
            model["enrolled"] = 0
        elif step["kind"] == "sponsored" and step["expectedApproved"]:
            label = step["sender"]
            view = _view(model, label)
            cost = step["gasLimit"] * step["maxFeePerGas"]
            from_floor = min(cost, view["floorRemainingWei"])
            from_surplus = cost - from_floor
            if not view["enrolled"]:
                model["enrolled"] += 1
                model["storedUsage"][label] = {
                    "epoch": model["epoch"], "floorSpentWei": 0,
                    "surplusSpentWei": 0, "transactions": 0}
            stored = model["storedUsage"][label]
            stored["floorSpentWei"] += from_floor
            stored["surplusSpentWei"] += from_surplus
            stored["transactions"] += 1
            if from_surplus:
                if model["storedBucket"]["epoch"] != model["epoch"]:
                    model["storedBucket"] = {"epoch": model["epoch"], "spentWei": 0}
                model["storedBucket"]["spentWei"] += from_surplus
            if step["expectedStatus"] == 1:
                model["counterCount"] += 1
    return _snapshot(model)


def expected_preview(step, model_before):
    """preview() field by field, mirroring where the contract stops.

    A revoked or stale voucher is refused before usage is even read, so
    its preview is zeros; a full campaign is refused after usage but
    before the cost; a surplus decline carries the whole split it refused.
    Predicting the zeros too is what makes the live check exact instead of
    a reason-string comparison.
    """
    zero = {"allowed": False, "reason": step["expectedReason"],
            "upfrontCostWei": 0, "fromFloorWei": 0, "fromSurplusWei": 0,
            "floorRemainingWei": 0, "surplusSenderRemainingWei": 0,
            "surplusBucketRemainingWei": 0, "transactions": 0, "enrolled": False}
    if step["expectedReason"] in ("VOUCHER_REVOKED", "VOUCHER_EPOCH_STALE", "PAUSED"):
        return zero
    view = model_before["usage"][step["sender"]]
    out = dict(zero)
    out.update({
        "floorRemainingWei": view["floorRemainingWei"],
        "surplusSenderRemainingWei": max(
            EVIDENCE_CAMPAIGN["surplusPerSenderWei"] - view["surplusSpentWei"], 0),
        "surplusBucketRemainingWei": view["surplusBucketRemainingWei"],
        "transactions": view["transactions"], "enrolled": view["enrolled"],
    })
    if step["expectedReason"] == "CAMPAIGN_FULL":
        return out
    cost = step["gasLimit"] * step["maxFeePerGas"]
    out["upfrontCostWei"] = cost
    out["fromFloorWei"] = min(cost, view["floorRemainingWei"])
    out["fromSurplusWei"] = cost - out["fromFloorWei"]
    out["allowed"] = step["expectedApproved"]
    return out


def predictions(steps, initial_counter):
    """The publishable prediction for every step, before anything is sent."""
    rows = []
    for index, step in enumerate(steps):
        before = expected_model(steps, index, initial_counter)
        after = expected_model(steps, index + 1, initial_counter)
        row = {
            "id": step["id"], "title": step["title"], "kind": step["kind"],
            "sender": step["sender"], "nonce": step["nonce"],
            "gasLimit": step["gasLimit"], "maxFeePerGasWei": step["maxFeePerGas"],
            "upfrontWei": step["gasLimit"] * step["maxFeePerGas"],
            "voucher": step["voucher"], "expectedStatus": step["expectedStatus"],
            "feePayer": step["feePayer"],
            "senderDelta": "exactly 0" if step["feePayer"] == "sponsor" else "negative",
            "counterBefore": before["counterCount"],
            "counterAfter": after["counterCount"],
            "usageBefore": before["usage"], "usageAfter": after["usage"],
            "campaignBefore": {k: before[k] for k in
                               ("paused", "epoch", "generation", "enrolled", "aVoucherRevoked")},
            "campaignAfter": {k: after[k] for k in
                              ("paused", "epoch", "generation", "enrolled", "aVoucherRevoked")},
            "note": step["note"],
        }
        if step["kind"] == "sponsored":
            row["expectedPreview"] = expected_preview(step, before)
        rows.append(row)
    return {
        "chainId": CHAIN_ID, "policy": cfg()["policy"],
        "campaignId": cfg()["campaignId"], "campaign": EVIDENCE_CAMPAIGN,
        "counter": cfg()["counter"], "accounts": cfg()["accounts"],
        "initialCounter": initial_counter, "steps": rows,
        "statement": (
            "Written and fsynced before the first transaction of the run. "
            "Every reason, status, split, usage figure, and Counter count "
            "below is a prediction from the plan arithmetic; the runner "
            "stops on the first receipt that disagrees with it."),
    }


def preview_call(rpc, step, override=None, gas_limit=None, max_fee=None):
    c = cfg()
    data = encode_context(
        SEL["preview"], c["accounts"][step["sender"]], step["nonce"],
        gas_limit if gas_limit is not None else step["gasLimit"],
        max_fee if max_fee is not None else step["maxFeePerGas"],
        step["to"], step["value"], step["data"], step["payerData"],
    )
    params = [{"from": c["accounts"][step["sender"]], "to": c["policy"],
               "data": data}, "latest"]
    if override:
        params.append(override)
    out = rpc.try_call("eth_call", params)
    if "error" in out:
        return {"error": out["error"]}
    w = words_of(out["result"])
    if len(w) != 10:
        return {"error": f"preview answered {len(w)} words, FairShare answers 10"}
    return {
        "allowed": bool(int(w[0], 16)), "reason": reason_text(w[1]),
        "upfrontCostWei": int(w[2], 16), "fromFloorWei": int(w[3], 16),
        "fromSurplusWei": int(w[4], 16), "floorRemainingWei": int(w[5], 16),
        "surplusSenderRemainingWei": int(w[6], 16),
        "surplusBucketRemainingWei": int(w[7], 16),
        "transactions": int(w[8], 16), "enrolled": bool(int(w[9], 16)),
    }


def estimate(rpc, tx, override=None):
    params = [tx, "latest"]
    if override:
        params.append(override)
    out = rpc.try_call("eth_estimateGas", params)
    if "error" in out:
        return {"error": str(out["error"])[:300]}
    return {"gas": int(out["result"], 16)}


def _usage_from_words(w):
    return {"epoch": w[0], "enrolled": bool(w[1]), "floorSpentWei": w[2],
            "floorRemainingWei": w[3], "surplusSpentWei": w[4],
            "transactions": w[5], "bucket": w[6],
            "surplusBucketRemainingWei": w[7]}


def usage_now(rpc, label):
    c = cfg()
    out = rpc.call("eth_call", [{
        "to": c["policy"],
        "data": SEL["usageOf"] + word(c["campaignId"]) + addr_word(c["accounts"][label])},
        "latest"])
    return _usage_from_words([int(x, 16) for x in words_of(out)])


def campaign_now(rpc):
    c = cfg()
    out = rpc.call("eth_call", [{
        "to": c["policy"], "data": SEL["campaigns"] + word(c["campaignId"])}, "latest"])
    w = words_of(out)
    n = [int(x, 16) for x in w]
    return {"signer": "0x" + w[0][-40:], "active": bool(n[1]), "epoch": n[2],
            "generation": n[3], "floorWei": n[4], "surplusPerBucketWei": n[5],
            "surplusPerSenderWei": n[6], "maxSenders": n[7], "enrolled": n[8],
            "maxTransactionsPerSender": n[9], "bucketCount": n[10]}


def counter_now(rpc):
    return as_int(rpc.call(
        "eth_call", [{"to": cfg()["counter"], "data": SEL["count"]}, "latest"]))


def read_state(rpc):
    c = cfg()
    policy, cid = c["policy"], c["campaignId"]
    calls = [
        ("eth_chainId", []), ("eth_blockNumber", []), ("eth_gasPrice", []),
        ("eth_getBlockByNumber", ["latest", False]),
        ("eth_getCode", [policy, "latest"]),
        ("eth_getCode", [c["counter"], "latest"]),
        ("eth_getCode", [c["registry"], "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["paused"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["owner"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["pendingOwner"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["expectedChainId"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["registry"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["maxGasLimitPerTx"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["maxUpfrontCostPerTx"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["campaignCount"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["campaigns"] + word(cid)}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["vaultStatus"]}, "latest"]),
        ("eth_call", [{"to": c["registry"], "data": SEL["lockedBalanceOf"] + addr_word(policy)}, "latest"]),
        ("eth_call", [{"to": c["registry"], "data": SEL["maxGasPriceOf"] + addr_word(policy)}, "latest"]),
        ("eth_call", [{"to": c["registry"], "data": SEL["withdrawalOf"] + addr_word(policy)}, "latest"]),
        ("eth_call", [{"to": c["counter"], "data": SEL["count"]}, "latest"]),
        ("eth_call", [{"to": policy, "data": SEL["voucherRevoked"] + word(cid)
                       + addr_word(c["accounts"]["A"]) + word(1)}, "latest"]),
    ]
    for label in "ABC":
        a = c["accounts"][label]
        calls += [
            ("eth_getBalance", [a, "latest"]),
            ("eth_getTransactionCount", [a, "latest"]),
            ("eth_getTransactionCount", [a, "pending"]),
            ("eth_call", [{"to": policy,
                           "data": SEL["usageOf"] + word(cid) + addr_word(a)}, "latest"]),
        ]
    out = rpc.batch(calls)
    for (m, _), o in zip(calls, out):
        if "error" in o:
            raise RuntimeError(f"{m} error: {o['error']}")
    r = [o["result"] for o in out]
    block = r[3]
    camp = words_of(r[15]); cn = [int(x, 16) for x in camp]
    vault = [int(x, 16) for x in words_of(r[16])]
    withdrawal = [int(x, 16) for x in words_of(r[19])]
    state = {
        "chainId": int(r[0], 16), "blockNumber": int(r[1], 16),
        "gasPriceWei": int(r[2], 16),
        "baseFeePerGasWei": int(block["baseFeePerGas"], 16) if block.get("baseFeePerGas") else None,
        "codeBytes": {"policy": (len(r[4]) - 2) // 2, "counter": (len(r[5]) - 2) // 2,
                      "registry": (len(r[6]) - 2) // 2},
        "paused": bool(as_int(r[7])),
        "owner": "0x" + words_of(r[8])[0][-40:],
        "pendingOwner": "0x" + words_of(r[9])[0][-40:],
        "expectedChainId": as_int(r[10]),
        "registryWired": "0x" + words_of(r[11])[0][-40:],
        "maxGasLimitPerTx": as_int(r[12]),
        "maxUpfrontCostPerTxWei": as_int(r[13]),
        "campaignCount": as_int(r[14]),
        "campaign": {"signer": "0x" + camp[0][-40:], "active": bool(cn[1]),
                     "epoch": cn[2], "generation": cn[3], "floorWei": cn[4],
                     "surplusPerBucketWei": cn[5], "surplusPerSenderWei": cn[6],
                     "maxSenders": cn[7], "enrolled": cn[8],
                     "maxTransactionsPerSender": cn[9], "bucketCount": cn[10]},
        "vaultStatus": {"lockedWei": vault[0], "maxGasPriceWei": vault[1],
                        "pendingExitWei": vault[2], "exitReadyBlock": vault[3],
                        "withdrawDelayBlocks": vault[4]},
        "registryLockedWei": as_int(r[17]),
        "registryCapWei": as_int(r[18]),
        "withdrawal": {"amountWei": withdrawal[0], "readyBlock": withdrawal[1]},
        "counterCount": as_int(r[20]),
        "aVoucherRevoked": bool(as_int(r[21])),
        "accounts": {},
    }
    i = 22
    for label in "ABC":
        state["accounts"][label] = {
            "address": c["accounts"][label],
            "balanceWei": int(r[i], 16), "nonce": int(r[i + 1], 16),
            "pendingNonce": int(r[i + 2], 16),
            "usage": _usage_from_words([int(x, 16) for x in words_of(r[i + 3])]),
        }
        i += 4
    return state


def static_problems(state):
    """Chain facts that must hold at the start and at every resume point."""
    c = cfg()
    p = []
    if state["chainId"] != CHAIN_ID:
        p.append(f"chainId {state['chainId']} is not {CHAIN_ID}")
    if state["expectedChainId"] != CHAIN_ID:
        p.append("the policy was not built for this chain")
    if any(not n for n in state["codeBytes"].values()):
        p.append(f"a configured address holds no code: {state['codeBytes']}")
    if state["registryWired"].lower() != c["registry"].lower():
        p.append("the policy is wired to a different registry")
    if state["owner"].lower() != c["accounts"]["A"].lower():
        p.append("policy owner is not account A")
    if int(state["pendingOwner"], 16) != 0:
        p.append("an ownership transfer is pending")
    if state["registryCapWei"] != REGISTRY_CAP_EXPECTED:
        p.append(f"registry cap {state['registryCapWei']} is not exactly 2 gwei")
    if state["withdrawal"]["amountWei"] != 0:
        p.append("a registry exit is pending; sponsorship would be refused")
    if state["maxGasLimitPerTx"] != GAS_CAP or state["maxUpfrontCostPerTxWei"] != TX_COST_CAP:
        p.append("policy gas or cost cap differs from the plan")
    if state["campaignCount"] != c["campaignCount"]:
        p.append(f"campaign count is {state['campaignCount']}, "
                 f"the configuration names {c['campaignCount']}")
    camp = state["campaign"]
    if not camp["active"]:
        p.append("the evidence campaign is switched off")
    if camp["signer"].lower() != c["campaignSigner"].lower():
        p.append("the evidence campaign signer is not the configured backend")
    for field, want in EVIDENCE_CAMPAIGN.items():
        if camp[field] != want:
            p.append(f"evidence campaign {field} is {camp[field]}, "
                     f"the exact-boundary plan wants {want}")
    if camp["generation"] != 1:
        p.append(f"campaign generation is {camp['generation']}; every "
                 "voucher in this plan was issued at generation 1")
    # The base fee binds, never eth_gasPrice: Atlantic suggests 10 gwei and
    # settles at the base fee, and these envelopes sign 1.2. If the base
    # fee ever rises above the smallest signed fee, the plan is repriced
    # before anything runs, because repricing moves every reservation.
    if state["baseFeePerGasWei"] is None:
        p.append("the node reports no base fee; fees cannot be checked")
    elif state["baseFeePerGasWei"] > BASE_FEE_SIGNED:
        p.append(f"base fee {state['baseFeePerGasWei']} wei is above the "
                 f"signed {BASE_FEE_SIGNED}; replan fees and budgets first")
    return p


def lock_problem(state):
    if state["registryLockedWei"] < MIN_LOCKED_WEI:
        return [
            f"locked {state['registryLockedWei'] / WEI} PROS is below the "
            f"{MIN_LOCKED_WEI / WEI} PROS safety floor (water level 40 PROS "
            "at the 2 gwei cap, 41 requested)"
        ]
    return []


def preflight_problems(state, for_broadcast):
    p = static_problems(state)
    camp = state["campaign"]
    if camp["epoch"] != 1 or camp["enrolled"] != 0:
        p.append(f"campaign epoch {camp['epoch']} with {camp['enrolled']} "
                 "enrolled; the plan starts at epoch 1 with both slots open")
    if state["aVoucherRevoked"]:
        p.append("A's ping voucher is already revoked; F1 could not run")
    for label in "ABC":
        a = state["accounts"][label]
        usage = a["usage"]
        if usage["enrolled"] or usage["floorSpentWei"] or usage["surplusSpentWei"] \
                or usage["transactions"]:
            p.append(f"{label} already has usage in epoch {camp['epoch']}; "
                     "the exact-boundary arithmetic in this plan no longer holds")
        if usage["surplusBucketRemainingWei"] != EVIDENCE_CAMPAIGN["surplusPerBucketWei"]:
            p.append("the surplus bucket is not whole at the start")
            break
    for label in "ABC":
        a = state["accounts"][label]
        if a["nonce"] != a["pendingNonce"]:
            p.append(f"{label} has pending transactions")
    if for_broadcast:
        if not state["paused"]:
            p.append("policy is already unpaused; this plan starts from paused")
        p += lock_problem(state)
    return p


def cost_table(steps, state):
    rows = []
    for s in steps:
        upfront = s["gasLimit"] * s["maxFeePerGas"]
        rows.append({
            "id": s["id"], "sender": s["sender"], "kind": s["kind"],
            "gasLimit": s["gasLimit"], "maxFeePerGasWei": s["maxFeePerGas"],
            "upfrontWei": upfront, "valueWei": s["value"],
            "feePayer": s["feePayer"], "voucher": s["voucher"],
            "withinTxCostCap": upfront <= TX_COST_CAP if s["kind"] == "sponsored" else None,
            "withinRegistryCap": s["maxFeePerGas"] <= REGISTRY_CAP_EXPECTED,
        })
    sufficiency = {}
    for label in "ABC":
        balance = state["accounts"][label]["balanceWei"]
        sender_paid = [r for r in rows if r["sender"] == label and r["feePayer"] == "sender"]
        worst = sum(r["upfrontWei"] + r["valueWei"] for r in sender_paid)
        # Sequential admission under the harshest reading: every sender-paid
        # step burns its whole gas limit at its whole max fee, in order, and
        # every sponsored envelope must also clear admission for its full
        # upfront before the sponsor is even asked.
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
            "balanceWei": balance, "senderPaidWorstCaseWei": worst,
            "headroomWei": balance - worst,
            "coversSenderPaidWorstCase": balance >= worst,
            "sequentialAdmissionOk": admission_ok, "sequentialDetail": detail,
        }
    return rows, sufficiency


def write_predictions(path, steps, initial_counter):
    """Publish the predictions, fsynced, and never quietly replace them."""
    doc = predictions(steps, initial_counter)
    if path.exists():
        existing = json.loads(path.read_text())
        if existing != doc:
            raise RuntimeError(
                f"{path} already holds different predictions. Predictions "
                "are published before a run, never edited into agreement "
                "with one: inspect the file, and only a newly approved "
                "plan may name a new prediction file.")
        return doc
    with open(path, "w") as fh:
        fh.write(json.dumps(doc, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return doc


def dry_run(rpc, out_path, predictions_path=None):
    state = read_state(rpc)
    problems = preflight_problems(state, for_broadcast=False)
    broadcast_blockers = preflight_problems(state, for_broadcast=True)
    steps = build_plan({k: state["accounts"][k]["nonce"] for k in "ABC"})
    rows, sufficiency = cost_table(steps, state)
    initial = state["counterCount"]

    simulations = []
    for index, s in enumerate(steps):
        entry = {"id": s["id"], "title": s["title"], "kind": s["kind"]}
        if s["kind"] == "admin":
            entry["estimateGas"] = estimate(rpc, {
                "from": cfg()["accounts"]["A"], "to": cfg()["policy"],
                "data": s["data"]})
            entry["note"] = ("Estimate is against live state. Revoking and "
                             "turning the epoch cost the same whenever they run.")
        else:
            before = expected_model(steps, index, initial)
            override = state_override(dict(before, paused=False))
            entry["livePreview"] = preview_call(rpc, s)
            entry["simulatedPreview"] = preview_call(rpc, s, override)
            entry["expectedPreview"] = expected_preview(s, before)
            entry["simulationMatchesExactly"] = (
                entry["simulatedPreview"] == entry["expectedPreview"])
            willpay_data = encode_context(
                SEL["willPay"], cfg()["accounts"][s["sender"]], s["nonce"],
                s["gasLimit"], s["maxFeePerGas"], s["to"], s["value"],
                s["data"], s["payerData"])
            entry["willPayEstimateGas"] = estimate(
                rpc, {"from": cfg()["accounts"][s["sender"]],
                      "to": cfg()["policy"], "data": willpay_data}, override)
            if s["data"] == SEL["ping"]:
                entry["targetEstimateGas"] = estimate(
                    rpc, {"from": cfg()["accounts"][s["sender"]],
                          "to": cfg()["counter"], "data": s["data"]})
        simulations.append(entry)

    report = {
        "mode": "dry", "chainId": CHAIN_ID, "rpcUrl": cfg()["rpcUrl"],
        "configSource": cfg()["source"], "policy": cfg()["policy"],
        "campaignId": cfg()["campaignId"],
        "checkedAtUnix": int(time.time()), "state": state,
        "preflightProblems": problems,
        "broadcastBlockersRightNow": broadcast_blockers,
        "waterLevelWei": WATER_LEVEL_WEI, "minLockedWei": MIN_LOCKED_WEI,
        "evidenceCampaign": EVIDENCE_CAMPAIGN,
        "plan": steps,
        # No prediction document in a dry report on purpose. The formal
        # prediction file names nonces and the starting Counter count and
        # is a commitment with a timestamp, written fresh before an
        # approved broadcast or when --predictions is asked for by name.
        # A dry report that quietly carried one would blur exactly the
        # line the evidence depends on.
        "predictionsFile": None,
        "costTable": rows, "balanceSufficiency": sufficiency,
        "simulations": simulations, "signerGate": signer_gate_status(),
        "transactionsSent": 0,
    }
    if predictions_path is not None:
        write_predictions(predictions_path, steps, initial)
        report["predictionsFile"] = str(predictions_path)
    out_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def signer_gate_status():
    return {
        "adapterConfigured": bool(os.environ.get("QUOTAGUARD_SIGNER_CMD", "")),
        "encoderModule": "the Pharos starter kit 0x53 encoder (Apache-2.0)",
        "note": (
            "The same adapter contract as the QuotaPolicy runner: one JSON "
            "request on stdin, only raw and hash on stdout, sponsored steps "
            "through the starter kit 0x53 encoder, owner steps ordinary "
            "type 2, all three pack accounts validated by public address "
            "after preflight and before the confirmation prompt, the one "
            "named account rechecked at signing time. The one difference "
            "is payerData: sponsored requests carry the 384 voucher bytes "
            "from the configuration, and the adapter passes them into the "
            "envelope untouched. The campaign backend key that signed the "
            "vouchers is never asked for here; vouchers are public, "
            "sender-bound bytes issued before the run. The lock floor and "
            "the typed confirmation still stand in front."
        ),
    }


def run_adapter(request):
    cmd = os.environ.get("QUOTAGUARD_SIGNER_CMD", "")
    if not cmd:
        raise RuntimeError(
            "Signer adapter gate: QUOTAGUARD_SIGNER_CMD is not set. "
            "No transaction was signed or sent. See FAIRSHARE_RUNBOOK.md.")
    if not PACK_PATH:
        raise RuntimeError(
            "Signer adapter gate: QUOTAGUARD_PACK_PATH is not set. "
            "No transaction was signed or sent. See FAIRSHARE_RUNBOOK.md.")
    proc = subprocess.run(cmd, shell=True, input=json.dumps(request),
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"signer adapter failed: {proc.stderr[:400]}")
    return json.loads(proc.stdout)


def validate_pack_with_adapter():
    """All three pack addresses, before the prompt and any transaction."""
    accounts = cfg()["accounts"]
    out = run_adapter({
        "chainId": CHAIN_ID, "kind": "validatePack", "packPath": PACK_PATH,
        "expectedAddresses": accounts,
    })
    addresses = out.get("addresses") or {}
    if out.get("validated") is not True or any(
            (addresses.get(label) or "").lower() != accounts[label].lower()
            for label in "ABC"):
        raise RuntimeError(
            "Pack validation did not return all three expected public "
            "addresses. Nothing was signed or sent.")
    return {label: addresses[label] for label in "ABC"}


def sign_with_adapter(step):
    c = cfg()
    request = {
        "chainId": CHAIN_ID, "kind": step["kind"], "account": step["sender"],
        # Pinned by kind in the adapter too: owner steps are EIP-1559
        # type 2, never legacy, and sponsored steps are the 0x53 envelope.
        "txType": 2 if step["kind"] == "admin" else 0x53,
        "expectedAddress": c["accounts"][step["sender"]],
        "packPath": PACK_PATH, "nonce": step["nonce"],
        "gasLimit": step["gasLimit"], "maxFeePerGasWei": str(step["maxFeePerGas"]),
        "maxPriorityFeePerGasWei": str(TIP), "to": step["to"],
        "valueWei": str(step["value"]), "data": step["data"],
        "payer": c["policy"] if step["kind"] == "sponsored" else None,
        "payerData": step["payerData"],
    }
    signed = run_adapter(request)
    if not signed.get("raw") or not signed.get("hash"):
        raise RuntimeError("signer adapter must return raw and hash")
    return signed


def chain_snapshot(rpc):
    """Everything a receipt is judged against, read in one place."""
    c = cfg()
    return {
        "paused": bool(as_int(rpc.call(
            "eth_call", [{"to": c["policy"], "data": SEL["paused"]}, "latest"]))),
        "campaign": campaign_now(rpc),
        "aVoucherRevoked": bool(as_int(rpc.call("eth_call", [{
            "to": c["policy"], "data": SEL["voucherRevoked"]
            + word(c["campaignId"]) + addr_word(c["accounts"]["A"]) + word(1)},
            "latest"]))),
        "counterCount": counter_now(rpc),
        "usage": {label: usage_now(rpc, label) for label in "ABC"},
        "balancesWei": {label: int(rpc.call(
            "eth_getBalance", [c["accounts"][label], "latest"]), 16) for label in "ABC"},
    }


def _model_matches_snapshot(model, snap):
    camp = snap["campaign"]
    return (
        snap["paused"] == model["paused"]
        and camp["epoch"] == model["epoch"]
        and camp["generation"] == model["generation"]
        and camp["enrolled"] == model["enrolled"]
        and snap["aVoucherRevoked"] == model["aVoucherRevoked"]
        and snap["counterCount"] == model["counterCount"]
        and snap["usage"] == model["usage"])


def verify_receipt(rpc, step, tx_hash, before, expected, preview_before=None):
    """Fetch the receipt twice and check it against the prediction.

    Status, sender, target, transaction type, the payer the node reports,
    BudgetReserved and SenderEnrolled presence with the exact split, the
    sender delta, and the whole chain snapshot after the step: pause,
    campaign epoch, generation and enrollment, the revocation flag, the
    Counter count, and usage of all three senders, floor, surplus, bucket,
    and count, asserted against the plan arithmetic rather than recorded
    and hoped over. The reason lives in the live preview taken immediately
    before the send, because a decline writes no log by design; that
    preview is checked here again, field by field.
    """
    c = cfg()
    model_before, model_after = expected
    receipt = rpc.call("eth_getTransactionReceipt", [tx_hash])
    again = rpc.call("eth_getTransactionReceipt", [tx_hash])
    tx = rpc.call("eth_getTransactionByHash", [tx_hash])
    checks = {"receiptStable": receipt == again}
    checks["status"] = int(receipt["status"], 16) == step["expectedStatus"]
    checks["from"] = receipt["from"].lower() == c["accounts"][step["sender"]].lower()
    checks["to"] = (receipt.get("to") or "").lower() == step["to"].lower()
    payer_reported = [x for x in ((tx or {}).get("payer"), receipt.get("payer")) if x]
    reserved = None
    if step["kind"] == "sponsored":
        checks["type0x53"] = receipt.get("type") == "0x53" or (tx or {}).get("type") == "0x53"
        # Atlantic reports the payer on both the transaction and the
        # receipt for a 0x53 envelope, checked live against the earlier
        # ChallengeSponsor receipts. At least one must be present and
        # every reported payer must be this policy.
        checks["payerIsPolicy"] = bool(payer_reported) and all(
            x.lower() == c["policy"].lower() for x in payer_reported)
        want_preview = expected_preview(step, model_before)
        checks["previewReasonExact"] = (
            preview_before is not None and preview_before == want_preview)
        logs = [l for l in receipt.get("logs", [])
                if l["address"].lower() == c["policy"].lower()
                and l["topics"] and l["topics"][0].lower() == BUDGET_RESERVED_TOPIC]
        checks["budgetReservedLog"] = bool(logs) == step["expectedApproved"]
        enrolled_logs = [l for l in receipt.get("logs", [])
                         if l["address"].lower() == c["policy"].lower()
                         and l["topics"]
                         and l["topics"][0].lower() == SENDER_ENROLLED_TOPIC]
        first_approval = (step["expectedApproved"]
                          and not model_before["usage"][step["sender"]]["enrolled"])
        checks["senderEnrolledLog"] = bool(enrolled_logs) == first_approval
        if logs:
            topics = logs[0]["topics"]
            w = [int(x, 16) for x in words_of(logs[0]["data"])]
            # Indexed: campaign, sender, target. Data: selector, epoch,
            # upfront, floor part, surplus part, transactions.
            reserved = {"campaignId": int(topics[1], 16),
                        "sender": "0x" + topics[2][-40:],
                        "target": "0x" + topics[3][-40:],
                        "selector": "0x" + words_of(logs[0]["data"])[0][:8],
                        "epoch": w[1], "upfrontCostWei": w[2],
                        "fromFloorWei": w[3], "fromSurplusWei": w[4],
                        "transactions": w[5]}
            checks["reservedSplitExact"] = (
                reserved["campaignId"] == c["campaignId"]
                and reserved["sender"].lower() == c["accounts"][step["sender"]].lower()
                and reserved["target"].lower() == c["counter"].lower()
                and reserved["selector"].lower() == step["data"][:10].lower()
                and reserved["epoch"] == model_after["epoch"]
                and reserved["upfrontCostWei"] == want_preview["upfrontCostWei"]
                and reserved["fromFloorWei"] == want_preview["fromFloorWei"]
                and reserved["fromSurplusWei"] == want_preview["fromSurplusWei"]
                and reserved["transactions"]
                == model_after["usage"][step["sender"]]["transactions"])
    else:
        checks["type2"] = receipt.get("type") == "0x2" or (tx or {}).get("type") == "0x2"
    after = chain_snapshot(rpc)
    delta = after["balancesWei"][step["sender"]] - before["balancesWei"][step["sender"]]
    if step["feePayer"] == "sponsor":
        checks["senderDeltaZero"] = delta == 0
    else:
        checks["senderPaidGas"] = delta < 0
    # Nobody else's wallet may move either: an unrelated transfer mid-run
    # would otherwise hide inside a later delta.
    checks["otherBalancesStill"] = all(
        after["balancesWei"][label] == before["balancesWei"][label]
        for label in "ABC" if label != step["sender"])
    checks["stateBeforeMatchesPlan"] = _model_matches_snapshot(model_before, before)
    checks["stateAfterMatchesPlan"] = _model_matches_snapshot(model_after, after)
    return {
        "hash": tx_hash, "receipt": receipt, "transaction": tx,
        "gasUsed": int(receipt["gasUsed"], 16),
        "effectiveGasPriceWei": int(receipt.get("effectiveGasPrice", "0x0"), 16),
        "senderDeltaWei": delta, "before": before, "after": after,
        "previewBefore": preview_before, "payerReported": payer_reported,
        "budgetReserved": reserved, "checks": checks,
        "allChecksPassed": all(checks.values()),
    }


UNCLEAR_STATUSES = {"signed", "submitted", "send-error",
                    "unknown-timeout", "unknown-transport"}


def save_evidence(evidence_path, evidence):
    """Write the state file and fsync it before anything else happens."""
    done = [r["id"] for r in evidence.get("steps", []) if r.get("status") == "verified"]
    evidence["completedSteps"] = done
    plan = evidence.get("plan") or []
    evidence["nextStep"] = plan[len(done)]["id"] if len(done) < len(plan) else None
    with open(evidence_path, "w") as fh:
        fh.write(json.dumps(evidence, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def typed_confirmation(phrase):
    typed = input(f"Type {phrase} to continue: ").strip()
    if typed != phrase:
        raise RuntimeError("Confirmation did not match. Nothing was sent.")


def base_fee_now(rpc):
    block = rpc.call("eth_getBlockByNumber", ["latest", False])
    return int(block["baseFeePerGas"], 16) if block.get("baseFeePerGas") else None


def execute_steps(rpc, evidence, evidence_path, steps, start, resign_record=None):
    """Run steps[start:] one at a time. Shared by broadcast and resume.

    resign_record is the one unclear step a resume may re-sign, and only
    after the chain showed no receipt, no transaction, and the account
    nonce still at that step. Signing is deterministic, so the re-signed
    hash must equal the hash already on disk; a different hash stops the
    run, because that would be a different transaction.
    """
    initial_counter = evidence["stateBefore"]["counterCount"]

    def save():
        save_evidence(evidence_path, evidence)

    for index in range(start, len(steps)):
        step = steps[index]
        model_before = expected_model(steps, index, initial_counter)
        model_after = expected_model(steps, index + 1, initial_counter)
        preview_before = None
        if step["kind"] == "sponsored":
            preview_before = preview_call(rpc, step)
            want = expected_preview(step, model_before)
            if preview_before != want:
                evidence["stopped"] = {"at": step["id"], "livePreview": preview_before,
                                       "predictedPreview": want}
                save()
                raise RuntimeError(
                    f"{step['id']}: live preview {preview_before} does not "
                    f"equal the prediction {want}. Stopped before sending. "
                    "Fix the cause, then continue with --resume; verified "
                    "steps are never repeated.")
        fee = base_fee_now(rpc)
        if fee is None or fee > step["maxFeePerGas"]:
            evidence["stopped"] = {"at": step["id"], "baseFeePerGasWei": fee}
            save()
            raise RuntimeError(
                f"{step['id']}: base fee {fee} is above the signed "
                f"{step['maxFeePerGas']}. Stopped before signing; resume "
                "when the base fee is back under the plan, never by "
                "quietly raising a fee and moving a reservation.")
        resigning = resign_record is not None and index == start
        if resigning:
            record, before = resign_record, resign_record["before"]
            preview_before = record.get("previewBefore", preview_before)
            if chain_snapshot(rpc) != before:
                raise RuntimeError(
                    f"{step['id']}: the chain moved since the unclear send, "
                    "so re-signing is no longer provably the same step. "
                    "Resolve by hand from the recorded hash.")
        else:
            before = chain_snapshot(rpc)
            if not _model_matches_snapshot(model_before, before):
                evidence["stopped"] = {"at": step["id"], "before": before,
                                       "expectedBefore": model_before}
                save()
                raise RuntimeError(
                    f"{step['id']}: the chain before the step does not match "
                    f"the plan ({before} against {model_before}). Stopped "
                    "before signing.")
        signed = sign_with_adapter(step)
        if resigning:
            if signed["hash"].lower() != record["hash"].lower():
                record["resignHashMismatch"] = signed["hash"]
                save()
                raise RuntimeError(
                    f"{step['id']}: re-signing produced a different hash "
                    "than the one on disk, so it is not provably the same "
                    "transaction. Nothing was sent; resolve by hand.")
            record["status"] = "signed"
            record["resignedAtUnix"] = int(time.time())
        else:
            record = {"id": step["id"], "title": step["title"], "plan": step,
                      "before": before, "previewBefore": preview_before,
                      "hash": signed["hash"], "status": "signed"}
            evidence["steps"].append(record)
        save()  # hash is on disk, fsynced, before the network sees the bytes
        try:
            sent = rpc.try_call(SEND_METHOD, [signed["raw"]])
        except RuntimeError as exc:  # transport, never retried for a send
            record["status"] = "unknown-transport"
            record["sendTransportError"] = str(exc)
            save()
            raise RuntimeError(
                f"{step['id']}: {exc}. The recorded hash may still land. "
                "Continue with --resume, which checks the chain first and "
                "never repeats a step that has a receipt.")
        if "error" in sent:
            message = str(sent["error"]).lower()
            if any(x in message for x in ("already known", "already exists",
                                          "known transaction")):
                record["sendNote"] = f"node already knew the transaction: {sent['error']}"
            else:
                record["status"] = "send-error"
                record["sendError"] = sent["error"]
                save()
                raise RuntimeError(
                    f"{step['id']}: send returned {sent['error']}. The outcome "
                    "may still be inclusion, so the run stops and this step is "
                    "never resent automatically. Continue with --resume.")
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
                "stopped without resending. Continue with --resume.")
        record["verification"] = verify_receipt(
            rpc, step, signed["hash"], before, (model_before, model_after),
            preview_before)
        record["status"] = "verified" if record["verification"]["allChecksPassed"] else "mismatch"
        save()
        if record["status"] != "verified":
            raise RuntimeError(
                f"{step['id']}: receipt checks failed "
                f"{record['verification']['checks']}. Stopped. A mismatch "
                "is never resumed automatically; see the recovery list in "
                "FAIRSHARE_RUNBOOK.md.")
        print(f"{step['id']} verified  {signed['hash']}")
    evidence["stateAfter"] = read_state(rpc)
    evidence["completedAtUnix"] = int(time.time())
    save()
    print(f"Evidence written to {evidence_path}")
    return evidence


def check_remaining_balances(steps, state):
    rows, sufficiency = cost_table(steps, state)
    for label, s in sufficiency.items():
        if not (s["coversSenderPaidWorstCase"] and s["sequentialAdmissionOk"]):
            raise RuntimeError(f"Balance check failed for {label}: {s}")
    return rows, sufficiency


def _print_plan(steps, state):
    for s in steps:
        print(f"  {s['id']} {s['sender']} gas {s['gasLimit']} "
              f"maxFee {s['maxFeePerGas']} wei  {s['title']}")
    print(f"Policy {cfg()['policy']} campaign {cfg()['campaignId']}. "
          f"Locked: {state['registryLockedWei'] / WEI} PROS at a 2 gwei cap. "
          "One transaction at a time, stop on any surprise.")


def broadcast(rpc, evidence_path, predictions_path):
    if evidence_path.exists():
        raise RuntimeError(
            f"{evidence_path} already exists. Inspect it first, then "
            "continue with --resume; a step with a receipt is never "
            "repeated and an unclear step is resolved from its hash.")
    state = read_state(rpc)
    problems = preflight_problems(state, for_broadcast=True)
    if problems:
        raise RuntimeError("Preflight refused the run:\n- " + "\n- ".join(problems))
    steps = build_plan({k: state["accounts"][k]["nonce"] for k in "ABC"})
    rows, _ = check_remaining_balances(steps, state)
    # Predictions on disk and fsynced before the prompt, before the pack
    # file is opened, and long before the first byte reaches the network.
    doc = write_predictions(predictions_path, steps, state["counterCount"])
    print(f"Predictions published to {predictions_path}: "
          f"{len(doc['steps'])} steps, every reason and wei figure named.")
    # All three pack accounts, before the confirmation prompt and before
    # any transaction. Preflight ran first, so a short lock still refuses
    # the run before the pack file is ever opened.
    pack_addresses = validate_pack_with_adapter()
    print("Pack validated, public addresses only:")
    for label in "ABC":
        print(f"  {label} {pack_addresses[label]}")
    print("Plan, in order:")
    _print_plan(steps, state)
    typed_confirmation("BROADCAST FAIRSHARE 688689")
    evidence = {"mode": "broadcast", "chainId": CHAIN_ID,
                "policy": cfg()["policy"], "campaignId": cfg()["campaignId"],
                "configSource": cfg()["source"],
                "predictionsFile": str(predictions_path), "predictions": doc,
                "startedAtUnix": int(time.time()), "stateBefore": state,
                "packValidatedAddresses": pack_addresses,
                "plan": steps, "costTable": rows, "steps": []}
    save_evidence(evidence_path, evidence)
    return execute_steps(rpc, evidence, evidence_path, steps, 0)


def analyze_evidence(evidence):
    """Pure state-file reading: the plan, the verified prefix, one unclear.

    Records must be an exact prefix of the plan, field by field, voucher
    bytes included. Only the last record may be unclear, and a mismatch is
    a hard stop, because a receipt that failed its checks needs a human,
    not a resume.
    """
    if (evidence.get("policy") or "").lower() != cfg()["policy"].lower() \
            or evidence.get("campaignId") != cfg()["campaignId"]:
        raise RuntimeError(
            "the state file belongs to a different policy or campaign than "
            "the configuration; refusing to resume across deployments")
    steps = evidence.get("plan") or []
    if [s["id"] for s in steps] != [f"F{i}" for i in range(15)]:
        raise RuntimeError("the state file does not hold the fifteen-step plan")
    for step in steps:
        if step["kind"] == "sponsored" \
                and step["payerData"] != cfg()["vouchers"][step["voucher"]]:
            raise RuntimeError(
                f"{step['id']}: the recorded voucher bytes differ from the "
                "configuration; refusing to guess which voucher was spent")
    records = evidence.get("steps") or []
    if len(records) > len(steps):
        raise RuntimeError("state file holds more step records than the plan")
    fields = ("id", "kind", "sender", "to", "data", "value", "gasLimit",
              "maxFeePerGas", "nonce", "voucher", "payerData")
    done, unclear = 0, None
    for index, record in enumerate(records):
        step = steps[index]
        recorded = record.get("plan") or {}
        if record.get("id") != step["id"] or any(
                recorded.get(f) != step[f] for f in fields):
            raise RuntimeError(
                f"state file record {index} does not match plan step "
                f"{step['id']}; refusing to guess")
        status = record.get("status")
        if status == "verified":
            if unclear is not None:
                raise RuntimeError("a verified step follows an unclear one")
            done += 1
        elif status in UNCLEAR_STATUSES:
            if index != len(records) - 1:
                raise RuntimeError("an unclear step is not the last record")
            if not record.get("hash") or not record.get("before"):
                raise RuntimeError(f"{step['id']}: unclear record lacks hash or before-state")
            unclear = record
        elif status == "mismatch":
            raise RuntimeError(
                f"{step['id']}: the receipt failed its checks "
                f"{(record.get('verification') or {}).get('checks')}. A "
                "mismatch is never resumed automatically; work the "
                "recovery list in FAIRSHARE_RUNBOOK.md by hand.")
        else:
            raise RuntimeError(f"{step['id']}: unknown record status {status!r}")
    return steps, done, unclear


def resume_state_problems(state, steps, done, evidence):
    """The chain must sit exactly at the resume point, or nothing runs."""
    p = static_problems(state) + lock_problem(state)
    model = expected_model(steps, done, evidence["stateBefore"]["counterCount"])
    camp = state["campaign"]
    if state["paused"] != model["paused"]:
        p.append(f"paused is {state['paused']}, the resume point wants {model['paused']}")
    if (camp["epoch"], camp["generation"], camp["enrolled"]) != (
            model["epoch"], model["generation"], model["enrolled"]):
        p.append(f"campaign epoch/generation/enrolled is "
                 f"{camp['epoch']}/{camp['generation']}/{camp['enrolled']}, the "
                 f"resume point wants {model['epoch']}/{model['generation']}/"
                 f"{model['enrolled']}")
    if state["aVoucherRevoked"] != model["aVoucherRevoked"]:
        p.append("the revocation flag is not at the resume point")
    if state["counterCount"] != model["counterCount"]:
        p.append(f"Counter is {state['counterCount']}, the resume point "
                 f"wants {model['counterCount']}")
    for label in "ABC":
        a = state["accounts"][label]
        if a["usage"] != model["usage"][label]:
            p.append(f"{label} usage {a['usage']} is not the resume point "
                     f"{model['usage'][label]}")
        want_nonce = evidence["stateBefore"]["accounts"][label]["nonce"] + sum(
            1 for s in steps[:done] if s["sender"] == label)
        if a["nonce"] != want_nonce:
            p.append(f"{label} nonce is {a['nonce']}, the resume point wants {want_nonce}")
        if a["pendingNonce"] != a["nonce"]:
            p.append(f"{label} has pending transactions")
    return p


def resume(rpc, evidence_path, allow_resign=False):
    if not evidence_path.exists():
        raise RuntimeError(f"{evidence_path} does not exist; there is nothing to resume")
    evidence = json.loads(evidence_path.read_text())
    steps, done, unclear = analyze_evidence(evidence)
    if done == len(steps) and unclear is None:
        print(f"All {len(steps)} steps are already verified. Nothing to send.")
        return evidence
    # Verified steps are re-read from the chain and never repeated.
    for record in evidence["steps"][:done]:
        receipt = rpc.call("eth_getTransactionReceipt", [record["hash"]])
        step = record["plan"]
        if not receipt or int(receipt["status"], 16) != step["expectedStatus"] \
                or receipt["from"].lower() != cfg()["accounts"][step["sender"]].lower() \
                or (receipt.get("to") or "").lower() != step["to"].lower():
            raise RuntimeError(
                f"{step['id']}: the recorded verified hash no longer reads "
                "back as planned; refusing to continue on a broken record")
    resign = None
    if unclear is not None:
        step = steps[done]
        receipt = rpc.call("eth_getTransactionReceipt", [unclear["hash"]])
        if receipt:
            # It landed after all. Verify it in full against the plan and
            # the before-state on disk, then move on without any resend.
            initial = evidence["stateBefore"]["counterCount"]
            unclear["verification"] = verify_receipt(
                rpc, step, unclear["hash"], unclear["before"],
                (expected_model(steps, done, initial),
                 expected_model(steps, done + 1, initial)),
                unclear.get("previewBefore"))
            unclear["status"] = ("verified" if unclear["verification"]["allChecksPassed"]
                                 else "mismatch")
            unclear["recoveredAtUnix"] = int(time.time())
            save_evidence(evidence_path, evidence)
            if unclear["status"] != "verified":
                raise RuntimeError(
                    f"{step['id']}: the unclear transaction landed but "
                    f"failed its checks {unclear['verification']['checks']}. "
                    "Work the recovery list in FAIRSHARE_RUNBOOK.md by hand.")
            print(f"{step['id']} had landed; verified from its receipt, not resent")
            done += 1
            unclear = None
            if done == len(steps):
                evidence["stateAfter"] = read_state(rpc)
                evidence["completedAtUnix"] = int(time.time())
                save_evidence(evidence_path, evidence)
                print(f"All {len(steps)} steps verified. Nothing left to send.")
                return evidence
        else:
            tx = rpc.call("eth_getTransactionByHash", [unclear["hash"]])
            if tx:
                raise RuntimeError(
                    f"{step['id']}: the recorded transaction is known to the "
                    "node but has no receipt yet. Wait for it, then resume; "
                    "sending anything else from this account would queue "
                    "behind or fight its nonce.")
            if not allow_resign:
                raise RuntimeError(
                    f"{step['id']}: no receipt and no transaction for the "
                    "recorded hash. If the resume-point checks below would "
                    "pass, the send almost certainly never landed, but "
                    "re-signing still needs the explicit "
                    "--allow-resign-unclear flag. Signing is deterministic "
                    "and the re-signed hash must equal the recorded one.")
            resign = unclear
    state = read_state(rpc)
    problems = resume_state_problems(state, steps, done, evidence)
    if problems:
        raise RuntimeError("Resume refused, the chain is not at the recorded "
                           "point:\n- " + "\n- ".join(problems))
    check_remaining_balances(steps[done:], state)
    pack_addresses = validate_pack_with_adapter()
    print("Pack validated, public addresses only:")
    for label in "ABC":
        print(f"  {label} {pack_addresses[label]}")
    print(f"Verified already, never repeated: "
          f"{[s['id'] for s in steps[:done]] or 'none'}")
    if resign is not None:
        print(f"{steps[done]['id']} was unclear with no receipt and no "
              "transaction on chain; it will be re-signed only if the "
              "hash comes back identical.")
    print(f"Remaining, in order: {[s['id'] for s in steps[done:]]}")
    _print_plan(steps[done:], state)
    typed_confirmation("RESUME FAIRSHARE 688689")
    if evidence.get("stopped"):
        evidence.setdefault("recoveryLog", []).append(
            {"stopped": evidence.pop("stopped"), "resumedAtUnix": int(time.time())})
    evidence.setdefault("recoveryLog", []).append(
        {"resumedAtUnix": int(time.time()), "fromStep": steps[done]["id"],
         "resignUnclear": bool(resign)})
    save_evidence(evidence_path, evidence)
    return execute_steps(rpc, evidence, evidence_path, steps, done, resign)


def campaign_params():
    """The deployment numbers, from the runner that will judge them."""
    return {
        "policyConstructor": {
            "registry": DEFAULT_REGISTRY, "expectedChainId": CHAIN_ID,
            "maxGasLimitPerTx": GAS_CAP, "maxUpfrontCostPerTxWei": TX_COST_CAP,
            "note": "Deploys paused. Cap before lock, lock before unpause.",
        },
        "registryCapWei": REGISTRY_CAP_EXPECTED,
        "waterLevelWei": WATER_LEVEL_WEI, "minLockedWei": MIN_LOCKED_WEI,
        "lockToAskWei": 41 * WEI,
        "evidenceCampaign": dict(
            EVIDENCE_CAMPAIGN,
            commitmentWei=(EVIDENCE_CAMPAIGN["floorWei"] * EVIDENCE_CAMPAIGN["maxSenders"]
                           + EVIDENCE_CAMPAIGN["surplusPerBucketWei"]
                           * EVIDENCE_CAMPAIGN["bucketCount"]),
            note=("createCampaign(signer, floorWei, surplusPerBucketWei, "
                  "surplusPerSenderWei, maxSenders, maxTransactionsPerSender, "
                  "bucketCount). The signer is the campaign backend key, "
                  "separate from the owner. This campaign is small on "
                  "purpose so its boundaries are reachable exactly; the "
                  "product-sized campaign beside it is sized by the SDK "
                  "planner and is not touched by this runner beyond the "
                  "campaign count.")),
        "vouchersToIssue": voucher_specs(),
        "voucherNote": (
            "Issue all five with the SDK issueVoucher once the policy "
            "address exists, campaign id and Counter as deployed, and put "
            "the payerData bytes in the configuration file. The epoch 2 "
            "voucher is issued before the run on purpose."),
        "envelope": {"gasLimit": ENVELOPE_GAS, "ordinaryMaxFeeWei": BASE_FEE_SIGNED,
                     "straddleMaxFeeWei": STRADDLE_FEE,
                     "smallestOverMaxFeeWei": SMALLEST_OVER_FEE,
                     "adminGasLimit": ADMIN_GAS, "adminMaxFeeWei": ADMIN_FEE},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--broadcast", action="store_true",
                    help="send transactions; default is a read-only dry run")
    ap.add_argument("--resume", action="store_true",
                    help="continue the recorded state file; verified steps "
                         "are re-read from the chain and never repeated")
    ap.add_argument("--allow-resign-unclear", action="store_true",
                    help="with --resume only: re-sign the one unclear step "
                         "if the chain has no receipt and no transaction "
                         "for it, and only if the hash is identical")
    ap.add_argument("--validate-pack", action="store_true",
                    help="derive and compare all three pack public "
                         "addresses through the adapter; no RPC, no signing")
    ap.add_argument("--campaign-params", action="store_true",
                    help="print the exact deployment and evidence campaign "
                         "numbers this plan is built on; no config, no RPC")
    ap.add_argument("--config", default=None,
                    help="deployment record JSON (policy address, campaign, "
                         "vouchers); default $FAIRSHARE_CONFIG or "
                         "live-evidence/fairshare-deployment.json")
    ap.add_argument("--out", default=None, help="output JSON path")
    ap.add_argument("--predictions", default=None,
                    help="prediction JSON path, written before any send")
    args = ap.parse_args()
    if sum((args.broadcast, args.resume, args.validate_pack, args.campaign_params)) > 1:
        raise RuntimeError("choose one of --broadcast, --resume, --validate-pack, "
                           "--campaign-params")
    if args.allow_resign_unclear and not args.resume:
        raise RuntimeError("--allow-resign-unclear only means anything with --resume")
    if args.campaign_params:
        print(json.dumps(campaign_params(), indent=2))
        return
    load_config(args.config)
    predictions_path = (Path(args.predictions) if args.predictions
                        else HERE / "fairshare-predictions.json")
    if args.validate_pack:
        addresses = validate_pack_with_adapter()
        for label in "ABC":
            print(f"{label} {addresses[label]}  match")
        print("Pack validation passed: 3 of 3 public addresses. "
              "Nothing was signed or sent.")
        return
    if args.broadcast or args.resume:
        rpc = Rpc(cfg()["rpcUrl"], allow_broadcast=True)
        out = Path(args.out) if args.out else HERE / "fairshare-evidence-live.json"
        if args.resume:
            resume(rpc, out, allow_resign=args.allow_resign_unclear)
        else:
            broadcast(rpc, out, predictions_path)
        return
    rpc = Rpc(cfg()["rpcUrl"], allow_broadcast=False)
    out = Path(args.out) if args.out else HERE / "fairshare-dry-run-report.json"
    report = dry_run(rpc, out, predictions_path if args.predictions else None)
    s = report["state"]
    print(f"Dry run only. Transactions sent: 0. Report: {out}")
    print(f"Chain {s['chainId']} block {s['blockNumber']} paused {s['paused']} "
          f"campaign {cfg()['campaignId']} epoch {s['campaign']['epoch']} "
          f"enrolled {s['campaign']['enrolled']} "
          f"locked {s['registryLockedWei'] / WEI} PROS "
          f"cap {s['registryCapWei'] / GWEI:.0f} gwei counter {s['counterCount']} "
          f"base fee {s['baseFeePerGasWei']} wei")
    for label in "ABC":
        a = s["accounts"][label]
        print(f"  {label} {a['balanceWei'] / WEI:.15f} PHRS nonce {a['nonce']} "
              f"enrolled {a['usage']['enrolled']}")
    print("Preflight problems:", report["preflightProblems"] or "none")
    print("Broadcast blockers right now:")
    for b in report["broadcastBlockersRightNow"]:
        print("  -", b)
    for sim in report["simulations"]:
        if "simulatedPreview" in sim:
            print(f"  {sim['id']} simulated {sim['simulatedPreview'].get('reason')} "
                  f"exact match {sim['simulationMatchesExactly']} "
                  f"willPayGas {sim['willPayEstimateGas']}")
        else:
            print(f"  {sim['id']} admin estimate {sim['estimateGas']}")
    print("Signer adapter configured:", report["signerGate"]["adapterConfigured"])


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        sys.exit(1)
