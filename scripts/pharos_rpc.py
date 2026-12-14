"""Shared read-only helpers for the QuotaGuard jury scripts.

Standard library only, so every script that imports this module runs from
a clean clone with nothing installed beyond Python 3. The RPC client
refuses any method outside a read-only whitelist before it touches the
network: nothing here can send a transaction.
"""

import json
import os
import time
import urllib.request

RPC_URL = os.environ.get("PHAROS_RPC_URL", "https://atlantic.dplabs-internal.com")
CHAIN_ID = 688689
POLICY = "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05"
FAIRSHARE = "0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD"
REGISTRY = "0x6971878d08a820dcd2ac83a879752788ade4f6c5"
COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d"
CHALLENGE_SPONSOR = "0xfa219F1493D5ee63cEbC266327E40F0A299D431B"
ACCOUNTS = {
    "A": "0xeC7C73F62887D5945E03Aa657f379897a43C22e7",
    "B": "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa",
    "C": "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d",
}
GWEI = 10**9

READ_ONLY_METHODS = {
    "eth_chainId", "eth_blockNumber", "eth_gasPrice", "eth_getBlockByNumber",
    "eth_getBalance", "eth_getTransactionCount", "eth_getStorageAt",
    "eth_getCode", "eth_call", "eth_estimateGas", "eth_getTransactionByHash",
    "eth_getTransactionReceipt",
}


class Rpc:
    def __init__(self, url=RPC_URL):
        self.url = url

    def call(self, method, params=None):
        if method not in READ_ONLY_METHODS:
            raise RuntimeError(f"RPC method not permitted here: {method}")
        body = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}
        ).encode()
        last = None
        for attempt in range(6):
            try:
                req = urllib.request.Request(
                    self.url, data=body, headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.load(resp)
                if "error" in data:
                    raise RuntimeError(f"{method} error: {data['error']}")
                return data["result"]
            except RuntimeError:
                raise
            except Exception as exc:  # transport only; RPC errors stay visible
                last = exc
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"RPC transport failed after retries: {last}")

    def call_batch(self, calls):
        """Many read-only calls in one request; results in call order.

        The public RPC answers a JSON-RPC batch array, which keeps a
        fifty-receipt refetch to a handful of requests instead of fifty
        round trips against a rate limited endpoint. Same whitelist,
        same retry discipline, and any per-call error stays visible.
        """
        for method, _params in calls:
            if method not in READ_ONLY_METHODS:
                raise RuntimeError(f"RPC method not permitted here: {method}")
        body = json.dumps([
            {"jsonrpc": "2.0", "id": i + 1, "method": method,
             "params": params or []}
            for i, (method, params) in enumerate(calls)
        ]).encode()
        last = None
        for attempt in range(6):
            try:
                req = urllib.request.Request(
                    self.url, data=body,
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.load(resp)
                by_id = {entry["id"]: entry for entry in data}
                results = []
                for i, (method, _params) in enumerate(calls):
                    entry = by_id[i + 1]
                    if "error" in entry:
                        raise RuntimeError(f"{method} error: {entry['error']}")
                    results.append(entry["result"])
                return results
            except RuntimeError:
                raise
            except Exception as exc:  # transport only; RPC errors stay visible
                last = exc
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"RPC transport failed after retries: {last}")


# --- Keccak-256 (the EVM hash, not NIST SHA3) in pure Python -------------

_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_RHO = [
    [0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56], [27, 20, 39, 8, 14],
]
_MASK = (1 << 64) - 1


