// Preflight Guard — check a transaction against the on-chain QuotaPolicy
// BEFORE it is built or sent. Read-only: no private key is needed or used.
// Usage:
//   node src/preflight.mjs check --from <addr> --to <addr> --data 0x --gas-limit 100000
//   node src/preflight.mjs check --from <addr> --to <addr> --data <calldata>
//       (no --gas-limit: gas is estimated from --data with eth_estimateGas)
// Exit code 0 = ALLOW, 1 = DENY (or error). The guard reads the on-chain
// decision instead of re-implementing the policy, so the guard and the
// contract can never disagree.
import { ethers } from "ethers";
import { config, assertConfigured } from "./pharos-config.mjs";

const POLICY_ABI = [
  "function checkWillPay(address sender, address target, uint256 gasLimit, uint256 gasPrice) view returns (bool allowed, bytes32 reason)",
  "function maxGasPerTx() view returns (uint256)",
  "function quotaPerSender() view returns (uint256)",
];
const POOL_ABI = ["function remainingQuota(address sender) view returns (uint256)"];

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith("--")) out[argv[i].slice(2)] = argv[i + 1];
  }
  return out;
}

function decodeReason(bytes32) {
  return ethers.decodeBytes32String(bytes32);
}

async function main() {
  const [command, ...rest] = process.argv.slice(2);
  if (command !== "check") {
    console.log("Usage: node src/preflight.mjs check --from <addr> --to <addr> --data <hex> --gas-limit <n>");
    process.exit(2);
  }
  const args = parseArgs(rest);
  const from = args.from;
  const to = args.to;
  const data = args.data ?? "0x";
  if (!from || !to || !ethers.isAddress(from) || !ethers.isAddress(to)) {
    console.error("DENY: --from and --to must be valid addresses.");
    process.exit(1);
  }

  assertConfigured(["quotaPolicyAddress", "sponsorPoolAddress"]);

  const provider = new ethers.JsonRpcProvider(config.rpcUrl);
  const network = await provider.getNetwork();
  if (Number(network.chainId) !== config.chainId) {
    console.error(`DENY: connected to chain ${network.chainId}, expected ${config.chainId}.`);
    process.exit(1);
  }
  const gasPrice = (await provider.getFeeData()).gasPrice ?? 0n;

  // If the caller did not give a gas limit, estimate it from the calldata
  // instead of silently checking a made-up number: the policy decision
  // depends on the gas limit, so a guessed limit would make the verdict
  // meaningless. The estimate is reported back so the caller can see it.
  let gasLimit;
  let gasEstimated = false;
  if (args["gas-limit"] !== undefined) {
    gasLimit = BigInt(args["gas-limit"]);
  } else {
    gasLimit = await provider.estimateGas({ from, to, data });
    gasEstimated = true;
  }

  const policy = new ethers.Contract(config.quotaPolicyAddress, POLICY_ABI, provider);
  const pool = new ethers.Contract(config.sponsorPoolAddress, POOL_ABI, provider);

  const [allowed, reason] = await policy.checkWillPay(from, to, gasLimit, gasPrice);
  const remaining = await pool.remainingQuota(from);
  const verdict = allowed ? "ALLOW" : "DENY";
  console.log(
    JSON.stringify(
      {
        verdict,
        reason: decodeReason(reason),
        from,
        to,
        gasLimit: gasLimit.toString(),
        gasLimitEstimated: gasEstimated,
        gasPrice: gasPrice.toString(),
        worstCaseCostWei: (gasLimit * gasPrice).toString(),
        remainingQuotaWei: remaining.toString(),
        chainId: config.chainId,
      },
      null,
      2
    )
  );
  process.exit(allowed ? 0 : 1);
}

main().catch((err) => {
  console.error(`DENY: preflight failed: ${err.message}`);
  process.exit(1);
});
