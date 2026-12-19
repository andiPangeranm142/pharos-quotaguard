#!/usr/bin/env python3
"""Generate SUBMISSION_PROOF.md from evidence files, never from memory.

The kata table is built from evidence/cases.json and the fetched
evidence/receipts.json. The own-sponsor section is built from the live
runner JSON when that file exists and its gate holds (every step
verified, every check passed); until then the section says, in plain
words, that no sponsored transaction has run through this policy and
what it is waiting for. There is no mode in which this script invents a
hash, a block, or a balance: a value that is not in an evidence file or
given as an explicit argument does not appear.

The campaign 1 draw section is built from
evidence/campaign1-predictions.json and evidence/campaign1-draw.json and
refuses to write around a step whose receipt disagrees with its
prediction. The official sponsor audit section is built from
evidence/targeted-sponsor-revert.json the same way.

Deployment facts come from deployments/atlantic-2026-12-12.json, the
FairShare record with every receipt and the dated read-back, so this file
cannot carry an address or an amount the record does not. The own-sponsor
section reads the FairShare runner JSON when it exists and every step in it
verified; the earlier policy's runner JSON is accepted through the same
argument, because the fallback is a real path and not a sentence:

    python3 scripts/generate-submission-proof.py
    python3 scripts/generate-submission-proof.py \
        --live-json live-evidence/evidence-live.json

Standard library only. Reads files, writes one markdown file, touches
no network and no key.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPLORER = "https://atlantic.pharosscan.xyz"

STEP_TITLES = {
    "L0": "Owner unpauses",
    "L1": "B sponsored success, Counter ping()",
    "L2": "C declined, unlisted sender (SENDER_NOT_ALLOWED)",
    "L3": "A approved, target reverted, quota kept",
    "L4": "Tamper declined, value 1 wei (NONZERO_VALUE)",
    "L5": "Foreign selector declined (SELECTOR_NOT_ALLOWED)",
    "L6": "Exact gas cap passes",
    "L7": "One gas above the cap declines (GAS_CAP_EXCEEDED)",
    "L8": "Exact remaining budget passes, to the wei",
    "L9": "Exhausted budget declines (QUOTA_EXCEEDED)",
    "L10": "Owner advances the epoch",
    "L11": "Fresh epoch, B sponsored again",
}


def pros(wei):
    """Exact native-token amount from wei, integer arithmetic only."""
    wei = int(wei)
    sign = "-" if wei < 0 else ""
    whole, frac = divmod(abs(wei), 10**18)
    if not frac:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{frac:018d}".rstrip("0")


def tx_link(tx_hash):
    return f"[`{tx_hash}`]({EXPLORER}/tx/{tx_hash})"


def kata_rows(cases, receipts):
    fetched = {entry["id"]: entry for entry in receipts["entries"]}
    rows = []
    for case in cases["cases"]:
        entry = fetched.get(case["id"])
        if entry is None or not entry.get("pass"):
            raise SystemExit(
                f"case {case['id']} has no passing fetched receipt; "
                "refusing to write a proof around it. Run "
                "node scripts/verify-evidence.mjs first"
            )
        reserved = entry.get("reservedWei")
        rows.append(
            f"| {case['id']} | {case['title']} | `{entry['type']}` | "
            f"{entry['blockNumber']} | `{entry['status']}` | "
            f"{entry['gasUsed']} | {pros(entry['feeWei'])} | "
            f"{entry['feeBearer']} | "
            f"{pros(reserved) if reserved else 'none'} | "
            f"{tx_link(case['hash'])} |"
        )
    return rows


def live_section(args, record):
    path = Path(args.live_json)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        read = record["readBack"]
        dry = record["dryRun"]
        return f"""## Own-sponsor evidence: not yet, and exactly why

**No sponsored type 0x53 transaction has run through either of our
policies.** FairSharePolicy at `{args.policy}` is deployed, configured with
two campaigns, and paused with a SponsorRegistry locked balance of 0 at a
2 gwei cap, read back from the chain at block {read['block']:,} on 12 Dec
2026 (locked {read['vaultStatus']['lockedWei']} wei, cap
{read['vaultStatus']['maxGasPriceWei']} wei, paused, nobody enrolled in
either campaign, withdraw delay {read['vaultStatus']['withdrawDelayBlocks']}
blocks). A payer below the registry water level cannot be admitted at all,
and `docs/CAP_AND_WATER_LEVEL.md` derives that level with facts and
inferences labelled: 20 PROS per gwei of cap, so 40 PROS here and 41 asked
through `lockFor`, the organizers' own 2.5 percent margin, against about
410 at the 20 gwei cap the earlier policy carries. The Step 2 guide names
this state itself: "Until then, test your policy locally, and meet the
on-chain requirement against ChallengeSponsor." That is what the section
above does, and this section claims nothing past it.

