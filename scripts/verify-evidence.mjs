// Verify on-chain evidence field by field, with fee attribution.
//
//   node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json
//   node scripts/verify-evidence.mjs --hashes <hash1> <hash2> --out evidence/receipts.json
//
// A receipt status alone proves very little, so a manifest case carries
// an expect block and every non-null field is asserted against the chain:
// transaction type (0x53 or 0x2), sender, target, payer, status, gas
// used, value, QuotaReserved presence or absence and the exact reserved
// amount, the sender balance delta between the block before and the
// block itself, and who bore the fee. Fee attribution is arithmetic, not
// an explorer label: fee = gasUsed * effectiveGasPrice, a sponsored
// sender must move by exactly 0, and a sender-paid case must move by
// exactly the fee (plus the value, when a successful call delivered it).
// If any other transaction in the same block touches the sender, the
// delta cannot be attributed to this case alone and the case fails
// instead of guessing.
//
// A case with no hash yet is TODO, not a failure. Any asserted mismatch
// exits 1. Read-only: this script has no key and sends nothing.
//
// RPC can be pointed elsewhere for local verification:
//   PHAROS_RPC_URL=http://127.0.0.1:8545 node scripts/verify-evidence.mjs ...
import { writeFileSync, mkdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";

const RPC_URL = process.env.PHAROS_RPC_URL || "https://atlantic.dplabs-internal.com";
const EXPLORER = "https://atlantic.pharosscan.xyz";
const CHAIN_ID = 688689;

async function rpc(method, params) {
  let last;
  for (let attempt = 0; attempt < 6; attempt++) {
    try {
      const res = await fetch(RPC_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
      });
      const json = await res.json();
      if (json.error) throw new Error(`${method} failed: ${JSON.stringify(json.error)}`);
      return json.result;
    } catch (err) {
      if (String(err.message).includes("failed:")) throw err;
      last = err;
      await new Promise((r) => setTimeout(r, 2000 * (attempt + 1)));
    }
  }
  throw new Error(`RPC transport failed after retries: ${last}`);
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

const lower = (v) => (v ?? null) && String(v).toLowerCase();

async function checkCase(c, sponsor) {
  const hash = c.hash;
  const [receipt, tx] = await Promise.all([
    rpc("eth_getTransactionReceipt", [hash]),
    rpc("eth_getTransactionByHash", [hash]),
  ]);
  if (!receipt || !tx) {
    return { id: c.id ?? null, hash, found: false, explorer: `${EXPLORER}/tx/${hash}`, pass: false, failures: ["no receipt on chain"] };
  }
  const expect = c.expect ?? {};
  const failures = [];
  const assert = (name, got, want) => {
    if (want !== undefined && want !== null && got !== want) {
      failures.push(`${name}: got ${got}, expected ${want}`);
    }
  };

  const block = BigInt(receipt.blockNumber);
  const gasUsed = BigInt(receipt.gasUsed);
  const effectiveGasPrice = BigInt(receipt.effectiveGasPrice ?? tx.gasPrice ?? "0x0");
  const feeWei = gasUsed * effectiveGasPrice;
  const valueWei = BigInt(tx.value ?? "0x0");

  assert("status", receipt.status, c.expectedStatus);
  if (c.expectedStatus === undefined && receipt.status !== "0x1" && !c.allowFailed) {
    failures.push(`status: got ${receipt.status}, expected 0x1 (or set allowFailed)`);
  }
  assert("type", tx.type, expect.type);
  assert("receipt type", receipt.type ?? tx.type, expect.type);
  assert("from", lower(tx.from), lower(expect.from));
  assert("to", lower(tx.to), lower(expect.to));
  if (expect.payer === "none") { if (tx.payer) failures.push(`payer: got ${tx.payer}, expected none`); }
  else assert("payer", lower(tx.payer), lower(expect.payer));
  assert("gasUsed", Number(gasUsed), expect.gasUsed);
  assert("valueWei", valueWei.toString(), expect.valueWei);

  // QuotaReserved, from the sponsor the manifest names, never from a
  // lookalike log in the same receipt.
  const topic = lower(sponsor?.quotaReservedTopic);
  const reservedLogs = (receipt.logs ?? []).filter(
    (l) => lower(l.address) === lower(sponsor?.address) && lower(l.topics?.[0]) === topic
  );
  let reservedWei = null;
  if (expect.quotaReserved === "present") {
    if (reservedLogs.length !== 1) failures.push(`QuotaReserved: got ${reservedLogs.length} logs, expected 1`);
    else {
      reservedWei = BigInt("0x" + reservedLogs[0].data.slice(2, 66)).toString();
      assert("reservedWei", reservedWei, expect.reservedWei);
      assert("QuotaReserved sender", "0x" + reservedLogs[0].topics[1].slice(-40).toLowerCase(), lower(tx.from));
    }
  } else if (expect.quotaReserved === "absent" && reservedLogs.length !== 0) {
    failures.push(`QuotaReserved: got ${reservedLogs.length} logs, expected none`);
  }

  // Sender delta across the block, only when this case is the sole
  // transaction in that block touching the sender.
  let senderDeltaWei = null;
  let feeBearer = null;
  if (expect.feeBearer) {
    const blk = await rpc("eth_getBlockByNumber", [receipt.blockNumber, true]);
    const touching = (blk.transactions ?? []).filter(
      (t) => lower(t.from) === lower(tx.from) || lower(t.to) === lower(tx.from)
    );
    if (touching.length !== 1 || lower(touching[0].hash) !== lower(hash)) {
      failures.push(`balance delta: ${touching.length} transactions in block ${block} touch the sender, attribution would be a guess`);
    } else {
      const before = BigInt(await rpc("eth_getBalance", [tx.from, "0x" + (block - 1n).toString(16)]));
      const after = BigInt(await rpc("eth_getBalance", [tx.from, receipt.blockNumber]));
      const delta = after - before;
      senderDeltaWei = delta.toString();
      const delivered = receipt.status === "0x1" ? valueWei : 0n;
      if (delta === -delivered) feeBearer = "sponsor";
      else if (delta === -(feeWei + delivered)) feeBearer = "sender";
      else failures.push(`balance delta ${delta} matches neither sponsor-paid (${-delivered}) nor sender-paid (${-(feeWei + delivered)})`);
      assert("feeBearer", feeBearer, expect.feeBearer);
    }
  }

  if (c.quotaBeforeWei != null && c.quotaAfterWei != null && !(BigInt(c.quotaAfterWei) > BigInt(c.quotaBeforeWei))) {
    failures.push("quota did not increase across the revert");
  }
  if (c.expectGasCharged && gasUsed === 0n) failures.push("included rejection charged no gas");

  return {
    id: c.id ?? null,
    title: c.title ?? null,
    hash,
    found: true,
    pass: failures.length === 0,
    failures,
    status: receipt.status,
    type: tx.type,
    blockNumber: Number(block),
    from: tx.from,
    to: tx.to,
    payer: tx.payer ?? null,
    valueWei: valueWei.toString(),
    gasUsed: Number(gasUsed),
    effectiveGasPriceWei: effectiveGasPrice.toString(),
    feeWei: feeWei.toString(),
    feeBearer,
    senderDeltaWei,
    quotaReservedLogs: reservedLogs.length,
    reservedWei,
    quotaBeforeWei: c.quotaBeforeWei ?? null,
    quotaAfterWei: c.quotaAfterWei ?? null,
    explorer: `${EXPLORER}/tx/${hash}`,
  };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const chainId = await rpc("eth_chainId", []);
  if (parseInt(chainId, 16) !== CHAIN_ID) throw new Error(`Wrong chain: ${chainId} (expected ${CHAIN_ID})`);

  const entries = [];
  let todo = 0;
  if (args.manifest) {
    const manifest = JSON.parse(readFileSync(args.manifest, "utf8"));
    for (const c of manifest.cases ?? []) {
      if (!c.hash) {
        todo++;
        entries.push({ id: c.id, title: c.title ?? null, todo: true, note: "No hash yet: run this case on Atlantic, then fill in the hash." });
        continue;
      }
      const entry = await checkCase(c, manifest.sponsor);
      console.log(
        `${entry.pass ? "PASS" : "FAIL"}  ${entry.id}  type ${entry.type}  status ${entry.status}` +
        `  gas ${entry.gasUsed}  fee ${entry.feeWei} wei borne by ${entry.feeBearer}` +
        `  sender delta ${entry.senderDeltaWei}  QuotaReserved ${entry.quotaReservedLogs}` +
        (entry.failures.length ? `\n      ${entry.failures.join("\n      ")}` : "")
      );
      entries.push(entry);
    }
  } else {
    if (args.hashes.length === 0) {
      console.error("Usage: node scripts/verify-evidence.mjs --manifest evidence/cases.json --out evidence/receipts.json");
      console.error("   or: node scripts/verify-evidence.mjs --hashes <hash1> <hash2> --out evidence/receipts.json");
      process.exit(2);
    }
    for (const hash of args.hashes) entries.push(await checkCase({ hash, allowFailed: args.allowFailed }, null));
  }

  const passed = entries.filter((e) => e.pass === true).length;
  const failed = entries.filter((e) => e.pass === false).length;
  mkdirSync(dirname(args.out), { recursive: true });
  writeFileSync(args.out, JSON.stringify({
    chainId: CHAIN_ID, rpcUrl: RPC_URL, checkedAt: new Date().toISOString(),
    summary: { passed, failed, todo, total: entries.length }, entries,
  }, null, 2) + "\n");
  console.log(`Wrote ${entries.length} entries to ${args.out}`);
  console.log(`Summary: ${passed} passed, ${failed} failed, ${todo} TODO (no hash yet)`);
  if (todo > 0) console.log(`TODO cases: ${entries.filter((e) => e.todo).map((e) => e.id).join(", ")}`);
  process.exit(failed > 0 ? 1 : 0);
}

main().catch((err) => {
  console.error(`Evidence check failed: ${err.message}`);
  process.exit(1);
});
