#!/usr/bin/env python3
"""Assert every checkable claim the README makes, in one command.

    python3 scripts/verify-claims.py

Read-only, standard library only, no key. It reads FairSharePolicy (the
contract this entry asks to have judged, and it is funded), the earlier
QuotaPolicy beside it, SponsorRegistry, and the Counter fresh from
Atlantic, refetches every deployment and configuration receipt named in
deployments/atlantic-2026-12-12.json and deployments/atlantic-2026-12-11.json,
hashes the runtime code at both policy addresses, derives the selectors
from their signatures, and counts the Foundry tests in this tree. Any
mismatch exits 1.

Scope, stated plainly, in two kinds of claim. Static claims are asserted
exactly and forever: addresses, runtime code and its hash, wiring, caps,
campaign amounts to the wei, commitments, rules, and every receipt.
Dynamic state is read, printed, and checked for consistency instead of
being pinned to the day this file was written: pause flag, locked
balance, epochs, enrollment, usage, and the Counter count. A lock
landing, an unpause, or the evidence run itself must never turn this
script red for the stale reason that yesterday the balance was 0; what
does turn it red is a state the contracts and the plan cannot explain,
such as a policy unpaused with nothing locked, usage above a floor or a
budget, enrollment above the slots, or a live preview that disagrees
with the pause flag. The dated snapshot (paused, locked 0, zero usage at
the read-back block) lives in the deployment record, where a date
belongs.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pharos_rpc import (  # noqa: E402
    ACCOUNTS, CHAIN_ID, CONTEXT_TYPE, COUNTER, FAIRSHARE, GWEI, POLICY,
    REGISTRY, Checks, Rpc, addr_word, as_int, encode_context, keccak256,
    preview, selector, view, word, words_of,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ints(hexdata):
    return [int(w, 16) for w in words_of(hexdata)]


def address_of(hexdata):
    return "0x" + words_of(hexdata)[0][-40:]


def fairshare_preview(rpc, voucher):
    """The deployed FairShare preview() for A's standing evidence voucher,
    asked from A, exactly as the node would ask it."""
    data = encode_context(
        selector(f"preview({CONTEXT_TYPE})"), ACCOUNTS["A"], 0, 250_000,
        1_200_000_000, COUNTER, 0, selector("ping()"), payer_data=voucher)
    w = words_of(rpc.call("eth_call", [
        {"from": ACCOUNTS["A"], "to": FAIRSHARE, "data": data}, "latest"]))
    return {
        "words": len(w), "allowed": bool(int(w[0], 16)),
        "reason": bytes.fromhex(w[1]).rstrip(b"\x00").decode("ascii", "replace"),
    }


def main():
    rpc = Rpc()
    c = Checks()
    record = json.load(open(os.path.join(ROOT, "deployments", "atlantic-2026-12-12.json")))
    earlier = json.load(open(os.path.join(ROOT, "deployments", "atlantic-2026-12-11.json")))
    vouchers = json.load(open(os.path.join(
        ROOT, "live-evidence", "fairshare-deployment.json")))
    readme = open(os.path.join(ROOT, "README.md")).read()

    c.check("chain ID", as_int(rpc.call("eth_chainId")), CHAIN_ID)
    c.check("FairShare address in deployment record",
            record["fairSharePolicy"]["address"], FAIRSHARE)
    c.check("FairShare address in runner record",
            vouchers["fairShare"]["address"], FAIRSHARE)
    c.check("earlier policy address in its record",
            earlier["quotaPolicy"]["address"], POLICY)
    for label, value in [("FairShare", FAIRSHARE), ("earlier policy", POLICY),
                         ("Counter", COUNTER), ("registry", REGISTRY)] + list(ACCOUNTS.items()):
        c.check(f"README names the {label} address", value in readme, True)

    # --- FairShare, the contract this entry stands on --------------------
    fs = record["fairSharePolicy"]
    code = rpc.call("eth_getCode", [FAIRSHARE, "latest"])
    raw = bytes.fromhex(code[2:])
    c.check("FairShare runtime bytes", len(raw), fs["runtimeBytes"])
    c.check("FairShare runtime code hash", "0x" + keccak256(raw).hex(),
            fs["runtimeCodeHash"])
    c.check("FairShare owner is A", address_of(view(rpc, FAIRSHARE, "owner()")),
            ACCOUNTS["A"].lower())
    c.check("FairShare pending owner is zero",
            ints(view(rpc, FAIRSHARE, "pendingOwner()"))[0], 0)
    c.check("FairShare registry immutable",
            address_of(view(rpc, FAIRSHARE, "registry()")), REGISTRY.lower())
    c.check("FairShare expected chain ID immutable",
            ints(view(rpc, FAIRSHARE, "expectedChainId()"))[0], CHAIN_ID)
    c.check("FairShare domain separator",
            "0x" + words_of(view(rpc, FAIRSHARE, "domainSeparator()"))[0],
            fs["domainSeparator"])
    c.check("FairShare gas cap per transaction",
            ints(view(rpc, FAIRSHARE, "maxGasLimitPerTx()"))[0], 300_000)
    c.check("FairShare worst-case fee cap per transaction, wei",
            ints(view(rpc, FAIRSHARE, "maxUpfrontCostPerTx()"))[0], 600_000_000_000_000)
    c.check("FairShare campaign count",
            ints(view(rpc, FAIRSHARE, "campaignCount()"))[0], 2)
    c.check("registry gas-price cap for FairShare, wei",
            ints(view(rpc, REGISTRY, "maxGasPriceOf(address)", addr_word(FAIRSHARE)))[0],
            2 * GWEI)
    c.check("registry withdraw delay, blocks",
            ints(view(rpc, REGISTRY, "getWithdrawDelayBlocks()"))[0], 256)

    paused = bool(ints(view(rpc, FAIRSHARE, "paused()"))[0])
    locked = ints(view(rpc, REGISTRY, "lockedBalanceOf(address)",
                       addr_word(FAIRSHARE)))[0]
    print(f"      FairShare live state: {'paused' if paused else 'unpaused'}, "
          f"locked {locked} wei (record snapshot at block "
          f"{record['readBack']['block']}: paused, locked 0)")
    c.check("FairShare never unpaused with nothing locked",
            paused or locked > 0, True)
    exit_pair = ints(view(rpc, REGISTRY, "withdrawalOf(address)", addr_word(FAIRSHARE)))
    print(f"      FairShare pending registry exit: {exit_pair[0]} wei, ready block {exit_pair[1]}")
    c.check("FairShare exit amount and ready block agree",
            (exit_pair[0] == 0) == (exit_pair[1] == 0), True)

    for cid in ("1", "2"):
        want = record["campaigns"][cid]
        got = words_of(view(rpc, FAIRSHARE, "campaigns(uint256)", word(int(cid))))
        n = [int(w, 16) for w in got]
        c.check(f"campaign {cid} backend signer", "0x" + got[0][-40:],
                want["signer"].lower())
        c.check(f"campaign {cid} active", bool(n[1]), True)
        c.check(f"campaign {cid} amounts (floor, bucket, sender share, slots, count, buckets)",
                [n[4], n[5], n[6], n[7], n[9], n[10]],
                [want["floorWei"], want["surplusPerBucketWei"],
                 want["surplusPerSenderWei"], want["maxSenders"],
                 want["maxTransactionsPerSender"], want["bucketCount"]])
        c.check(f"campaign {cid} one sender holds at most half a bucket",
                n[6] * 2 <= n[5], True)
        print(f"      campaign {cid} live state: epoch {n[2]}, generation {n[3]}, "
              f"enrolled {n[8]} of {n[7]}")
        c.check(f"campaign {cid} epoch and generation have only moved forward",
                n[2] >= 1 and n[3] >= 1, True)
        c.check(f"campaign {cid} enrollment inside its slots", n[8] <= n[7], True)
        c.check(f"campaign {cid} commitment (guaranteed, shared, total), wei",
                ints(view(rpc, FAIRSHARE, "campaignCommitment(uint256)", word(int(cid)))),
                [want["commitment"]["guaranteedWei"],
                 want["commitment"]["surplusWei"], want["commitment"]["totalWei"]])
        for label in "ABC":
            u = ints(view(rpc, FAIRSHARE, "usageOf(uint256,address)",
                          word(int(cid)) + addr_word(ACCOUNTS[label])))
            # epoch, enrolled, floor spent, floor left, surplus spent,
            # transactions, bucket, bucket left. The floor equation is the
            # product, so it is asserted whatever the day has done.
            c.check(f"campaign {cid} {label} floor spent plus floor left is the floor",
                    u[2] + u[3], want["floorWei"])
            c.check(f"campaign {cid} {label} surplus and count inside their caps",
                    u[4] <= want["surplusPerSenderWei"]
                    and u[5] <= want["maxTransactionsPerSender"]
                    and u[7] <= want["surplusPerBucketWei"], True)

    live = fairshare_preview(rpc, vouchers["vouchers"]["A-ping-epoch1"])
    print(f"      FairShare live preview for A's evidence voucher: {live['reason']}")
    c.check("FairShare preview answers ten words", live["words"], 10)
    c.check("FairShare live preview agrees with the pause flag",
            live["reason"] == "PAUSED" if paused else live["reason"] != "PAUSED", True)

    for step in record["transactions"]:
        r = rpc.call("eth_getTransactionReceipt", [step["hash"]])
        c.check(f"FairShare receipt ok: {step['step'][:52]}",
                [r["status"], as_int(r["blockNumber"]), as_int(r["gasUsed"])],
                ["0x1", step["block"], step["gasUsed"]])
    deploy_receipt = rpc.call("eth_getTransactionReceipt", [fs["deployTx"]])
    c.check("FairShare deploy created the policy",
            (deploy_receipt.get("contractAddress") or "").lower(), FAIRSHARE.lower())
    c.check("FairShare deployer is A",
            deploy_receipt["from"].lower(), ACCOUNTS["A"].lower())

    # --- The earlier QuotaPolicy, predecessor and fallback ---------------
    code = rpc.call("eth_getCode", [POLICY, "latest"])
    raw = bytes.fromhex(code[2:])
    c.check("QuotaPolicy runtime bytes", len(raw), 8688)
    c.check("QuotaPolicy runtime code hash", "0x" + keccak256(raw).hex(),
            "0xfcd15142cec5271064a20c8eafd30fc1904eeef2bba1b9c290f86034be1117ad")
    c.check("QuotaPolicy code hash matches its record",
            "0x" + keccak256(raw).hex(), earlier["quotaPolicy"]["runtimeCodeHash"])
    c.check("Counter has code",
            len(bytes.fromhex(rpc.call("eth_getCode", [COUNTER, "latest"])[2:])) > 0, True)
    count = ints(view(rpc, COUNTER, "count()"))[0]
    print(f"      Counter count live: {count} (1 at both deployment read-backs)")
    c.check("Counter count has only moved forward", count >= 1, True)

    c.check("willPay selector derives from its signature",
            selector(f"willPay({CONTEXT_TYPE})"), "0x1e0cf379")
    c.check("ping selector", selector("ping()"), "0x5c36b186")
    c.check("pingOrRevert selector", selector("pingOrRevert(bool)"), "0x3f8977bf")

    c.check("QuotaPolicy owner is A", address_of(view(rpc, POLICY, "owner()")),
            ACCOUNTS["A"].lower())
    c.check("QuotaPolicy pending owner is zero",
            ints(view(rpc, POLICY, "pendingOwner()"))[0], 0)
    c.check("QuotaPolicy registry immutable",
            address_of(view(rpc, POLICY, "registry()")), REGISTRY.lower())
    c.check("QuotaPolicy expected chain ID immutable",
            ints(view(rpc, POLICY, "expectedChainId()"))[0], CHAIN_ID)
    c.check("QuotaPolicy gas cap per transaction",
            ints(view(rpc, POLICY, "maxGasLimitPerTx()"))[0], 300_000)
    c.check("QuotaPolicy worst-case fee cap per transaction, wei",
            ints(view(rpc, POLICY, "maxUpfrontCostPerTx()"))[0], 6 * 10**15)

    old_paused = bool(ints(view(rpc, POLICY, "paused()"))[0])
    old_epoch = ints(view(rpc, POLICY, "currentEpoch()"))[0]
    old_locked = ints(view(rpc, REGISTRY, "lockedBalanceOf(address)",
                           addr_word(POLICY)))[0]
    print(f"      QuotaPolicy live state: {'paused' if old_paused else 'unpaused'}, "
          f"epoch {old_epoch}, locked {old_locked} wei")
    c.check("QuotaPolicy never unpaused with nothing locked",
            old_paused or old_locked > 0, True)
    c.check("QuotaPolicy epoch has only moved forward", old_epoch >= 1, True)

    budgets = {"A": 2 * 10**16, "B": 10**16, "C": 0}
    for label in "ABC":
        a = ACCOUNTS[label]
        rule = ints(view(rpc, POLICY, "senderRules(address)", addr_word(a)))
        c.check(f"sender {label} allowed", bool(rule[0]), label in "AB")
        c.check(f"sender {label} budget, wei", rule[1], budgets[label])
        c.check(f"sender {label} transactions per epoch", rule[2],
                25 if label in "AB" else 0)
        usage = ints(view(rpc, POLICY, "usageOf(address)", addr_word(a)))
        c.check(f"sender {label} spent plus remaining is the budget",
                usage[1] + usage[2], budgets[label])
        c.check(f"sender {label} count inside its cap",
                usage[3] <= (25 if label in "AB" else 0), True)

    c.check("Counter is an allowed target",
            bool(ints(view(rpc, POLICY, "allowedTarget(address)", addr_word(COUNTER)))[0]), True)
    c.check("the policy itself is not a target",
            bool(ints(view(rpc, POLICY, "allowedTarget(address)", addr_word(POLICY)))[0]), False)
    for sig in ("ping()", "pingOrRevert(bool)"):
        sel = selector(sig)[2:].ljust(64, "0")
        c.check(f"selector {sig} allowed on Counter",
                bool(ints(view(rpc, POLICY, "allowedSelector(address,bytes4)",
                               addr_word(COUNTER) + sel))[0]), True)
    c.check("selector 0xdeadbeef not allowed on Counter",
            bool(ints(view(rpc, POLICY, "allowedSelector(address,bytes4)",
                           addr_word(COUNTER) + "deadbeef".ljust(64, "0")))[0]), False)
    c.check("registry gas-price cap for QuotaPolicy, wei",
            ints(view(rpc, REGISTRY, "maxGasPriceOf(address)", addr_word(POLICY)))[0],
            20 * GWEI)
    old_preview = preview(rpc, "B")["reason"]
    print(f"      QuotaPolicy live preview for B: {old_preview}")
    c.check("QuotaPolicy live preview agrees with the pause flag",
            old_preview == "PAUSED" if old_paused else old_preview != "PAUSED", True)

    deploy = earlier["quotaPolicy"]
    receipt = rpc.call("eth_getTransactionReceipt", [deploy["deployTx"]])
    c.check("QuotaPolicy deploy receipt status", receipt["status"], "0x1")
    c.check("QuotaPolicy deploy block", as_int(receipt["blockNumber"]), deploy["deployBlock"])
    c.check("QuotaPolicy deploy gas used", as_int(receipt["gasUsed"]), deploy["deployGasUsed"])
    c.check("QuotaPolicy deploy created the policy",
            (receipt.get("contractAddress") or "").lower(), POLICY.lower())
    c.check("QuotaPolicy deployer is A", receipt["from"].lower(), ACCOUNTS["A"].lower())
    for step in earlier["configurationTransactions"]:
        r = rpc.call("eth_getTransactionReceipt", [step["hash"]])
        c.check(f"QuotaPolicy configuration receipt ok: {step['step'][:44]}",
                [r["status"], as_int(r["blockNumber"])], ["0x1", step["block"]])

    # --- TargetedSponsor allowlist proof, organizer per-target sponsor --
    targeted = json.load(open(os.path.join(
        ROOT, "evidence", "targeted-sponsor.json")))
    ts = targeted["contracts"]["targetedSponsor"]
    c.check("TargetedSponsor sponsoredTarget(Counter) is the Counter",
            address_of(view(rpc, ts, "sponsoredTarget(address)",
                            addr_word(COUNTER))), COUNTER.lower())
    c.check("TargetedSponsor sponsoring() is true",
            bool(ints(view(rpc, ts, "sponsoring()"))[0]), True)
    for entry in targeted["receipts"]:
        r = rpc.call("eth_getTransactionReceipt", [entry["hash"]])
        want = entry["receipt"]
        c.check(f"TargetedSponsor {entry['id']} receipt refetched exact",
                [r["status"], r["type"], as_int(r["blockNumber"]),
                 as_int(r["gasUsed"]), (r.get("payer") or "").lower(),
                 (r.get("to") or "").lower()],
                [want["status"], want["type"], as_int(want["blockNumber"]),
                 as_int(want["gasUsed"]), ts.lower(),
                 entry["transaction"]["to"].lower()])
    c.check("Counter count reached 8 through TargetedSponsor",
            count >= 8, True)

    # --- TargetedSponsor sponsored-revert audit transaction -------------
    revert = json.load(open(os.path.join(
        ROOT, "evidence", "targeted-sponsor-revert.json")))
    rtx, rreceipt = revert["transaction"], revert["receipt"]
    r = rpc.call("eth_getTransactionReceipt", [rtx["hash"]])
    c.check("TargetedSponsor revert receipt refetched exact",
            [r["status"], r["type"], as_int(r["blockNumber"]),
             as_int(r["gasUsed"]), (r.get("payer") or "").lower(),
             (r.get("from") or "").lower(), (r.get("to") or "").lower()],
            [rreceipt["status"], rreceipt["type"],
             as_int(rreceipt["blockNumber"]), as_int(rreceipt["gasUsed"]),
             ts.lower(), ACCOUNTS["C"].lower(), COUNTER.lower()])
    c.check("TargetedSponsor revert prediction and fee agree",
            [rtx["hash"] == revert["prediction"]["tx"]["signedHash"],
             revert["checks"]["senderDeltaWei"],
             int(revert["checks"]["feeWei"]),
             revert["post"]["senderNonce"], revert["post"]["counterCount"]],
            [True, "0", as_int(rreceipt["gasUsed"]) * 2 * GWEI, 10, "8"])
    c.check("sender C nonce has reached 10",
            as_int(rpc.call("eth_getTransactionCount",
                            [ACCOUNTS["C"], "latest"])) >= 10, True)
    ts_locked = ints(view(rpc, REGISTRY, "lockedBalanceOf(address)",
                          addr_word(ts)))[0]
    print(f"      TargetedSponsor locked live: {ts_locked} wei "
          f"({revert['post']['targetedLockedWei']} after the audit "
          "transaction)")
    c.check("TargetedSponsor locked only fell from the audit read-back",
            ts_locked <= int(revert["post"]["targetedLockedWei"]), True)

    # --- Campaign 1 draw: five disclosed team test wallets --------------
    draw = json.load(open(os.path.join(
        ROOT, "evidence", "campaign1-draw.json")))
    draw_pred = json.load(open(os.path.join(
        ROOT, "evidence", "campaign1-predictions.json")))
    c.check("campaign 1 predictions disclose team test wallets",
            "not outside users" in draw_pred.get("honestScope", ""), True)
    c.check("campaign 1 final checks all passed",
            all(draw["finalChecks"].values()), True)
    c.check("campaign 1 locked delta is exactly the sponsor fees",
            int(draw["baseline"]["lockedWei"]) - int(draw["final"]["lockedWei"]),
            int(draw["sponsorFeesWei"]))
    c.check("Counter count reached 49 through the campaign 1 draw",
            count >= 49, True)
    c.check("Counter count reached 50 through the outside tester Maskur",
            count >= 50, True)
    c.check("FairShare locked only fell from the campaign 1 read-back",
            locked <= int(draw["final"]["lockedWei"]), True)
    hashes = [draw["funding"][label]["hash"]
              for label in ("G1", "G2", "G3", "G4", "CALM")]
    hashes += [draw["steps"][f"S{i}"]["hash"] for i in range(1, 47)]
    receipts = []
    for start in range(0, len(hashes), 17):
        receipts += rpc.call_batch([
            ("eth_getTransactionReceipt", [h])
            for h in hashes[start:start + 17]])
    for label, receipt in zip(("G1", "G2", "G3", "G4", "CALM"),
                              receipts[:5]):
        want = draw["funding"][label]["receipt"]
        c.check(f"campaign 1 dust funding {label} refetched exact",
                [receipt["status"], as_int(receipt["blockNumber"]),
                 as_int(receipt["gasUsed"]),
                 (receipt.get("from") or "").lower(),
                 (receipt.get("to") or "").lower()],
                [f"0x{want['status']}", want["block"],
                 int(want["gasUsed"]), ACCOUNTS["B"].lower(),
                 draw["funding"][label]["to"].lower()])
    for i, receipt in enumerate(receipts[5:], start=1):
        step = draw["steps"][f"S{i}"]
        want = step["receipt"]
        c.check(f"campaign 1 step S{i} receipt refetched exact",
                [receipt["status"], receipt["type"],
                 as_int(receipt["blockNumber"]), as_int(receipt["gasUsed"]),
                 (receipt.get("payer") or "").lower(),
                 (receipt.get("from") or "").lower(),
                 (receipt.get("to") or "").lower()],
                [f"0x{want['status']}", want["type"], want["block"],
                 int(want["gasUsed"]), FAIRSHARE.lower(),
                 step["senderAddress"].lower(), COUNTER.lower()])
    # Exact usage while campaign 1 stands in epoch 1 with the five test
    # senders enrolled; a later epoch or sender is printed, not pinned.
    c1 = words_of(view(rpc, FAIRSHARE, "campaigns(uint256)", word(1)))
    c1n = [int(w, 16) for w in c1]
    print(f"      campaign 1 live state: epoch {c1n[2]}, enrolled {c1n[8]} "
          f"of {c1n[7]} (draw read-back: epoch 1, enrolled 5; "
          "outside tester Maskur read-back: enrolled 6)")
    if c1n[2] == 1 and c1n[8] in (5, 6):
        for label in ("G1", "G2", "G3", "G4", "CALM"):
            address = draw_pred["senders"][label]["address"]
            u = ints(view(rpc, FAIRSHARE, "usageOf(uint256,address)",
                          word(1) + addr_word(address)))
            want = draw["usage"][label]
            c.check(f"campaign 1 {label} usage exact, bucket empty",
                    u,
                    [int(want["epoch"]), 1, int(want["floorSpentWei"]),
                     int(want["floorRemainingWei"]),
                     int(want["surplusSpentWei"]),
                     int(want["transactions"]), int(want["bucket"]),
                     int(want["surplusBucketRemainingWei"])])

    # --- One independent outside tester, Maskur, on campaign 1 ----------------------
    outside = json.load(open(os.path.join(
        ROOT, "evidence", "outside-user.json")))
    orc = rpc.call("eth_getTransactionReceipt", [outside["receipt"]["hash"]])
    c.check("outside tester Maskur receipt refetched exact",
            [orc["status"], orc["type"], as_int(orc["blockNumber"]),
             as_int(orc["gasUsed"]), (orc.get("payer") or "").lower(),
             (orc.get("from") or "").lower(), (orc.get("to") or "").lower()],
            ["0x1", "0x53", outside["receipt"]["block"],
             outside["receipt"]["gasUsed"], FAIRSHARE.lower(),
             outside["sender"].lower(), COUNTER.lower()])
    c.check("outside tester Maskur locked delta is exactly the sponsor fee",
            int(outside["before"]["lockedWei"])
            - int(outside["after"]["lockedWei"]),
            int(outside["receipt"]["sponsorFeeWei"]))
    c.check("outside tester Maskur delta zero and enrollment rose by one",
            [outside["after"]["senderDeltaWei"],
             outside["after"]["campaign1Enrolled"]
             - outside["before"]["campaign1Enrolled"],
             outside["after"]["counterCount"]
             - outside["before"]["counterCount"]],
            ["0", 1, 1])
    c.check("FairShare locked only fell from the outside read-back",
            locked <= int(outside["after"]["lockedWei"]), True)
    if c1n[2] == 1 and c1n[8] == 6:
        u = ints(view(rpc, FAIRSHARE, "usageOf(uint256,address)",
                      word(1) + addr_word(outside["sender"])))
        want = outside["after"]["usage"]
        c.check("outside tester Maskur usage exact, floor only",
                u,
                [want["epoch"], 1, int(want["floorSpentWei"]),
                 int(want["floorRemainingWei"]),
                 int(want["surplusSpentWei"]), want["transactions"],
                 want["bucket"], 0])

    tests = 0
    invariants = 0
    for name in sorted(os.listdir(os.path.join(ROOT, "test"))):
        if name.endswith(".sol"):
            source = open(os.path.join(ROOT, "test", name)).read()
            found = len(re.findall(r"\bfunction test", source))
            invariants += len(re.findall(r"\bfunction invariant", source))
            tests += found
            print(f"      {name}: {found} tests")
    c.check("Foundry test functions in this tree", tests, 69)
    c.check("stateful invariants in this tree", invariants, 5)
    c.check("README stands on FairShare and names the fallback honestly",
            FAIRSHARE in readme and "fallback" in readme
            and "45 PROS locked" in readme
            and "fifteen" in readme, True)

    c.finish("VERIFY CLAIMS")


if __name__ == "__main__":
    main()