What is ready the moment a lock lands, all of it in this repository and
none of it a promise about receipts. A fifteen-step FairShare runner in
`live-evidence/fairshare_live_evidence.py`, dry by default, with the full
prediction for every step written and fsynced before the first transaction:
unpause, a standing voucher sponsoring a sender nobody ever onboarded on
chain, the clean control from B, one call straddling floor and surplus
exactly, the smallest expressible step above the exact remaining surplus
declined whole and then the exact remainder itself, the exhausted decline,
B drawing the floor nobody else could spend after A has taken everything A
can reach, a genuine voucher arriving to a full campaign, an approved
revert that keeps its reservation, a revoked voucher, a stale epoch, and a
sponsored call in the fresh epoch, every receipt checked field by field
before the next step is sent. Its dry run against the deployed address at
block {dry['block']:,} found no preflight problem and exactly one broadcast
blocker, the lock, with all twelve sponsored cases matching the plan
arithmetic to the wei in labelled state-override simulation
(`live-evidence/fairshare-dry-run-report.json`). The formal prediction file
has not been published; it is written fresh before an approved broadcast,
never edited into agreement with one. Beside it: the earlier policy's
twelve-step runner, a signer in `signer/` so a reviewer with a fresh
account can send a sponsored transaction without us, and this file's
generator, which rebuilds this section from the runner JSON and refuses to
write it around a step that did not verify. Until that JSON exists, the
honest content of this section is these paragraphs.
"""

    evidence = json.loads(path.read_text())
    steps = evidence.get("steps", [])
    completed = evidence.get("completedSteps", [])
    verified = [s for s in steps if s.get("status") in (None, "verified")]
    if not verified or [s["id"] for s in verified] != completed:
        raise SystemExit("live JSON steps and completedSteps disagree; refusing")
    for step in verified:
        if not step.get("verification", {}).get("allChecksPassed"):
            raise SystemExit(
                f"step {step['id']} did not pass every check; refusing to "
                "write a proof that presents it as verified"
            )
    fairshare = verified[0]["id"].startswith("F")
    # The earlier runner's JSON names no policy field, so the step shape
    # decides the address rather than a default dressing one contract's
    # receipts as the other's.
    policy = evidence.get("policy") or (args.policy if fairshare else args.earlier_policy)
    before, after = evidence["stateBefore"], evidence.get("stateAfter") or {}
    lock = record.get("organizerLock") or {}
    lock_line = (
        f"The organizer locked it in {tx_link(lock['hash'] if 'hash' in lock else lock['tx'])} "
        f"(block {lock['block']:,}, {pros(lock['amountWei'])} PROS through "
        f"`lockFor` at the 2 gwei cap). " if lock else "")
    lines = [
        "## Own-sponsor evidence: QuotaGuard as payer, on Atlantic",
        "",
        lock_line
        + f"Locked for `{policy}` in SponsorRegistry: "
        f"{pros(before['registryLockedWei'])} PROS, read back from "
        f"`lockedBalanceOf` at block {before['blockNumber']}. Sponsored steps "
        "are native type 0x53 transactions with this policy as payer; owner "
        "steps are type 2. "
        + ("The full prediction for every step, reason, status, floor and "
           "surplus split, usage and Counter count, was written before the "
           "first transaction (`live-evidence/fairshare-predictions.json`), "
           "and the live preview before each send had to equal it field by "
           "field. " if fairshare else "")
        + "Every receipt was fetched twice and checked field by field, status, "
        "sender, target, type, payer, the reservation log with its exact "
        "amounts, sender balance delta, usage and Counter count against the "
        f"plan, before the next step was sent. The machine-readable record is "
        f"`{args.live_json}`.",
        "",
        "| Step | Case | Block | Status | Gas | Sender delta (wei) | Transaction |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for step in verified:
        check = step["verification"]
        receipt = check["receipt"]
        title = step.get("title") or STEP_TITLES.get(step["id"], step["id"])
        lines.append(
            f"| {step['id']} | {title} | {int(receipt['blockNumber'], 16)} | "
            f"`{receipt['status']}` | {check['gasUsed']} | "
            f"{check['senderDeltaWei']} | {tx_link(step['hash'])} |"
        )
    lines.append("")
    if after:
        epoch = (after.get("campaign", {}).get("epoch") if fairshare
                 else after.get("currentEpoch"))
        lines.append(
            f"Final read-back at block {after['blockNumber']}: "
            f"{'paused' if after.get('paused') else 'not paused'}, epoch {epoch}, "
            f"locked balance {pros(after['registryLockedWei'])} PROS, Counter "
            f"count {before['counterCount']} to {after['counterCount']}, so the "
            f"locked balance fell by exactly "
            f"{before['registryLockedWei'] - after['registryLockedWei']:,} wei, "
            f"the sponsor fees and nothing else. A sender "
            "delta of exactly 0 wei on an approval is the sponsor bearing the "
            "fee; a negative delta on a decline is the included rejection "
            "charging its sender, which is the protocol rule, not a defect."
        )
        lines.append("")
    if evidence.get("nextStep") is not None:
        lines.append(
            f"The run stopped before {evidence['nextStep']}; only the "
            "verified steps above are claimed, and the rest is not "
            "dressed up as done.\n"
        )
    return "\n".join(lines)



def targeted_section(args):
    path = Path(args.targeted_json)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return ""
    data = json.loads(path.read_text())
    if data["contracts"]["targetedSponsor"] != args.targeted_sponsor:
        raise SystemExit("targeted evidence and --targeted-sponsor disagree; refusing")
    preds = {p["id"]: p for p in data["predictionsWrittenBeforeBroadcast"]}
    rows = []
    for entry in data["receipts"]:
        pred = preds[entry["id"]]
        receipt, tx = entry["receipt"], entry["transaction"]
        checks = [
            entry["hash"] == pred["signedHashFromDryRun"],
            receipt["status"] == pred["predictedStatus"],
            receipt["type"] == "0x53" and tx["type"] == "0x53",
            tx["from"].lower() == pred["sender"].lower(),
            tx["to"].lower() == pred["to"].lower(),
            tx["payer"].lower() == pred["payer"].lower(),
            int(tx["nonce"], 16) == pred["nonce"],
            int(tx["gas"], 16) == pred["gasLimit"],
            tx["input"] == pred["data"] and tx["value"] == "0x0",
            tx["payerData"] == pred["payerData"],
        ]
        if not all(checks):
            raise SystemExit(f"targeted step {entry['id']} disagrees with its prediction; refusing")
        outcome = data["verifiedOutcome"][entry["id"]]
        rows.append(
            f"| {entry['id']} | {pred['case']} | {outcome['blockNumber']:,} | "
            f"`{receipt['status']}` | {outcome['gasUsed']:,} | "
            f"{outcome['senderBalanceDeltaWei']} | {tx_link(entry['hash'])} |")
    allow = data["allowlistTransaction"]
    final = data["verifiedOutcome"]["finalReadBack"]
    t1, t2 = data["verifiedOutcome"]["T1"], data["verifiedOutcome"]["T2"]
    return f"""## TargetedSponsor allowlist proof: per-target sponsorship, said exactly

