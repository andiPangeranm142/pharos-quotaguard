#!/usr/bin/env python3
"""Prove the compiled QuotaGuard decision path has no environment inputs.

Run `forge build --build-info --force` first. The script disassembles the
deployed runtime, decodes solc's source map, and rejects any clock, block,
balance, gas-environment, chain-id, transient-storage, return-data, or
external-call opcode whose originating source range lies in willPay,
preview, or their internal decision helpers. It also checks that
clock/block opcodes are absent from the whole runtime.
Admin-only registry calls and native sweeps are intentionally outside the
decision path and are reported separately.

Stale build info is rejected before any opcode is judged: every src/
source embedded in the build info must hash-identically match the file on
disk, and the deployed bytecode in the build info must match the compiled
artifact in out/. A build info left over from an older source tree proves
nothing about the current one, so it fails instead of passing quietly.
"""

import glob
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISION_FUNCTIONS = ["willPay", "preview", "_evaluate", "_decline", "_currentUsage"]
FORBIDDEN = {
    0x31: "BALANCE", 0x32: "ORIGIN", 0x3A: "GASPRICE",
    0x3B: "EXTCODESIZE", 0x3C: "EXTCODECOPY", 0x3D: "RETURNDATASIZE",
    0x3E: "RETURNDATACOPY", 0x3F: "EXTCODEHASH",
    0x40: "BLOCKHASH", 0x41: "COINBASE", 0x42: "TIMESTAMP",
    0x43: "NUMBER", 0x44: "PREVRANDAO", 0x45: "GASLIMIT",
    0x46: "CHAINID", 0x47: "SELFBALANCE", 0x48: "BASEFEE",
    0x49: "BLOBHASH", 0x4A: "BLOBBASEFEE", 0x5A: "GAS",
    0x5C: "TLOAD", 0x5D: "TSTORE", 0xF0: "CREATE",
    0xF1: "CALL", 0xF2: "CALLCODE", 0xF4: "DELEGATECALL",
    0xF5: "CREATE2", 0xFA: "STATICCALL", 0xFF: "SELFDESTRUCT",
}
CLOCK_OR_BLOCK = {0x40, 0x41, 0x42, 0x43, 0x44, 0x45, 0x48, 0x49, 0x4A}


