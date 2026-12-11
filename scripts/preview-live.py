#!/usr/bin/env python3
"""Boundary checks against the deployed QuotaPolicy, the predecessor policy.

    python3 scripts/preview-live.py

SIMULATION, labelled as such. The first check reads the live pause flag
and proves the live preview agrees with it, whatever the day has done:
PAUSED while the policy is paused, a rule answer once a lock and an
unpause have landed. Every later case is one eth_call to the deployed
contract with a state override that clears the pause slot and sets the
epoch and per-sender usage the case needs, inside that single call only,
so the boundary set stays exact before the evidence run, after it, and
on the day itself, instead of going red because usage honestly moved. No transaction is
sent, no key is read, on-chain state never changes, and no receipt is
claimed. What runs is the deployed bytecode itself, at its real address,
with its real rules: the same _evaluate function willPay uses.

Cases: clean ALLOW, unlisted sender, gas cap at 300000 and 300001,
budget at the exact remainder and one wei above it, exhausted budget,
1 wei of value, foreign selector, foreign target, a payerData spoof,
a sender mismatch, the transaction-count limit, the per-transaction
fee cap, and the lazy epoch reset. Exit code 1 on any mismatch.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pharos_rpc import (  # noqa: E402
    ACCOUNTS, COUNTER, GWEI, POLICY, Checks, Rpc, addr_word, preview,
    selector, state_override, view, word, words_of,
)

PING = selector("ping()")
REVERT = selector("pingOrRevert(bool)") + word(1)


def main():
    rpc = Rpc()
    c = Checks()
    print(f"QuotaPolicy {POLICY} on Atlantic, read-only eth_call only\n")

    paused = bool(int(words_of(view(rpc, POLICY, "paused()"))[0], 16))
    live = preview(rpc, "B")
    print(f"      live state: {'paused' if paused else 'unpaused'}, B preview {live['reason']}")
    c.check("live state, no override: B ping() agrees with the pause flag",
            live["reason"] == "PAUSED" if paused else live["reason"] != "PAUSED", True)

    # Usage zeroed inside the override, not assumed zero on chain: after a
    # real run these slots hold real spend, and the cases below are about
    # the rules, so each case states the whole state it judges.
    fresh = state_override(usage={label: (1, 0, 0) for label in "ABC"})
    cases = []

    def case(name, want, **kw):
        override = kw.pop("override", fresh)
        got = preview(rpc, kw.pop("sender", "B"), override=override, **kw)
        c.check(name, got["reason"], want)
        cases.append(got)
        return got

    got = case("simulated unpaused: B ping(), 200000 gas, 10 gwei", "ALLOW")
    c.check("  worst-case reservation is gasLimit * maxFee",
            got["upfrontCostWei"], 200_000 * 10 * GWEI)
    c.check("  B remaining budget before it", got["remainingWei"], 10**16)
    case("A pingOrRevert(true) is approved (revert is the target's business)",
         "ALLOW", sender="A", data=REVERT, gas_limit=250_000)
    case("C, never allowlisted", "SENDER_NOT_ALLOWED", sender="C")

    case("gas cap exact: 300000", "ALLOW", gas_limit=300_000)
    case("gas cap plus one: 300001", "GAS_CAP_EXCEEDED", gas_limit=300_001)

    # B has spent 0.0055 of 0.01 in this simulated state, so the exact
    # remainder is 0.0045. 250000 gas at 18 gwei lands on it to the wei
    # with a realistic envelope; one wei above it needs a 1-gas shape a
    # node would refuse before the policy saw it, which is why that twin
    # is preview evidence and is labelled that way.
    near = state_override(usage={"B": (1, 55 * 10**14, 2)})
    got = case("budget exact: 250000 gas at 18 gwei spends the last 0.0045",
               "ALLOW", override=near, gas_limit=250_000, max_fee=18 * GWEI)
    c.check("  overridden spend read back exact", got["spentWei"], 55 * 10**14)
    c.check("  reservation is the whole remainder", got["upfrontCostWei"], 45 * 10**14)
    case("budget plus 1 wei (preview-only 1-gas shape)", "QUOTA_EXCEEDED",
         override=near, gas_limit=1, max_fee=45 * 10**14 + 1)
    spent_all = state_override(usage={"B": (1, 10**16, 3)})
    case("budget exhausted: next ping()", "QUOTA_EXCEEDED",
         override=spent_all, gas_limit=120_000)

    case("value tampered to 1 wei", "NONZERO_VALUE", sender="A", value=1)
    case("foreign selector 0xdeadbeef", "SELECTOR_NOT_ALLOWED", data="0xdeadbeef")
    case("foreign target (the policy itself)", "TARGET_NOT_ALLOWED", to=POLICY)
    case("calldata shorter than a selector", "DATA_TOO_SHORT", data="0x5c36")
    case("C spoofs A inside payerData", "SENDER_NOT_ALLOWED", sender="C",
         payer_data="0x" + addr_word(ACCOUNTS["A"]) + word(1))
    case("C sends a context that names A as sender", "SENDER_MISMATCH",
         sender="C", ctx_sender=ACCOUNTS["A"])

    case("per-transaction fee cap exact: 300000 at 20 gwei is 0.006",
         "ALLOW", gas_limit=300_000, max_fee=20 * GWEI)
    case("per-transaction fee cap plus 1 wei (preview-only shape)",
         "TX_COST_CAP_EXCEEDED", gas_limit=1, max_fee=6 * 10**15 + 1)
    counted = state_override(usage={"B": (1, 0, 25)})
    case("transaction count at the limit: 25 used", "TX_COUNT_EXCEEDED",
         override=counted)
    counted24 = state_override(usage={"B": (1, 0, 24)})
    case("transaction count one below: 24 used", "ALLOW", override=counted24)

    # Lazy reset: usage slots still hold a spent epoch 1, the epoch reads
    # 2, and the same sender is approved against a fresh budget.
    turned = state_override(epoch=2, usage={"B": (1, 10**16, 3)})
    got = case("epoch turned: spent epoch 1 slots are ignored", "ALLOW",
               override=turned, gas_limit=250_000)
    c.check("  fresh epoch spend reads 0", got["spentWei"], 0)
    c.check("  fresh epoch remainder is the full budget", got["remainingWei"], 10**16)

    print("\nSimulation only: pause, epoch, and usage were set inside eth_call "
          "overrides.\nChain state never changed and no transaction was sent; "
          "the live state is the one printed at the top.")
    c.finish("PREVIEW LIVE")


if __name__ == "__main__":
    main()
