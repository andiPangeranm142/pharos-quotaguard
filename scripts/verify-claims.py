#!/usr/bin/env python3
"""Assert every checkable claim the README makes, in one command.

    python3 scripts/verify-claims.py

Read-only, standard library only, no key. It reads the deployed
QuotaPolicy, SponsorRegistry and Counter fresh from Atlantic, refetches
the deployment and configuration receipts named in
deployments/atlantic-2026-12-11.json, hashes the runtime code at the
policy address, derives the selectors from their signatures, and counts
the Foundry tests in this tree. Any mismatch exits 1.

Scope, stated plainly: the status claims are the ones the README makes
today (paused, locked 0, zero usage). The day the organizer lock lands
and the live run executes, those lines must fail here until the README
and this script are rewritten with the new receipts. That failure is
the point: documentation cannot quietly drift away from the chain.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pharos_rpc import (  # noqa: E402
    ACCOUNTS, CHAIN_ID, CONTEXT_TYPE, COUNTER, GWEI, POLICY, REGISTRY,
    Checks, Rpc, addr_word, as_int, keccak256, preview, selector, view,
    words_of,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ints(hexdata):
    return [int(w, 16) for w in words_of(hexdata)]


def address_of(hexdata):
    return "0x" + words_of(hexdata)[0][-40:]


def main():
    rpc = Rpc()
    c = Checks()
    record = json.load(open(os.path.join(ROOT, "deployments", "atlantic-2026-12-11.json")))
    readme = open(os.path.join(ROOT, "README.md")).read()

    c.check("chain ID", as_int(rpc.call("eth_chainId")), CHAIN_ID)
    c.check("policy address in deployment record",
            record["quotaPolicy"]["address"], POLICY)
    for label, value in [("policy", POLICY), ("Counter", COUNTER),
                         ("registry", REGISTRY)] + list(ACCOUNTS.items()):
        c.check(f"README names the {label} address", value in readme, True)

    code = rpc.call("eth_getCode", [POLICY, "latest"])
    raw = bytes.fromhex(code[2:])
    c.check("QuotaPolicy runtime bytes", len(raw), 8688)
    c.check("QuotaPolicy runtime code hash", "0x" + keccak256(raw).hex(),
            "0xfcd15142cec5271064a20c8eafd30fc1904eeef2bba1b9c290f86034be1117ad")
    c.check("code hash matches deployment record",
            "0x" + keccak256(raw).hex(), record["quotaPolicy"]["runtimeCodeHash"])
    c.check("Counter has code",
            len(bytes.fromhex(rpc.call("eth_getCode", [COUNTER, "latest"])[2:])) > 0, True)
    c.check("Counter count", ints(view(rpc, COUNTER, "count()"))[0], 1)

    c.check("willPay selector derives from its signature",
            selector(f"willPay({CONTEXT_TYPE})"), "0x1e0cf379")
    c.check("ping selector", selector("ping()"), "0x5c36b186")
    c.check("pingOrRevert selector", selector("pingOrRevert(bool)"), "0x3f8977bf")

    c.check("owner is A", address_of(view(rpc, POLICY, "owner()")),
            ACCOUNTS["A"].lower())
    c.check("pending owner is zero", ints(view(rpc, POLICY, "pendingOwner()"))[0], 0)
    c.check("registry immutable", address_of(view(rpc, POLICY, "registry()")),
            REGISTRY.lower())
    c.check("expected chain ID immutable",
            ints(view(rpc, POLICY, "expectedChainId()"))[0], CHAIN_ID)
    c.check("paused", bool(ints(view(rpc, POLICY, "paused()"))[0]), True)
    c.check("current epoch", ints(view(rpc, POLICY, "currentEpoch()"))[0], 1)
    c.check("gas cap per transaction",
            ints(view(rpc, POLICY, "maxGasLimitPerTx()"))[0], 300_000)
    c.check("worst-case fee cap per transaction, wei",
            ints(view(rpc, POLICY, "maxUpfrontCostPerTx()"))[0], 6 * 10**15)

    budgets = {"A": 2 * 10**16, "B": 10**16, "C": 0}
    for label in "ABC":
        a = ACCOUNTS[label]
        rule = ints(view(rpc, POLICY, "senderRules(address)", addr_word(a)))
        c.check(f"sender {label} allowed", bool(rule[0]), label in "AB")
        c.check(f"sender {label} budget, wei", rule[1], budgets[label])
        c.check(f"sender {label} transactions per epoch", rule[2],
                25 if label in "AB" else 0)
        usage = ints(view(rpc, POLICY, "usageOf(address)", addr_word(a)))
        c.check(f"sender {label} usage (epoch, spent, remaining, count)",
                usage, [1, 0, budgets[label], 0])

    c.check("Counter is an allowed target",
            bool(ints(view(rpc, POLICY, "allowedTarget(address)", addr_word(COUNTER)))[0]), True)
    c.check("the policy itself is not a target",
            bool(ints(view(rpc, POLICY, "allowedTarget(address)", addr_word(POLICY)))[0]), False)
    for sig, want in [("ping()", True), ("pingOrRevert(bool)", True)]:
        sel = selector(sig)[2:].ljust(64, "0")
        c.check(f"selector {sig} allowed on Counter",
                bool(ints(view(rpc, POLICY, "allowedSelector(address,bytes4)",
                               addr_word(COUNTER) + sel))[0]), want)
    c.check("selector 0xdeadbeef not allowed on Counter",
            bool(ints(view(rpc, POLICY, "allowedSelector(address,bytes4)",
                           addr_word(COUNTER) + "deadbeef".ljust(64, "0")))[0]), False)

    c.check("registry gas-price cap for the policy, wei",
            ints(view(rpc, REGISTRY, "maxGasPriceOf(address)", addr_word(POLICY)))[0],
            20 * GWEI)
    c.check("registry locked balance, wei",
            ints(view(rpc, REGISTRY, "lockedBalanceOf(address)", addr_word(POLICY)))[0], 0)
    c.check("pending registry exit (amount, ready block)",
            ints(view(rpc, REGISTRY, "withdrawalOf(address)", addr_word(POLICY))), [0, 0])
    c.check("registry withdraw delay, blocks",
            ints(view(rpc, REGISTRY, "getWithdrawDelayBlocks()"))[0], 256)
    c.check("live preview answers PAUSED", preview(rpc, "B")["reason"], "PAUSED")

    deploy = record["quotaPolicy"]
    receipt = rpc.call("eth_getTransactionReceipt", [deploy["deployTx"]])
    c.check("deploy receipt status", receipt["status"], "0x1")
    c.check("deploy block", as_int(receipt["blockNumber"]), deploy["deployBlock"])
    c.check("deploy gas used", as_int(receipt["gasUsed"]), deploy["deployGasUsed"])
    c.check("deploy created the policy",
            (receipt.get("contractAddress") or "").lower(), POLICY.lower())
    c.check("deployer is A", receipt["from"].lower(), ACCOUNTS["A"].lower())
    for step in record["configurationTransactions"]:
        r = rpc.call("eth_getTransactionReceipt", [step["hash"]])
        c.check(f"configuration receipt ok: {step['step'][:52]}",
                [r["status"], as_int(r["blockNumber"])], ["0x1", step["block"]])

    tests = 0
    for name in sorted(os.listdir(os.path.join(ROOT, "test"))):
        if name.endswith(".sol"):
            found = len(re.findall(r"\bfunction test",
                                   open(os.path.join(ROOT, "test", name)).read()))
            tests += found
            print(f"      {name}: {found} tests")
    c.check("Foundry tests in this tree", tests, 28)
    c.check("README states the honest status",
            "No sponsored" in readme and "paused" in readme, True)

    c.finish("VERIFY CLAIMS")


if __name__ == "__main__":
    main()
