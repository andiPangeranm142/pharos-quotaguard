#!/usr/bin/env python3
"""Boundary checks against the deployed FairSharePolicy, to the wei.

    python3 scripts/preview-fairshare-live.py

SIMULATION, labelled as such, plus one honest live read. The first check
reads the live pause flag and proves the live preview for a real standing
voucher agrees with it, whatever the day has done. Every later case is one
eth_call to the deployed contract at its real address, with the exact plan
state for that step set inside a state override: pause, campaign epoch,
generation and enrollment, the packed usage and bucket slots, and the
revocation flag. Chain state never changes, no transaction is sent, no key
is read, and no receipt is claimed.

The twelve sponsored cases are the evidence plan itself, imported from
live-evidence/fairshare_live_evidence.py rather than copied, so this script
and the runner can never disagree about a number: the voucher success, the
clean control, the floor and surplus straddle, the smallest expressible
step above the exact remainder declined whole before the remainder itself
passes, the exhausted decline, the floor nobody else could spend, a genuine
voucher arriving to a full campaign, the revert shape, a revoked voucher,
a stale epoch, and the fresh epoch. Each simulated preview is asserted
field by field against the plan arithmetic, zeros included. Two hostile
cases close it: empty payerData, and a voucher with one signature byte
flipped. Because every case states its whole state, the set stays exact
before the lock, on the day it lands, and after the run, instead of going
red because usage honestly moved. Exit code 1 on any mismatch.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "live-evidence"))
import fairshare_live_evidence as fs  # noqa: E402
from pharos_rpc import Checks  # noqa: E402


def main():
    config = fs.load_config(None)
    rpc = fs.Rpc(config["rpcUrl"])          # read-only whitelist, no broadcast
    c = Checks()
    print(f"FairSharePolicy {config['policy']} on Atlantic, read-only eth_call only\n")

    chain = int(rpc.call("eth_chainId"), 16)
    c.check("chain ID", chain, fs.CHAIN_ID)
    paused = bool(int(fs.words_of(rpc.call("eth_call", [
        {"to": config["policy"], "data": fs.SEL["paused"]}, "latest"]))[0], 16))

    # Nonces only ride inside the context the contract judges; the plan
    # arithmetic does not depend on them, so zeros keep this script exact
    # on any day, including after the real run has spent real nonces.
    steps = fs.build_plan({label: 0 for label in "ABC"})
    sponsored = [(i, s) for i, s in enumerate(steps) if s["kind"] == "sponsored"]

    live = fs.preview_call(rpc, sponsored[0][1])
    print(f"      live state: {'paused' if paused else 'unpaused'}, "
          f"A evidence voucher preview {live.get('reason')}")
    c.check("live state, no override: preview agrees with the pause flag",
            live.get("reason") == "PAUSED" if paused
            else live.get("reason") not in (None, "PAUSED"), True)

    for index, step in sponsored:
        before = fs.expected_model(steps, index, 1)
        override = fs.state_override(dict(before, paused=False))
        got = fs.preview_call(rpc, step, override)
        want = fs.expected_preview(step, before)
        c.check(f"{step['id']} {step['title'][:64]}: {want['reason']}, field by field",
                got, want)

    # Hostile payerData against the fresh state, same override as F1.
    index, first = sponsored[0]
    before = fs.expected_model(steps, index, 1)
    override = fs.state_override(dict(before, paused=False))
    empty = dict(first, payerData="0x")
    c.check("empty payerData declines, never reverts",
            fs.preview_call(rpc, empty, override).get("reason"), "VOUCHER_MALFORMED")
    voucher = bytearray(bytes.fromhex(first["payerData"][2:]))
    voucher[9 * 32 + 31] ^= 1               # one byte of r, the signature itself
    forged = dict(first, payerData="0x" + voucher.hex())
    c.check("a voucher with one signature byte flipped",
            fs.preview_call(rpc, forged, override).get("reason"),
            "VOUCHER_SIGNATURE_INVALID")
    borrowed = dict(first, sender="B")      # B presenting A's standing voucher
    c.check("another sender presenting A's voucher",
            fs.preview_call(rpc, borrowed, override).get("reason"),
            "VOUCHER_SENDER_MISMATCH")

    print("\nSimulation only: pause, epoch, enrollment, usage, bucket, and the "
          "revocation\nflag were set inside eth_call overrides. Chain state never "
          "changed and no\ntransaction was sent; the live state is the one printed "
          "at the top.")
    c.finish("PREVIEW FAIRSHARE LIVE")


if __name__ == "__main__":
    main()