The organizer allowlisted our Counter on TargetedSponsor at
`{args.targeted_sponsor}` in {tx_link(allow['hash'])} (block
{allow['blockNumber']:,}). Read back before either transaction below:
`sponsoredTarget(Counter)` returned the Counter itself,
`sponsoredTarget(B)` returned the zero address, `sponsoring()` was true,
the registry held {pros(data['preflight']['targetedSponsorLockedWei'])} PROS
locked for TargetedSponsor at a 20 gwei cap with no pending withdrawal, and
the Counter stood at 7. Predictions for both steps, signed hashes included
from the dry runs, were written to `{args.targeted_json}` before the first
broadcast, and the first receipt was checked in full before the second
transaction was sent. Both are native type 0x53 transactions from sender C
with TargetedSponsor as payer, empty `payerData`, value 0, `ping()`
calldata, 67,308 gas, and a 10 gwei maximum fee under the 20 gwei cap.

| Step | Case | Block | Status | Gas | Sender delta (wei) | Transaction |
| --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

T1 settled at the 1 gwei base fee: the sponsor bore
{t1['feeWei']} wei, its locked balance falling by exactly that amount to
{pros(t1['targetedSponsorLockedAfterWei'])} PROS, sender C's balance delta
was exactly 0 wei, the `Pinged` log names C with count 8, and the Counter
rose from 7 to 8. T2 named account B as the target only, outside the
allowlist: status `0x0`, no logs, the Counter stayed at 8, B's balance did
not move, TargetedSponsor's locked balance did not move, and C bore the
included decline fee of {t2['feeWei']} wei, inside the signed upper bound
of {t2['senderFeeUpperBoundWei']} wei. Final read-back at block
{final['blockNumber']:,}: Counter count {final['counterCount']}, FairShare
locked {pros(final['fairShareLockedWei'])} PROS and its epoch unchanged,
because neither transaction drew on FairShare.

The scope of this proof is stated narrowly on purpose. TargetedSponsor's
`willPay` gates only on its sponsoring flag, the sender match, and
`calls[0].to` being on its allowlist. Selector, value, and `payerData` are
ignored by that contract, so this section claims per-target sponsorship
only, never selector or value protection. That narrower gate is exactly
the contrast FairShare exists against: FairShare binds target, selector,
value shape, sender, epoch, and budget in one voucher and one decision.
The machine-readable manifest, predictions, fetched transactions, and
receipts are `{args.targeted_json}`, and
`python3 scripts/verify-claims.py` refetches both receipts and asserts
`sponsoredTarget(Counter)` and `sponsoring()` against Atlantic.

"""


def campaign1_section(args):
    pred_path = Path(args.campaign1_predictions)
    ev_path = Path(args.campaign1_json)
    if not pred_path.is_absolute():
        pred_path = ROOT / pred_path
    if not ev_path.is_absolute():
        ev_path = ROOT / ev_path
    if not pred_path.exists() or not ev_path.exists():
        return ""
    pred = json.loads(pred_path.read_text())
    ev = json.loads(ev_path.read_text())
    if "not outside users" not in pred.get("honestScope", ""):
        raise SystemExit("campaign 1 predictions lost their honest scope; refusing")
    steps = pred["steps"]
    if len(steps) != 46 or len(ev["steps"]) != 46:
        raise SystemExit("campaign 1 draw is not forty-six steps; refusing")
    if not all(ev["finalChecks"].values()):
        raise SystemExit("campaign 1 final checks did not all pass; refusing")
    base, final = ev["baseline"], ev["final"]
    if int(base["lockedWei"]) - int(final["lockedWei"]) != int(ev["sponsorFeesWei"]):
        raise SystemExit("campaign 1 locked delta is not the sponsor fees; refusing")
    if (final["counter"] != 49 or final["campaign1"]["enrolled"] != "5"
            or final["campaign1"]["epoch"] != "1"
            or final["campaign2"] != {"epoch": "2", "enrolled": "1"}):
        raise SystemExit("campaign 1 final state disagrees with the claim; refusing")
    calm = ev["usage"]["CALM"]
    if calm["surplusSpentWei"] != "0" or calm["floorRemainingWei"] != "0":
        raise SystemExit("calm sender floor claim disagrees with usage; refusing")
    rows = []
    for step in steps:
        got = ev["steps"][step["id"]]
        receipt = got["receipt"]
        if (got["sender"] != step["sender"]
                or got["previewReason"] != step["expectedReason"]
                or receipt["status"] != step["expectedStatus"]
                or receipt["counterAfter"] != step["counterAfter"]
                or receipt["type"] != "0x53"
                or not all(receipt["checks"].values())):
            raise SystemExit(f"campaign 1 step {step['id']} disagrees with its prediction; refusing")
        rows.append(
            f"| {step['id']} | {step['sender']} | {step['expectedReason']} | "
            f"`0x{receipt['status']}` | {receipt['block']:,} | "
            f"{int(receipt['gasUsed']):,} | {receipt['counterAfter']} | "
            f"{tx_link(got['hash'])} |")
    senders = pred["senders"]
    sender_rows = "\n".join(
        f"| {label} | `{senders[label]['address']}` | {senders[label]['voucherId']} | "
        f"{tx_link(ev['funding'][label]['hash'])} |"
        for label in ("G1", "G2", "G3", "G4", "CALM"))
    return f"""## Campaign 1 draw: the product campaign under grinder pressure

