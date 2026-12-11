// Quota monitor: polls the policy state and appends one JSON line per
// sender per observation to quota-log.jsonl. Read-only, no key.
// Usage:
//   node src/monitor.mjs --watch --senders <addr1,addr2> [--interval 30]
//   node src/monitor.mjs --once --senders <addr1,addr2>
//       (one snapshot, then exit 0, for CI and for reviewers who want a
//       single reading instead of an endless watch; also prints a
//       human-readable summary.)
// Stop a watch with Ctrl-C. Each reading carries the pause flag, the
// current epoch, the registry vault status (locked balance, gas-price
// cap, pending exit), and per-sender rule plus usage, all read from the
// contract itself. A paused policy with 0 locked is reported exactly
// that way; the monitor never dresses the state up.
import { ethers } from "ethers";
import { appendFileSync } from "node:fs";
import { config, assertConfigured, POLICY_ABI } from "./pharos-config.mjs";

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

function native(wei) {
  return ethers.formatEther(wei);
}

async function snapshot(provider, policy, senders) {
  const [block, paused, epoch, maxGasLimitPerTx, maxUpfrontCostPerTx, vault] =
    await Promise.all([
      provider.getBlockNumber(),
      policy.paused(),
      policy.currentEpoch(),
      policy.maxGasLimitPerTx(),
      policy.maxUpfrontCostPerTx(),
      policy.vaultStatus(),
    ]);
  const [lockedWei, maxGasPriceWei, pendingExitWei, exitReadyBlock, withdrawDelayBlocks] = vault;
  const observations = [];
  for (const sender of senders) {
    const [rule, usage] = await Promise.all([policy.senderRules(sender), policy.usageOf(sender)]);
    const [allowed, budgetWei, maxTransactions] = rule;
    const [, spentWei, remainingWei, transactions] = usage;
    const line = JSON.stringify({
      timestamp: new Date().toISOString(),
      chainId: config.chainId,
      block,
      policy: config.quotaPolicyAddress,
      paused,
      epoch: epoch.toString(),
      maxGasLimitPerTx: maxGasLimitPerTx.toString(),
      maxUpfrontCostPerTxWei: maxUpfrontCostPerTx.toString(),
      vaultLockedWei: lockedWei.toString(),
      vaultLocked: native(lockedWei),
      vaultMaxGasPriceWei: maxGasPriceWei.toString(),
      vaultPendingExitWei: pendingExitWei.toString(),
      vaultExitReadyBlock: exitReadyBlock.toString(),
      withdrawDelayBlocks: withdrawDelayBlocks.toString(),
      sender,
      senderAllowed: allowed,
      budgetWei: budgetWei.toString(),
      budget: native(budgetWei),
      spentWei: spentWei.toString(),
      spent: native(spentWei),
      remainingWei: remainingWei.toString(),
      remaining: native(remainingWei),
      transactions: transactions.toString(),
      maxTransactions: maxTransactions.toString(),
    });
    appendFileSync("quota-log.jsonl", line + "\n");
    observations.push({ sender, allowed, budgetWei, spentWei, remainingWei, transactions, maxTransactions, line });
  }
  return { block, paused, epoch, maxGasLimitPerTx, maxUpfrontCostPerTx, lockedWei, maxGasPriceWei, pendingExitWei, observations };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const once = args.once === true || args.once === "true";
  const senders = (typeof args.senders === "string" ? args.senders : "").split(",").filter(Boolean);
  const intervalSec = Number(args.interval ?? "30");
  if (senders.length === 0 || !senders.every((s) => ethers.isAddress(s))) {
    console.error("Usage: node src/monitor.mjs --watch --senders <addr1,addr2> [--interval 30]");
    console.error("   or: node src/monitor.mjs --once --senders <addr1,addr2>");
    process.exit(2);
  }
  assertConfigured(["quotaPolicyAddress"]);

  const provider = new ethers.JsonRpcProvider(config.rpcUrl);
  const network = await provider.getNetwork();
  if (Number(network.chainId) !== config.chainId) {
    console.error(`Monitor failed: connected to chain ${network.chainId}, expected ${config.chainId}.`);
    process.exit(1);
  }
  const policy = new ethers.Contract(config.quotaPolicyAddress, POLICY_ABI, provider);

  if (once) {
    const snap = await snapshot(provider, policy, senders);
    console.log(`Policy ${config.quotaPolicyAddress} (block ${snap.block})`);
    console.log(
      `State: ${snap.paused ? "PAUSED" : "active"}, epoch ${snap.epoch}, ` +
        `gas cap ${snap.maxGasLimitPerTx} per tx, worst-case fee cap ${native(snap.maxUpfrontCostPerTx)} per tx`
    );
    console.log(
      `Registry vault: locked ${native(snap.lockedWei)}, ` +
        `gas-price cap ${ethers.formatUnits(snap.maxGasPriceWei, "gwei")} gwei, ` +
        `pending exit ${native(snap.pendingExitWei)}`
    );
    for (const obs of snap.observations) {
      console.log(
        obs.allowed
          ? `Sender ${obs.sender}: remaining ${native(obs.remainingWei)} of ${native(obs.budgetWei)}, ` +
              `spent ${native(obs.spentWei)}, transactions ${obs.transactions}/${obs.maxTransactions} this epoch`
          : `Sender ${obs.sender}: not on the allowlist (every sponsored attempt is declined)`
      );
    }
    console.log("Snapshot written to quota-log.jsonl");
    process.exit(0);
  }

  console.log(`Monitoring ${senders.length} sender(s) every ${intervalSec}s. Logging to quota-log.jsonl.`);
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const snap = await snapshot(provider, policy, senders);
    for (const obs of snap.observations) console.log(obs.line);
    await new Promise((resolve) => setTimeout(resolve, intervalSec * 1000));
  }
}

main().catch((err) => {
  console.error(`Monitor failed: ${err.message}`);
  process.exit(1);
});