def _rot(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(state):
    for rc in _RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20]
             for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rot(c[(x + 1) % 5], 1) for x in range(5)]
        state = [state[i] ^ d[i % 5] for i in range(25)]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rot(state[x + 5 * y], _RHO[x][y])
        state = [b[i] ^ ((~b[(i % 5 + 1) % 5 + 5 * (i // 5)]) & b[(i % 5 + 2) % 5 + 5 * (i // 5)])
                 & _MASK for i in range(25)]
        state[0] ^= rc
    return state


def keccak256(data: bytes) -> bytes:
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate:
        padded.append(0)
    padded[-1] |= 0x80
    state = [0] * 25
    for off in range(0, len(padded), rate):
        block = padded[off:off + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], "little")
        state = _keccak_f(state)
    return b"".join(state[i].to_bytes(8, "little") for i in range(4))


def selector(signature):
    return "0x" + keccak256(signature.encode())[:4].hex()


def topic(signature):
    return "0x" + keccak256(signature.encode()).hex()


# --- ABI bits the scripts need ---------------------------------------------

CONTEXT_TYPE = "(uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes)"


def word(value):
    return format(int(value), "064x")


def addr_word(address):
    return address[2:].lower().rjust(64, "0")


def words_of(hexdata):
    h = hexdata[2:] if hexdata.startswith("0x") else hexdata
    return [h[i:i + 64] for i in range(0, len(h), 64) if h[i:i + 64]]


def as_int(hexdata):
    return int(hexdata, 16) if hexdata and hexdata != "0x" else 0


def encode_context(sel, sender, nonce, gas_limit, max_fee, to, value, data_hex,
                   payer_data="0x", chain_id=CHAIN_ID):
    """ABI-encode a preview/willPay PaymentContext (8 fields, one call)."""
    def tail(hex_bytes):
        h = hex_bytes[2:]
        return word(len(h) // 2) + (h.ljust(((len(h) + 63) // 64) * 64, "0") if h else "")

    call_elem = addr_word(to) + word(value) + word(0x60) + tail(data_hex)
    calls = word(1) + word(0x20) + call_elem
    payer = tail(payer_data)
    head = 8 * 32
    ctx = (
        word(chain_id) + addr_word(sender) + word(nonce) + word(gas_limit)
        + word(max_fee) + word(0)
        + word(head) + word(head + len(calls) // 2)
        + calls + payer
    )
    return sel + word(0x20) + ctx


def preview(rpc, sender_label, gas_limit=200_000, max_fee=10 * GWEI, to=COUNTER,
            value=0, data=None, ctx_sender=None, payer_data="0x", override=None,
            nonce=0):
    """Call the deployed preview() from the real sender address.

    With no override this reads live state. With an override the changed
    slots exist inside that single eth_call only; chain state never moves.
    """
    sender = ACCOUNTS[sender_label]
    call_data = encode_context(
        selector(f"preview({CONTEXT_TYPE})"),
        ctx_sender or sender, nonce, gas_limit, max_fee, to, value,
        data or selector("ping()"), payer_data=payer_data,
    )
    params = [{"from": sender, "to": POLICY, "data": call_data}, "latest"]
    if override:
        params.append(override)
    w = words_of(rpc.call("eth_call", params))
    return {
        "allowed": bool(int(w[0], 16)),
        "reason": bytes.fromhex(w[1]).rstrip(b"\x00").decode("ascii", "replace"),
        "upfrontCostWei": int(w[2], 16),
        "spentWei": int(w[3], 16),
        "remainingWei": int(w[4], 16),
        "transactions": int(w[5], 16),
    }


# QuotaPolicy storage layout, from the deployed source: 0 owner,
# 1 pendingOwner with paused packed at byte offset 20, 2 currentEpoch,
# 3 maxGasLimitPerTx, 4 maxUpfrontCostPerTx, 5 senderRules, 6 _usage,
# 7 allowedTarget, 8 allowedSelector. _usage[sender] starts at
# keccak256(abi.encode(sender, 6)); epoch, spentWei, transactions follow
# in consecutive slots. The scripts derive the slots instead of trusting
# a copied constant, and the overridden spend coming back exact in the
# preview answer is what confirms the layout on every run.


def usage_base_slot(address):
    return int.from_bytes(
        keccak256(bytes.fromhex(addr_word(address) + word(6))), "big")


def state_override(epoch=1, usage=None, unpaused=True):
    """Override pause, epoch and per-sender usage inside a simulation only."""
    diff = {}
    if unpaused:
        # Slot 1 holds pendingOwner (zero on chain) plus paused at offset 20.
        diff["0x" + word(1)] = "0x" + word(0)
    diff["0x" + word(2)] = "0x" + word(epoch)
    for label, (u_epoch, spent, txs) in (usage or {}).items():
        base = usage_base_slot(ACCOUNTS[label])
        diff["0x" + word(base)] = "0x" + word(u_epoch)
        diff["0x" + word(base + 1)] = "0x" + word(spent)
        diff["0x" + word(base + 2)] = "0x" + word(txs)
    return {POLICY: {"stateDiff": diff}}


def view(rpc, to, signature, args=""):
    return rpc.call("eth_call", [{"to": to, "data": selector(signature) + args}, "latest"])


class Checks:
    """Collect PASS/FAIL lines and fail hard at the end if any failed."""

    def __init__(self):
        self.rows = []

    def check(self, name, got, want):
        ok = got == want
        self.rows.append((ok, name, got, want))
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {got!r}" + ("" if ok else f"  (expected {want!r})"))
        return ok

    def finish(self, label):
        failed = [r for r in self.rows if not r[0]]
        print(f"\n{label}: {len(self.rows) - len(failed)}/{len(self.rows)} checks passed")
        if failed:
            raise SystemExit(1)