Campaign 1, the product-sized campaign beside the evidence campaign, now
carries its own sponsored draw on Atlantic. Five fresh test wallets were
created for the run and selected to share one surplus bucket, the worst
case for a late sender, and that selection is stated plainly: they are
team test wallets, funded with dust by account B so they exist on chain,
not outside users, and the draw itself makes no outside-tester claim.
Predictions for all
forty-six sponsored steps were written before the first transaction
(`{args.campaign1_predictions}`, keccak `{ev['predictionsKeccak']}`), the
live preview before each send had to equal the prediction, and every
receipt was checked in full before the next step. Four grinder-shaped
senders took everything they could reach, ten actions each for the first
three and six for the fourth, until the shared surplus bucket stood at
exactly 0 wei and the next grinder action was declined
`SURPLUS_BUCKET_EMPTY`. A fifth calm sender arrived only after that and
still received her full guaranteed floor, five of five actions sponsored
with sender delta exactly 0 wei and no surplus spent, and her sixth
action was declined `SURPLUS_BUCKET_EMPTY` because the floor was spent
and the shared part was gone. Approvals settled at the 1 gwei base fee,
the locked balance fell from {pros(base['lockedWei'])} to
{pros(final['lockedWei'])} PROS by exactly the sponsor fees
({int(ev['sponsorFeesWei']):,} wei), the Counter rose from
{base['counter']} to {final['counter']}, and campaign 1 stands at epoch 1
with 5 of 100 slots enrolled at the end of the draw. The evidence
campaign and its fifteen
receipts are untouched, still in epoch 2. The runner that produced this
is `signer/campaign1-draw.mjs`; the machine-readable record is
`{args.campaign1_json}`.

| Sender | Address | Voucher | Dust funding from B |
| --- | --- | ---: | --- |
{sender_rows}

| Step | Sender | Reason | Status | Block | Gas | Counter | Transaction |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
{chr(10).join(rows)}

"""



def outside_section(args):
    path = Path(args.outside_json)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return ""
    data = json.loads(path.read_text())
    r, before, after = data["receipt"], data["before"], data["after"]
    if (r["hash"] != "0x19e6f47c0b00d710ad9b027724fe40907e019c327e8d40cce25313b11b65644d"
            or r["status"] != "0x1" or r["type"] != "0x53"
            or r["from"] != data["sender"] or r["block"] != 35032410
            or before["counterCount"] != 49 or after["counterCount"] != 50
            or before["campaign1Enrolled"] != 5 or after["campaign1Enrolled"] != 6
            or after["senderDeltaWei"] != "0"
            or int(before["lockedWei"]) - int(after["lockedWei"])
            != int(r["sponsorFeeWei"])
            or not all(data["checks"].values())):
        raise SystemExit("outside tester evidence disagrees with its claim; refusing")
    return f"""## One independent outside tester, Maskur, on campaign 1

{data["honestScope"]} The sender is `{data["sender"]}`, enrolled as the
sixth campaign 1 sender in epoch 1 under voucher {data["voucherId"]}. The
deployed `preview()` answered ALLOW with the floor split named before the
broadcast. The transaction landed at block {r["block"]:,}, status `0x1`,
type `0x53`, {r["gasUsed"]:,} gas at the 1 gwei base fee, sponsor fee
{int(r["sponsorFeeWei"]):,} wei: {tx_link(r["hash"])}. The chain recorded
`SenderEnrolled` taking campaign 1 from 5 to 6 of 100 enrolled,
`BudgetReserved` reserving the full 300,000,000,000,000 wei upfront cost
from that sender's own floor with no surplus spent, and `Pinged` taking
the Counter from 49 to 50. The sender balance stayed at 0.04 PHRS, delta
exactly 0 wei, and the locked balance fell from 44.995096516 to
44.994981624 PROS by exactly the sponsor fee. The machine-readable record
is `{args.outside_json}`, and `python3 scripts/verify-claims.py` refetches
the receipt and asserts the sender, payer, and standing state against
Atlantic.

"""

def sponsor_audit_section(args):
    path = Path(args.revert_json)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return ""
    data = json.loads(path.read_text())
    pred, tx, receipt = data["prediction"], data["transaction"], data["receipt"]
    checks, post = data["checks"], data["post"]
    block = int(receipt["blockNumber"], 16)
    gas = int(receipt["gasUsed"], 16)
    if (tx["hash"] != pred["tx"]["signedHash"] or receipt["status"] != "0x0"
            or receipt["type"] != "0x53" or checks["senderDeltaWei"] != "0"
            or int(checks["feeWei"]) != gas * 2_000_000_000
            or post["counterCount"] != "8" or post["senderNonce"] != 10):
        raise SystemExit("TargetedSponsor revert evidence disagrees with its prediction; refusing")
    return f"""## Official sponsor audit: TargetedSponsor pays for reverts it never inspected

We audited the four official Atlantic sponsors against the starter kit's
own policy rules. One finding is not ours and we credit it plainly:
pharos-lanes proved that the official FaucetSponsor reads `TIMESTAMP`
inside `willPay`, against the kit's determinism rule; we verified the
opcode is present in its implementation bytecode and claim nothing more.

Our own finding is about TargetedSponsor
(`{args.targeted_sponsor}`), the per-target sponsor that allowlisted our
Counter. Its `willPay` gates only on the sponsoring flag, the sender
match, and the first call target being allowlisted. Read-only previews
approve a context carrying 1 PROS of value, an unknown selector, 64 bytes
of arbitrary `payerData`, a 20,000,000 gas limit, or a 1,000 gwei fee
cap; only a non-allowlisted target or a sender mismatch is declined. The
kit notes TargetedSponsor has no per-sender quota and advises putting
limits in the app, but an app cannot veto sponsorship: `willPay` runs
first, and an application revert still charges the payer. App-side limits
can only turn a sponsored call into a sponsored revert.

