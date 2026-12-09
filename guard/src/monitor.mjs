// Sponsor-pool monitor — polls quota usage and pool balance and appends
// one JSON line per observation to quota-log.jsonl. Read-only.
// Usage:
//   node src/monitor.mjs --watch --senders <addr1,addr2> [--interval 30]
//   node src/monitor.mjs --once --senders <addr1,addr2>
//       (one snapshot, then exit 0 — for CI and for reviewers who want a
//       single reading instead of an endless watch; also prints a
//       human-readable summary with PHRS amounts.)
// Stop a watch with Ctrl-C. The log is the sponsor-pool monitoring evidence.
import { ethers } from "ethers";
import { appendFileSync } from "node:fs";
import { config, assertConfigured } from "./pharos-config.mjs";

const POOL_ABI = [
  "function remainingQuota(address sender) view returns (uint256)",
  "function spentInWindow(address sender) view returns (uint256)",
  "function windowInfo() view returns (uint256 windowStart, uint256 windowSeconds, uint256 quotaPerSender, uint256 maxGasPerTx, uint256 cooldownSeconds)",
];

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith("--")) {
      const key = argv[i].slice(2);
      out[key] = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[i + 1] : true;
    }
  }
  return out;
}

function phrs(wei) {
  return ethers.formatEther(wei);
}

async function snapshot(provider, pool, senders) {
  const block = await provider.getBlockNumber();
  const balance = await provider.getBalance(config.sponsorPoolAddress);
  const [windowStart, windowSeconds, quotaPerSender, maxGasPerTx, cooldownSeconds] =
    await pool.windowInfo();
  const observations = [];
  for (const sender of senders) {
    const remaining = await pool.remainingQuota(sender);
    const spent = await pool.spentInWindow(sender);
    const line = JSON.stringify({
      timestamp: new Date().toISOString(),
      chainId: config.chainId,
      block,
      sender,
      remainingQuotaWei: remaining.toString(),
      remainingQuotaPHRS: phrs(remaining),
      spentInWindowWei: spent.toString(),
      spentInWindowPHRS: phrs(spent),
      quotaPerSenderWei: quotaPerSender.toString(),
      quotaPerSenderPHRS: phrs(quotaPerSender),
      poolBalanceWei: balance.toString(),
      poolBalancePHRS: phrs(balance),
      windowStart: windowStart.toString(),
      windowSeconds: windowSeconds.toString(),
      maxGasPerTx: maxGasPerTx.toString(),
      cooldownSeconds: cooldownSeconds.toString(),
    });
    appendFileSync("quota-log.jsonl", line + "\n");
    observations.push({ sender, remaining, spent, line });
  }
  return { block, balance, quotaPerSender, maxGasPerTx, cooldownSeconds, observations };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const once = args.once === true || args.once === "true";
  const senders = (args.senders ?? "").split(",").filter(Boolean);
  const intervalSec = Number(args.interval ?? "30");
  if (senders.length === 0) {
    console.error("Usage: node src/monitor.mjs --watch --senders <addr1,addr2> [--interval 30]");
    console.error("   or: node src/monitor.mjs --once --senders <addr1,addr2>");
    process.exit(2);
  }
  assertConfigured(["sponsorPoolAddress"]);

  const provider = new ethers.JsonRpcProvider(config.rpcUrl);
  const pool = new ethers.Contract(config.sponsorPoolAddress, POOL_ABI, provider);

  if (once) {
    const snap = await snapshot(provider, pool, senders);
    console.log(`Pool balance: ${phrs(snap.balance)} PHRS (block ${snap.block})`);
    console.log(
      `Policy: quota ${phrs(snap.quotaPerSender)} PHRS/sender, ` +
        `max gas ${snap.maxGasPerTx} per tx, cooldown ${snap.cooldownSeconds}s`
    );
    for (const obs of snap.observations) {
      console.log(
        `Sender ${obs.sender}: remaining ${phrs(obs.remaining)} PHRS, ` +
          `spent this window ${phrs(obs.spent)} PHRS`
      );
    }
    console.log("Snapshot written to quota-log.jsonl");
    process.exit(0);
  }

  console.log(`Monitoring ${senders.length} sender(s) every ${intervalSec}s. Logging to quota-log.jsonl.`);
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const snap = await snapshot(provider, pool, senders);
    for (const obs of snap.observations) console.log(obs.line);
    await new Promise((resolve) => setTimeout(resolve, intervalSec * 1000));
  }
}

main().catch((err) => {
  console.error(`Monitor failed: ${err.message}`);
  process.exit(1);
});