def function_range(source: str, name: str) -> tuple[int, int]:
    match = re.search(rf"\bfunction\s+{re.escape(name)}\s*\(", source)
    if not match:
        raise SystemExit(f"function not found: {name}")
    brace = source.index("{", match.end())
    depth = 0
    for i in range(brace, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return match.start(), i + 1
    raise SystemExit(f"unterminated function: {name}")


def disassemble(code: bytes):
    pc = 0
    while pc < len(code):
        op = code[pc]
        yield pc, op
        pc += 1 + (op - 0x5F if 0x60 <= op <= 0x7F else 0)


def decode_source_map(raw: str):
    entries = []
    last = [0, 0, -1, "-", 0]
    for item in raw.split(";"):
        fields = item.split(":") if item else []
        current = last[:]
        for i, value in enumerate(fields):
            if value != "":
                current[i] = value if i == 3 else int(value)
        entries.append(tuple(current))
        last = current
    return entries


def stale_problems(build, source_path: str, contract_name: str, deployed_object: str):
    """Reasons this build info does not describe the current source tree.

    Only src/ sources are hash-compared: Foundry rewrites test and script
    sources in the build-info input (its deploy-helper preprocessing), so
    those embedded copies legitimately differ from disk even in a fresh
    build, while the contract sources under src/ are embedded verbatim.
    The artifact comparison then ties the judged bytecode to the compiled
    output a reviewer would deploy or verify.
    """
    problems = []
    input_sources = build.get("input", {}).get("sources", {})
    if source_path not in input_sources:
        problems.append(f"{source_path} is absent from the build-info input sources")
    checked = 0
    for path, entry in sorted(input_sources.items()):
        if not path.startswith("src/") or ".." in Path(path).parts:
            continue
        content = entry.get("content") if isinstance(entry, dict) else None
        disk_path = ROOT / path
        if content is None:
            problems.append(f"{path}: build info embeds no source content to verify")
        elif not disk_path.is_file():
            problems.append(f"{path}: in build info but missing on disk")
        elif hashlib.sha256(content.encode()).digest() != hashlib.sha256(
            disk_path.read_bytes()
        ).digest():
            problems.append(f"{path}: build-info source hash differs from disk source hash")
        else:
            checked += 1
    if checked == 0 and not problems:
        problems.append("no src/ source in the build info could be hash-verified")
    artifact_path = ROOT / "out" / Path(source_path).name / f"{contract_name}.json"
    try:
        artifact = json.loads(artifact_path.read_text())
        artifact_object = artifact["deployedBytecode"]["object"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        problems.append(f"{artifact_path.relative_to(ROOT)}: missing or unreadable artifact")
    else:
        if artifact_object.removeprefix("0x") != deployed_object.removeprefix("0x"):
            problems.append(
                f"{artifact_path.relative_to(ROOT)}: artifact deployedBytecode "
                "differs from build-info deployedBytecode"
            )
    return problems, checked


def main() -> int:
    source_path = "src/QuotaPolicy.sol"
    contract_name = "QuotaPolicy"
    builds = sorted(
        glob.glob(str(ROOT / "out/build-info/*.json")),
        key=lambda f: Path(f).stat().st_mtime,
        reverse=True,
    )
    build = None
    for candidate in builds:
        try:
            parsed = json.loads(Path(candidate).read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if source_path in parsed.get("output", {}).get("sources", {}):
            build = parsed
            break
    if build is None:
        print("missing build info; run forge build --build-info --force", file=sys.stderr)
        return 2
    source = (ROOT / source_path).read_text()
    source_id = build["output"]["sources"][source_path]["id"]
    contract = build["output"]["contracts"][source_path][contract_name]
    deployed = contract["evm"]["deployedBytecode"]
    problems, checked_sources = stale_problems(
        build, source_path, contract_name, deployed["object"]
    )
    if problems:
        print("STALE BUILD INFO REJECTED:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(
            "run forge build --build-info --force, then re-run this check",
            file=sys.stderr,
        )
        return 2
    print(
        f"build-info freshness: {checked_sources} src/ source(s) hash-match disk, "
        "artifact deployedBytecode matches build info"
    )
    code = bytes.fromhex(deployed["object"].removeprefix("0x"))
    mappings = decode_source_map(deployed["sourceMap"])
    # solc's source map covers executable instructions only; bytes after it
    # are the CBOR metadata trailer, not code.
    instructions = list(disassemble(code))[: len(mappings)]

    ranges = {name: function_range(source, name) for name in DECISION_FUNCTIONS}
    violations = []
    global_clock = []
    admin_environment = []
    mapped_decision = 0

    for (pc, op), (start, length, file_id, _jump, _modifier) in zip(instructions, mappings):
        if op in CLOCK_OR_BLOCK:
            global_clock.append((pc, FORBIDDEN[op]))
        owner = None
        if file_id == source_id:
            for name, (lo, hi) in ranges.items():
                if lo <= start < hi:
                    owner = name
                    break
        if owner:
            mapped_decision += 1
            if op in FORBIDDEN:
                violations.append((pc, FORBIDDEN[op], owner, start, length))
        elif op in FORBIDDEN:
            admin_environment.append((pc, FORBIDDEN[op], file_id, start))

    print(f"runtime: {len(code)} bytes, {len(instructions)} instructions")
    print(f"instructions source-mapped to decision functions: {mapped_decision}")
    print("decision functions: " + ", ".join(DECISION_FUNCTIONS))
    print(f"clock/block opcodes in whole runtime: {global_clock or 'none'}")
    print(f"forbidden opcodes in decision path: {violations or 'none'}")
    counts = {}
    for _, name, _, _ in admin_environment:
        counts[name] = counts.get(name, 0) + 1
    print(f"environment/external opcodes outside decision path (admin/registry): {counts}")
    if violations or global_clock or mapped_decision == 0:
        print("DETERMINISM CHECK: FAIL")
        return 1
    print("DETERMINISM CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