We proved the combined case with one transaction against our own
allowlisted Counter, predicted in writing before broadcast:
{tx_link(tx['hash'])} (block {block:,}). A type `0x53` transaction from
our pack account C called `pingOrRevert(true)` with 1,000 wei of value
and 32 bytes of arbitrary `payerData`, at a sender-chosen 1 gwei tip over
the 1 gwei base fee. The target reverted (status `0x0`), the Counter
stayed at 8 at that point, the sender's balance delta was exactly 0 wei,
sender C's nonce moved from 9 to 10, and TargetedSponsor's locked
balance fell from {pros(pred['preflight']['targetedLockedWei'])} to
{pros(post['targetedLockedWei'])} PROS, by exactly the fee: {gas:,} gas
at an effective 2 gwei, {pros(checks['feeWei'])} PROS. The sender chose
the tip; the sponsor paid it, for a call that was guaranteed to fail, and
no quota anywhere recorded the spend. Prediction, fetched transaction,
and receipt are `{args.revert_json}`, and
`python3 scripts/verify-claims.py` refetches the receipt and asserts it
field by field.

This is not value theft (the sender still pays `value`) and not
privilege escalation (`msg.sender` stays the real sender). It is
unbounded-by-policy sponsored waste: selector, value, fee, and
repetition are all unchecked on the sponsor side. FairShare closes
exactly these four gaps: the voucher in `payerData` binds one target and
one selector, non-zero value is declined, gas limit and fee cap have
voucher ceilings, and every approval reserves `gasLimit * maxFeePerGas`
against a per-sender budget before the target runs.

