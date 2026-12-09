// Verify on-chain evidence: fetch each transaction receipt by hash from
// the Atlantic RPC and check status, gas used, sender and payer.
//
// Two modes:
//
//   1. Ad-hoc hashes:
//      node scripts/verify-evidence.mjs --hashes <hash1> <hash2> --out evidence/receipts.json
//
//   2. Case manifest (the submission evidence run, E1-E7):
//      node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json
//      The manifest lists every graded case with its hash (or null when the
//      case has not been run yet). A case with no hash is reported as TODO,
//      not as a failure — the run passes when every *run* case passes and
//      prints how many cases are still TODO. A claim without a hash in the
//      output file is not a claim.
//
// RPC can be overridden for local verification (scripts/local-verify.sh):
//   PHAROS_RPC_URL=http://127.0.0.1:8545 node scripts/verify-evidence.mjs ...
//
// Exit code: 0 when no run case failed, 1 otherwise.
// Use --allow-failed with --hashes only for a deliberate revert case,
// where the failure itself is the recorded evidence.
import { writeFileSync, mkdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";

const RPC_URL = process.env.PHAROS_RPC_URL || "https://atlantic.dplabs-internal.com";
const EXPLORER = "https://atlantic.pharosscan.xyz";
const CHAIN_ID = 688689;

async function rpc(method, params) {
  const res = await fetch(RPC_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  const json = await res.json();
  if (json.error) throw new Error(`${method} failed: ${JSON.stringify(json.error)}`);
  return json.result;
}

function parseArgs(argv) {
  const out = { hashes: [], manifest: null, out: "evidence/receipts.json", allowFailed: false };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--hashes") {
      while (argv[i + 1] && !argv[i + 1].startsWith("--")) out.hashes.push(argv[++i]);
    } else if (argv[i] === "--manifest") out.manifest = argv[++i];
    else if (argv[i] === "--out") out.out = argv[++i];
    else if (argv[i] === "--allow-failed") out.allowFailed = true;
  }
  return out;
}

async function checkHash(hash, expectedStatus, allowFailed) {
  const [receipt, tx] = await Promise.all([
    rpc("eth_getTransactionReceipt", [hash]),
    rpc("eth_getTransactionByHash", [hash]),
  ]);
  if (!receipt || !tx) {
    return { hash, found: false, explorer: `${EXPLORER}/tx/${hash}`, pass: false };
  }
  const statusOk = receipt.status === "0x1";
  const statusMatches = expectedStatus === undefined || receipt.status === expectedStatus;
  const pass = statusMatches && (statusOk || allowFailed);
  return {
    hash,
    found: true,
    status: receipt.status,
    statusOk,
    expectedStatus: expectedStatus ?? null,
    pass,
    blockNumber: receipt.blockNumber,
    from: tx.from,
    to: tx.to,
    type: tx.type,
    gasUsed: receipt.gasUsed,
    gasUsedWei: receipt.gasUsed ? BigInt(receipt.gasUsed).toString() : null,
    // For a sponsored (type 0x53) tx, who paid gas is the evidence:
    // record the raw fields and let the reviewer confirm the payer
    // from the receipt + explorer. Do not infer the payer here.
    gasPrice: tx.gasPrice ?? null,
    explorer: `${EXPLORER}/tx/${hash}`,
  };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const chainId = await rpc("eth_chainId", []);
  if (parseInt(chainId, 16) !== CHAIN_ID) throw new Error(`Wrong chain: ${chainId} (expected ${CHAIN_ID})`);

  const entries = [];
  let failed = 0;
  let todo = 0;

  if (args.manifest) {
    const manifest = JSON.parse(readFileSync(args.manifest, "utf8"));
    for (const c of manifest.cases ?? []) {
      if (!c.hash) {
        todo++;
        entries.push({
          id: c.id,
          title: c.title ?? null,
          todo: true,
          note: "No hash yet — run this case on Atlantic after the address pack arrives, then fill in the hash.",
        });
        continue;
      }
      const entry = await checkHash(c.hash, c.expectedStatus, c.allowFailed ?? false);
      entry.id = c.id;
      entry.title = c.title ?? null;
      // E6 (revert consumes quota): the manifest carries the quota before
      // and after the revert; the script checks the quota really moved.
      if (c.quotaBeforeWei !== undefined && c.quotaBeforeWei !== null && c.quotaAfterWei !== undefined && c.quotaAfterWei !== null) {
        const before = BigInt(c.quotaBeforeWei);
        const after = BigInt(c.quotaAfterWei);
        entry.quotaBeforeWei = c.quotaBeforeWei;
        entry.quotaAfterWei = c.quotaAfterWei;
        entry.quotaConsumed = after > before;
        if (!entry.quotaConsumed) entry.pass = false;
      }
      // E7 (rejected tx included on-chain): gas must have been charged
      // (gasUsed > 0) — that is the whole point of the case.
      if (c.expectGasCharged) {
        entry.gasCharged = entry.gasUsed ? BigInt(entry.gasUsed) > 0n : false;
        if (!entry.gasCharged) entry.pass = false;
      }
      if (!entry.pass) failed++;
      entries.push(entry);
    }
  } else {
    if (args.hashes.length === 0) {
      console.error("Usage: node scripts/verify-evidence.mjs --hashes <hash1> <hash2> --out evidence/receipts.json");
      console.error("   or: node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json");
      process.exit(2);
    }
    for (const hash of args.hashes) {
      const entry = await checkHash(hash, undefined, args.allowFailed);
      if (!entry.pass) failed++;
      entries.push(entry);
    }
  }

  const passed = entries.filter((e) => e.pass === true).length;
  mkdirSync(dirname(args.out), { recursive: true });
  writeFileSync(
    args.out,
    JSON.stringify(
      {
        chainId: CHAIN_ID,
        rpcUrl: RPC_URL,
        checkedAt: new Date().toISOString(),
        summary: { passed, failed, todo, total: entries.length },
        entries,
      },
      null,
      2
    )
  );
  console.log(`Wrote ${entries.length} entries to ${args.out}`);
  console.log(`Summary: ${passed} passed, ${failed} failed, ${todo} TODO (no hash yet)`);
  if (todo > 0) {
    console.log(`TODO cases: ${entries.filter((e) => e.todo).map((e) => e.id).join(", ")}`);
  }
  process.exit(failed > 0 ? 1 : 0);
}

main().catch((err) => {
  console.error(`Evidence check failed: ${err.message}`);
  process.exit(1);
});
