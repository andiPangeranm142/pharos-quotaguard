// Preflight Guard: check a transaction against the on-chain QuotaPolicy
// BEFORE it is built or sent. Read-only: no private key is needed or used.
// Usage:
//   node src/preflight.mjs check --from <addr> --to <addr> --data 0x5c36b186 --gas-limit 200000
//   node src/preflight.mjs check --from <addr> --to <addr> --data <calldata>
//       (no --gas-limit: the target call is estimated with eth_estimateGas
//       and a willPay allowance is added, both reported in the output)
//   Optional: --max-fee-gwei <n> (default: the live gas price),
//             --value <wei> (default 0; the policy declines nonzero value)
// Exit code 0 = ALLOW, 1 = DENY (or error). The guard builds the same
// 8-field PaymentContext the node builds from a signed 0x53 transaction
// and asks the contract's preview(), which shares one decision function
// with willPay(). The guard re-implements no rule, so it cannot drift
// from the contract.
import { ethers } from "ethers";
import { config, assertConfigured, POLICY_ABI } from "./pharos-config.mjs";

// Gas headroom for the willPay frame itself when the limit is estimated.
// A standalone willPay estimate against the live contract measured
// 146,521 gas for a sender's first approval in an epoch (three cold
// usage slots; see the live-evidence dry run), intrinsic cost included;
// 150k covers that with margin and stays far under the 300k policy cap
// for the Counter calls this deployment allows.
const WILLPAY_GAS_ALLOWANCE = 150000n;

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith("--")) out[argv[i].slice(2)] = argv[i + 1];
  }
  return out;
}

async function main() {
  const [command, ...rest] = process.argv.slice(2);
  if (command !== "check") {
    console.log("Usage: node src/preflight.mjs check --from <addr> --to <addr> --data <hex> [--gas-limit <n>] [--max-fee-gwei <n>]");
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
  if (!ethers.isHexString(data)) {
    console.error("DENY: --data must be hex calldata, for example 0x5c36b186 for ping().");
    process.exit(1);
  }

  assertConfigured(["quotaPolicyAddress"]);

  const provider = new ethers.JsonRpcProvider(config.rpcUrl);
  const network = await provider.getNetwork();
  if (Number(network.chainId) !== config.chainId) {
    console.error(`DENY: connected to chain ${network.chainId}, expected ${config.chainId}.`);
    process.exit(1);
  }
  const maxFeePerGas =
    args["max-fee-gwei"] !== undefined
      ? ethers.parseUnits(args["max-fee-gwei"], "gwei")
      : ((await provider.getFeeData()).gasPrice ?? 0n);

  // If the caller did not give a gas limit, estimate the target call and
  // add the willPay allowance instead of silently checking a made-up
  // number: the policy decision depends on the gas limit, so a guessed
  // limit would make the verdict meaningless. Both parts are reported.
  let gasLimit;
  let gasEstimated = false;
  let targetGasEstimate = null;
  if (args["gas-limit"] !== undefined) {
    gasLimit = BigInt(args["gas-limit"]);
  } else {
    targetGasEstimate = await provider.estimateGas({ from, to, data });
    gasLimit = targetGasEstimate + WILLPAY_GAS_ALLOWANCE;
    gasEstimated = true;
  }

  const nonce = await provider.getTransactionCount(from, "latest");
  const ctx = {
    chainId: config.chainId,
    sender: from,
    nonce,
    gasLimit,
    maxFeePerGas,
    effectivePriorityFeePerGas: 0n,
    calls: [{ to, value: BigInt(args.value ?? "0"), data }],
    payerData: "0x",
  };

  // preview() must run with msg.sender equal to the context sender, the
  // same way the node calls willPay, so this is an explicit eth_call
  // from the real sender rather than a plain contract read.
  const iface = new ethers.Interface(POLICY_ABI);
  const raw = await provider.call({
    from,
    to: config.quotaPolicyAddress,
    data: iface.encodeFunctionData("preview", [ctx]),
  });
  const [allowed, reason, upfrontCostWei, spentWei, remainingWei, transactions] =
    iface.decodeFunctionResult("preview", raw);

  console.log(
    JSON.stringify(
      {
        verdict: allowed ? "ALLOW" : "DENY",
        reason: ethers.decodeBytes32String(reason),
        from,
        to,
        data,
        policy: config.quotaPolicyAddress,
        gasLimit: gasLimit.toString(),
        gasLimitEstimated: gasEstimated,
        targetGasEstimate: targetGasEstimate?.toString() ?? null,
        willPayGasAllowance: gasEstimated ? WILLPAY_GAS_ALLOWANCE.toString() : null,
        maxFeePerGasWei: maxFeePerGas.toString(),
        upfrontCostWei: upfrontCostWei.toString(),
        spentThisEpochWei: spentWei.toString(),
        remainingWei: remainingWei.toString(),
        transactionsThisEpoch: transactions.toString(),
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