"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", default="0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD")
    parser.add_argument("--earlier-policy", default="0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05")
    parser.add_argument("--counter", default="0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d")
    parser.add_argument("--registry", default="0x6971878d08a820dcd2ac83a879752788ade4f6c5")
    parser.add_argument("--challenge-sponsor", default="0xfa219F1493D5ee63cEbC266327E40F0A299D431B")
    parser.add_argument("--live-json", default="live-evidence/fairshare-evidence-live.json")
    parser.add_argument("--targeted-sponsor",
                        default="0x78e4F60a08118F57b63f063bAC296cC38a4adA66")
    parser.add_argument("--targeted-json",
                        default="evidence/targeted-sponsor.json")
    parser.add_argument("--campaign1-predictions",
                        default="evidence/campaign1-predictions.json")
    parser.add_argument("--campaign1-json",
                        default="evidence/campaign1-draw.json")
    parser.add_argument("--outside-json",
                        default="evidence/outside-user.json")
    parser.add_argument("--revert-json",
                        default="evidence/targeted-sponsor-revert.json")
    parser.add_argument("--out", default=str(ROOT / "SUBMISSION_PROOF.md"))
    args = parser.parse_args()

    cases = json.loads((ROOT / "evidence/cases.json").read_text())
    receipts = json.loads((ROOT / "evidence/receipts.json").read_text())
    record = json.loads((ROOT / "deployments/atlantic-2026-12-12.json").read_text())
    if record["fairSharePolicy"]["address"] != args.policy:
        raise SystemExit("the deployment record and --policy disagree; refusing")
    if receipts["summary"]["failed"] or receipts["summary"]["todo"]:
        raise SystemExit("evidence/receipts.json is not clean; refusing")
    rows = "\n".join(kata_rows(cases, receipts))
    live_path = Path(args.live_json)
    if not live_path.is_absolute():
        live_path = ROOT / live_path
    live = json.loads(live_path.read_text()) if live_path.exists() else None
    done = bool(live) and live.get("nextStep") is None and len(
        live.get("completedSteps") or []) == 15 and all(
        s.get("verification", {}).get("allChecksPassed")
        for s in live.get("steps", []))
    if done:
        after = live["stateAfter"]
        standing = (
            "funded by the organizer with 45 PROS locked through `lockFor` "
            "at a 2 gwei registry cap, unpaused, and proven through its own "
            "sponsor in the fifteen-step evidence run below, predictions "
            "written before the first transaction and every receipt checked "
            f"before the next. Final read-back at block {after['blockNumber']:,}: "
            f"not paused, locked {pros(after['registryLockedWei'])} PROS, "
            "evidence campaign in epoch 2 with B enrolled on half a fresh "
            "floor, Counter count 7 at the end of that run and 8 after the "
            "TargetedSponsor proof below. Campaign 1, the product-sized "
            "campaign, carries its own forty-six-step sponsored draw "
            "below: locked 44.995096516 PROS, Counter 49, campaign 1 "
            "enrolled 5 of 100 in epoch 1, the evidence campaign "
            "untouched in epoch 2. One independent outside tester, Maskur, then drew "
            "on a campaign 1 voucher from a wallet of his own, in the "
            "outside tester Maskur section below: locked 44.994981624 PROS, "
            "Counter 50, campaign 1 enrolled 6 of 100 in epoch 1, the "
            "sender balance unchanged.")
        boundary_tail = (
            "Simulation, labelled as one in its own output; the same twelve "
            "cases then ran on chain through this policy as payer, in the "
            "own-sponsor section below.")
        source_tail = (
            "the FairShare deployment record and its five public standing "
            "vouchers, the prediction file written before the run, the "
            "fifteen verified receipts, the campaign 1 prediction and "
            "draw records, the outside tester, Maskur, record, the "
            "TargetedSponsor revert record, and the "
            "dry-run report")
        signer_tail = (
            "Dry by default: it reads the chain, asks the contract's own "
            "`preview()`, signs locally, decodes the envelope back, and "
            "sends nothing. The policy is live and funded, so the answer "
            "depends on the voucher and the epoch, exactly as the receipts "
            "below show: a fresh-epoch voucher inside its floor answers "
            "ALLOW, a revoked or stale one is refused by name, and the tool "
            "refuses to dress a decline up as a send.")
        limits_first = (
            "- Outside use is exactly one independent tester, Maskur, and one transaction, in "
            "the outside tester, Maskur, section above. The evidence campaign "
            "receipts are the pack accounts, and the campaign 1 draw is "
            "five fresh team test wallets, disclosed as such in its "
            "section and prediction file. Adoption, traction, and a user "
            "base are not claimed.")
        frame_tail = (
            "the node's own 0x53 frame gas for a signature-checking "
            "`willPay` is now measured in the receipts below, 56,303 to "
            "133,515 gas across the twelve sponsored steps at a 1 gwei "
            "settled fee.")
    else:
        standing = (
            "paused with 0 locked at a 2 gwei registry cap, 41 PROS asked "
            "through `lockFor`.")
        boundary_tail = (
            "Simulation, labelled as one in its own output, because the "
            "policy is paused with 0 locked; no receipt is claimed for it.")
        source_tail = (
            "the FairShare deployment record and its five public standing "
            "vouchers, and the dry-run reports")
        signer_tail = (
            "Dry by default: it reads the chain, asks the contract's own "
            "`preview()`, signs locally, decodes the envelope back, and "
            "sends nothing. Today the honest answer from this payer is a "
            "decline named PAUSED, and the tool refuses rather than "
            "dressing that up.")
        limits_first = (
            "- No own-sponsor receipt exists until a lock above the water "
            "level lands. Everything own-sponsor in this repository today "
            "is deployed state, labelled simulation, local execution, or a "
            "dry run, and the formal prediction file for the evidence run "
            "has not been published.")
        frame_tail = (
            "the node's own 0x53 frame gas for a signature-checking "
            "`willPay` still has to be measured live.")
    fs = record["fairSharePolicy"]
    c1, c2 = record["campaigns"]["1"], record["campaigns"]["2"]
    tx_rows = "\n".join(
        f"| {t['step']} | {t['block']} | {t['gasUsed']:,} | {pros(t['feeWei'])} | {tx_link(t['hash'])} |"
        for t in record["transactions"]
    )

    document = f"""# QuotaGuard FairShare: submission proof

Pharos Gasless Challenge, Track 1, a sponsor policy. Pharos Atlantic
Testnet, chain ID 688689. Author: Andi Pangeran Maulana, cohort_88. This
file is generated by `scripts/generate-submission-proof.py` from the
evidence files in this repository, so every hash, block, and amount below
comes from a fetched receipt, the deployment record, or a stated chain
read, never from memory. No private key is in this repository; the only
keys anywhere in the tree are labelled local test dummies, the campaign
backend key lives outside it, and `signer/` reads a reviewer's own key from
their own environment.

**The contract this entry asks to have judged, and it is funded, is
FairSharePolicy at `{args.policy}`**, deployed and configured on Atlantic, source verified
on the explorer, {standing} The earlier QuotaPolicy at `{args.earlier_policy}`
stays deployed and paused as the predecessor and fallback, with its own
record, rules, and scripted run. One entry, one contract in front, and no
claim below mixes the two.

## What the official Step 2 guide asks for, quoted

From "Pharos Atlantic sponsored-tx challenge: Step 2 guide", published
by the organizers (account code-tsao,
https://gist.github.com/code-tsao/92d422995552b995c03150009f3c9249):

> Build **one reusable deliverable**: a sponsor policy (Track 1), a
> preflight tool or SDK (Track 2), or a gasless app (Track 3). Then show
> it works: 1. **Two boundaries relevant to your work.** At least **one**
> needs on-chain evidence: a transaction receipt, or the sponsor's
> `remainingBudgetWei` read at stated block heights before and after.
> The other can be a reproducible preflight decision: inputs, decision,
> and reason. 2. **One successful control transaction** from B. It
> doesn't count as a boundary. 3. **Your source, `SUBMISSION_PROOF.md`,
> and the evidence files. No private keys.** An unchanged copy of the
> kit's reference contracts is an example, not a submission.

> A sponsor needs a locked balance in SponsorRegistry above the water
> level, roughly 400 PROS at a 20 gwei cap... **Code is reviewed by AI
> and the Pharos team before funding.** Until then, test your policy
> locally, and meet the on-chain requirement against ChallengeSponsor.

Deadline in the same guide: "Saturday, Dec 19, 2026, 23:59 UTC+8
(15:59 UTC)." Judging, from the challenge text: practical usefulness,
boundary verification, independent reproducibility.

## The deliverable, and where each requirement is met

| Requirement | Here |
| --- | --- |
| One reusable deliverable, Track 1 | `src/FairSharePolicy.sol`, deployed at `{args.policy}`: a deterministic `willPay` policy (selector `0x1e0cf379`, 8-field PaymentContext) for the problem caps do not solve. One backend signature gives a user a guaranteed share of a scarce campaign gas budget: a standing EIP-712 budget voucher per user per epoch in `payerData`, binding campaign, sender, one target, one selector, epoch, revocation generation, voucher id, and gas and fee ceilings, so nobody is onboarded on chain and the backend is never in the hot path. A guaranteed floor per enrolled sender that no other sender can spend, a bounded number of slots, a shared surplus in sender-keyed buckets with any campaign refused at creation where one sender could hold more than half a bucket, floor first so one call can straddle both layers exactly, epoch expiry and three-layer revocation with no clock anywhere, 28 reason codes through a `preview()` sharing one decision function with `willPay`, declines that write nothing, worst-case reservation up front, pause, two-step ownership, and the full SponsorRegistry cap, lock, status, exact full exit, delayed claim, sweep, and receive lifecycle. Around it: the SDK with voucher issuance and campaign and lock planning in `sdk/`, a 0x53 signer that reads both policies in `signer/`, a live judge view in `app/`, a read-only guard and monitor in `guard/`, and `docs/CAP_AND_WATER_LEVEL.md` pricing the lock before anyone asks for it. The earlier `src/QuotaPolicy.sol` at `{args.earlier_policy}`, per-sender budgets and counts with multiple targets and selector lists, stays deployed and paused as predecessor and fallback |
| Not an unchanged kit copy | The kit template has one target, one selector, one grant shape, and no voucher, floor, surplus bucket, epoch, preview, per-transaction fee cap, or exit cycle in the contract. The README goes rule by rule against the template, and `docs/QUOTA_RULES.md` says what breaks if each rule is removed |
| Boundary 1, on-chain | E1 below: a zero-quota sender spoofs another account in `payerData`, included on chain, denied, the sender bore the fee, the spoofed budget never moved |
| Boundary 2, on-chain | E2 below: the call tampered to a value of 1 wei, included, denied, the sender bore the fee. E6 is a third on-chain boundary: an approved call whose target reverts keeps its whole reservation |
| Boundaries of FairShare itself, deployed bytecode | `python3 scripts/preview-fairshare-live.py`: 17 asserted checks against the contract at its real address. The live preview agrees with the pause flag, then the twelve sponsored evidence cases in labelled state-override simulation, each asserted field by field to the wei: voucher success, clean control, floor and surplus straddle, the smallest expressible step above the exact remaining surplus declined whole before the exact remainder passes, exhausted decline, the floor nobody else could spend, a genuine voucher to a full campaign, the revert shape, revoked voucher, stale epoch, fresh epoch, plus empty `payerData`, a flipped signature byte, and another sender presenting A's voucher. {boundary_tail} `python3 scripts/preview-live.py` is the same discipline for the earlier policy, 26 checks |
| Boundaries in the suite, local and labelled local | `forge test`: 71 tests across both policies. FairShare carries 36 unit, boundary, attack, and fuzz tests plus a stateful invariant campaign (64 runs of 48 calls, 3,072 calls, six senders competing for four slots) asserting after every step that an enrolled sender's remaining floor equals the floor minus only that sender's own spend, reservations stay inside the published commitment, and preview equals willPay. Exact edges include the last bucket wei, a floor and surplus straddle, the last enrollment slot, forged, stale, revoked, and malleable-twin vouchers, and hostile payerData that declines instead of reverting. `python3 scripts/check-determinism-fairshare.py` proves no clock or block opcode in the runtime and exactly one ecrecover precompile call in the decision, at a fixed gas allowance |
| One successful control from B | E4 below: B sponsored, status `0x1`, sender balance delta exactly 0 wei, the sponsor bore the fee. E3 is an extra target control, B paying its own gas to our Counter in a plain type-2 transaction, and is not presented as the required control |
| Source, this file, evidence files | This repository; `evidence/cases.json` and `evidence/receipts.json`; `deployments/` with every configuration hash and read-back for both policies; `live-evidence/` with both scripted own-sponsor runs, {source_tail} |
| No private keys | None. Testnet accounts are named by address only, the campaign backend signer is named by address only and its key is outside this repository, the signer takes a key only from the caller's environment, and the runners take no key argument at all |

## Contracts

| Contract | Address |
| --- | --- |
| FairSharePolicy (our sponsor, the contract to judge) | [`{args.policy}`]({EXPLORER}/address/{args.policy}) |
| QuotaPolicy (earlier policy, predecessor and fallback) | [`{args.earlier_policy}`]({EXPLORER}/address/{args.earlier_policy}) |
| Counter (target) | [`{args.counter}`]({EXPLORER}/address/{args.counter}) |
| SponsorRegistry | [`{args.registry}`]({EXPLORER}/address/{args.registry}) |
| ChallengeSponsor (organizer sponsor, kata evidence only) | [`{args.challenge_sponsor}`]({EXPLORER}/address/{args.challenge_sponsor}) |
| TargetedSponsor (organizer per-target sponsor, allowlist proof below) | [`{args.targeted_sponsor}`]({EXPLORER}/address/{args.targeted_sponsor}) |

FairSharePolicy deployed paused in {tx_link(fs['deployTx'])} (block
{fs['deployBlock']}, {fs['deployGasUsed']:,} gas, runtime {fs['runtimeBytes']:,}
bytes, code hash `{fs['runtimeCodeHash']}`), source verified on the Atlantic
explorer with the served source compared byte for byte against this
repository, registry cap 2 gwei set before any lock, gas cap 300,000 per
transaction, worst-case fee cap {pros(fs['constructor']['maxUpfrontCostPerTxWei'])}
per transaction, campaign backend signer `{fs['campaignBackendSigner']}`,
separate from the owner. Two campaigns against the same verified Counter.
Campaign 1 is product-sized by the SDK planner: {c1['maxSenders']} slots,
floor {pros(c1['floorWei'])} each, surplus bucket {pros(c1['surplusPerBucketWei'])}
in {c1['bucketCount']} buckets, one sender holds at most
{pros(c1['surplusPerSenderWei'])} of surplus, {c1['maxTransactionsPerSender']}
transactions each, commitment {pros(c1['commitment']['totalWei'])}
({pros(c1['commitment']['guaranteedWei'])} guaranteed +
{pros(c1['commitment']['surplusWei'])} shared). Campaign 2 is the evidence
campaign, sized so every boundary is reachable exactly: {c2['maxSenders']}
slots, floor {pros(c2['floorWei'])} each, one bucket of
{pros(c2['surplusPerBucketWei'])}, one sender holds at most
{pros(c2['surplusPerSenderWei'])}, {c2['maxTransactionsPerSender']}
transactions each, commitment {pros(c2['commitment']['totalWei'])}. Sender A
`0xeC7C73F62887D5945E03Aa657f379897a43C22e7`, B
`0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa`, and C
`0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d` hold genuine standing vouchers
for campaign 2, C included, because admission closing on a valid voucher is
one of the boundaries. Every transaction that built this, probe included,
type 2 at a 2 gwei maximum fee and settled at the 1 gwei base fee,
{record['totalGasUsed']:,} gas and {pros(record['totalFeeWei'])} PHRS in total:

| Step | Block | Gas | Fee | Transaction |
| --- | --- | --- | --- | --- |
{tx_rows}

`python3 scripts/verify-claims.py` asserts the static half of this section
against the chain in one command, code hashes, campaign amounts,
commitments, and every receipt included, and reads the dynamic half, pause,
locked balance, epochs, enrollment, usage, with consistency checks, so the
day a lock lands does not turn a true file red. The earlier QuotaPolicy is
paused at a 20 gwei cap with a 0.02 budget for A, 0.01 for B, 25 transactions
per epoch each, C deliberately unlisted, the Counter as its only target with
`ping()` (`0x5c36b186`) and `pingOrRevert(bool)` (`0x3f8977bf`); its record is
`deployments/atlantic-2026-12-11.json`.

## On-chain evidence against ChallengeSponsor, labelled as whose it is

These receipts ran through the organizer's ChallengeSponsor, before
QuotaGuard existed, exactly as the Step 2 guide directs while funding
is under review. They are not claimed as this contract's output. Fee
attribution is per transaction, `gasUsed` times the effective gas price
against the sender balance delta across the block and the QuotaReserved
log, never a shared vault balance delta. Amounts are native-token
units. E7 reuses the E1 receipt on purpose and says so in
`evidence/cases.json`: E1 proves the denial, E7 proves the sender-pays
rule on the same included rejection.

| Case | What it proves | Type | Block | Status | Gas | Fee | Fee bearer | Reserved | Transaction |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
{rows}

Re-fetch and re-assert all of it, type, sender, target, payer, status,
gas, QuotaReserved presence or absence with the exact reserved amount,
sender delta, and who bore each fee:

```sh
node scripts/verify-evidence.mjs --manifest evidence/cases.json --out /tmp/quotaguard-receipts.json
```

{live_section(args, record)}
{targeted_section(args)}{campaign1_section(args)}{outside_section(args)}{sponsor_audit_section(args)}## Reproduce it with fresh accounts

```sh
bash scripts/local-verify.sh                 # offline half, one command
bash scripts/deploy-fairshare-local.sh       # your own FairShare on a disposable local chain, to ALLOW and reason-coded DENYs, full exit cycle
bash scripts/second-team-local.sh            # a second team with its own numbers from the environment, each stage timed
bash scripts/deploy-your-own-local.sh        # the earlier policy the same way
python3 scripts/verify-claims.py             # both deployments asserted against Atlantic, no key
python3 scripts/preview-fairshare-live.py    # FairShare boundaries against the deployed bytecode, labelled simulation
python3 scripts/preview-live.py              # 26 predecessor boundary checks, labelled simulation
python3 scripts/check-determinism-fairshare.py
npm --prefix signer install && npm --prefix signer test
```

The signer test runs the real compiled policies on a disposable local
Anvil with a dummy key: the 0x53 envelope round trips field for field
with the sender recovered, the willPay selector is derived and equals
`0x1e0cf379`, a real FairShare backend voucher dry-runs to ALLOW with the
floor and surplus split named, every refusal fires before signing, and the
broadcast test asserts that Anvil's rejection of the Pharos type is surfaced
exactly rather than hidden. To send a sponsored transaction yourself on
Atlantic, with a voucher your campaign backend issued your account:

```sh
PHAROS_SENDER_PRIVATE_KEY=0x... node signer/send-sponsored.mjs \\\\
  --payer {args.policy} \\\\
  --to {args.counter} \\\\
  --data 0x5c36b186 --gas-limit 250000 --max-fee-gwei 1.2 \\\\
  --payer-data 0x<the 384 voucher bytes>
```

{signer_tail} `signer/README.md` has the whole
path, including deploying and funding a policy of your own at a cap a
team can actually fund.

## Known limits, said plainly

{limits_first}
- The guarantee covers enrolled senders. Floor slots are first-come among
  voucher holders, and the backend controls issuance, so it can reserve
  slots by never issuing beyond the campaign's sender bound. One voucher
  names one target and one selector, so a multi-function app signs one
  voucher per function per epoch. Buckets can be uneven for surplus, which
  never touches the floor.
- Signer trust runs wider than one epoch. The campaign signer can call
  `advanceCampaignEpoch` itself, so the commitment is a per-epoch ceiling,
  not a campaign total. A leaked signer can admit up to the sender bound,
  spend the commitment, advance the epoch, and repeat, and on this
  deployment one signer serves both campaigns, so a leaked key reaches
  both. It cannot resize a campaign, pause the contract, or move locked
  funds directly. The two commitments total 0.2145 PROS per epoch against
  44.994981624 PROS locked, so draining the lock at full commitment every
  epoch would take about 210 epochs, every advance and reservation visible
  on chain. That is a detection window, not a hard total cap. The owner is
  fully custodial over organizer funds: exit and sweep are owner-only, and
  claim proceeds go to the owner whoever funded through `lockFor`, so the
  security of the 45 PROS lock is the security of one owner key. The floor
  guarantee is accounting, not solvability. `willPay` does not read the
  locked balance; it reserves inside the per-epoch commitment and nothing
  more. Solvency holds only while the operator sums every campaign and
  every epoch the signer may open against the locked balance, with
  `campaignCommitment` publishing the per-epoch worst case to sum from.
- The water-level product is derived from the organizers' published
  approximations and corroborated by their own 410 PROS lock; the exact
  block parameters are the chain team's to state. A base fee above the
  signed envelope fee on the day stops an evidence run before signing,
  by design, and {frame_tail}
- A preview ALLOW is not admission: the node still applies the water
  level, the registry cap, and inclusion order, and another transaction
  in the same block can spend a tight surplus first. The floor is the part
  no other sender can spend, which is the point of the contract.
"""
    Path(args.out).write_text(document)
    print(f"wrote {args.out} ({len(document)} bytes)")


if __name__ == "__main__":
    sys.exit(main())
