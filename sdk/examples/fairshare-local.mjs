// Deploy your own FairShare sponsor, end to end, on a disposable local
// chain. Run it through scripts/deploy-fairshare-local.sh, which builds
// the contracts and the SDK first.
//
// What runs, in the order a live deployment must follow: mock registry
// (the test mock, full-exit and 256 block delay enforced), the policy
// paused at birth, the registry gas-price cap priced from the water
// level instead of copied from habit, one campaign sized from users and
// actions, the lock, unpause, a backend voucher signed off-chain, the
// contract's own ALLOW and reason-coded DENYs, a reservation written by
// willPay, and the full exit cycle so the money is proven able to leave.
//
// Anvil only, Anvil's unlocked accounts only, local test funds only. No
// Atlantic transaction, and no native 0x53 receipt is claimed: willPay
// is called from the sender the way the Pharos node calls it inside a
// sponsored frame.

import { Interface, formatEther } from "ethers";
import { FairShareClient, issueVoucher, planCampaign, planLock } from "../dist/fairshare.js";
import { deployFairShare, startLocalChain } from "./local-chain.mjs";

let checks = 0;
const check = (name, got, want) => {
  if (got !== want) throw new Error(`FAIL ${name}: got ${got}, want ${want}`);
  checks++;
  console.log(`PASS  ${name}: ${got}`);
};

const CAP = BigInt(process.env.VAULT_MAX_GAS_PRICE_WEI ?? "2000000000");
// Measured on a disposable local chain: a first FairShare willPay
// transaction uses 128,150 gas, later approvals 88,279, and Counter.ping
// 45,059, each including transaction intrinsic gas. A sponsored envelope
// must carry the decision and the call, so 120,000 would be too tight for
// a first approval. 250,000 leaves headroom under the 300,000 policy cap;
// the node's own frame accounting still has to be measured live.
const GAS_LIMIT = 250_000n;
const MAX_FEE = 1_200_000_000n;
const { provider, stop } = await startLocalChain(Number(process.env.ANVIL_PORT ?? 18781));
try {
  const { policy, deployTarget } = await deployFairShare(provider);
  const target = await deployTarget();
  const policyAddress = await policy.getAddress();
  const targetAddress = await target.getAddress();
  const backend = await provider.getSigner(1);
  const player = await provider.getSigner(2);
  const stranger = await (await provider.getSigner(3)).getAddress();
  const sender = await player.getAddress();
  const client = new FairShareClient(policyAddress, provider);
  const ping = new Interface(["function ping()"]).encodeFunctionData("ping");

  console.log(`FairSharePolicy ${policyAddress}\nTarget          ${targetAddress}\n`);
  check("paused at birth", await policy.paused(), true);

  const lock = planLock({ maxGasPriceWei: CAP, expectedTransactions: 500n, settledFeePerTransactionWei: 60_000_000_000_000n });
  console.log(`cap ${CAP} wei, water level ${formatEther(lock.waterLevelWei)} PROS, ` +
    `buffer ${formatEther(lock.bufferWei)}, ask ${formatEther(lock.lockWei)} PROS`);
  await (await policy.setVaultMaxGasPrice(CAP)).wait();

  const plan = planCampaign({
    users: 100n, guaranteedActionsEach: 5n, surplusActionsEach: 5n, surplusActionsTotal: 200n,
    upfrontPerActionWei: GAS_LIMIT * MAX_FEE, maxTransactionsPerSender: 20n,
  });
  await (await policy.createCampaign(
    await backend.getAddress(), plan.floorWei, plan.surplusPerBucketWei,
    plan.surplusPerSenderWei, plan.maxSenders, plan.maxTransactionsPerSender, plan.bucketCount
  )).wait();
  const campaign = await client.campaign(1n);
  check("campaign floor (wei)", campaign.floorWei, plan.floorWei);
  check("campaign commitment (wei)", campaign.totalCommitmentWei, plan.totalCommitmentWei);
  check("nobody enrolled yet", campaign.enrolled, 0n);

  const voucher = {
    campaignId: 1n, sender, target: targetAddress, selector: ping.slice(0, 10),
    epoch: 1n, generation: 1n, voucherId: 1n, maxGasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE,
  };
  const { payerData } = await issueVoucher(backend, policyAddress, voucher);
  const call = { sender, to: targetAddress, data: ping, gasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE, payerData };
  check("preview before funding answers honestly", (await client.preview(call)).reason, "PAUSED");

  await (await policy.fundAndLock({ value: 1_000_000_000_000_000_000n })).wait();
  check("locked after fundAndLock (wei)", (await policy.vaultStatus())[0], 1_000_000_000_000_000_000n);
  check("registry cap read back (wei)", (await policy.vaultStatus())[1], CAP);
  await (await policy.setPaused(false)).wait();

  const verdict = await client.preview(call);
  check("voucher holder preview", verdict.reason, "ALLOW");
  check("worst-case reservation (wei)", verdict.upfrontCostWei, GAS_LIMIT * MAX_FEE);
  check("the floor pays all of it", verdict.fromFloorWei, GAS_LIMIT * MAX_FEE);
  check("a stranger with her voucher", (await client.preview({ ...call, sender: stranger })).reason, "VOUCHER_SENDER_MISMATCH");
  check("no voucher at all", (await client.preview({ ...call, payerData: "0x" })).reason, "VOUCHER_MALFORMED");
  check("one gas above the voucher ceiling", (await client.preview({ ...call, gasLimit: GAS_LIMIT + 1n })).reason, "VOUCHER_GAS_CEILING");

  await (await policy.connect(player).willPay(verdict.context, { gasLimit: 600_000n })).wait();
  const standing = await client.standing(1n, sender);
  check("enrolled by the first approval", standing.enrolled, true);
  check("floor left after one action (wei)", standing.floorRemainingWei, plan.floorWei - GAS_LIMIT * MAX_FEE);

  console.log("\nThe money can always leave: full exit, 256 blocks, claim.");
  await (await policy.requestVaultExit()).wait();
  await provider.send("anvil_mine", [256]);
  await (await policy.claimVaultExit()).wait();
  check("locked after exit and claim (wei)", (await policy.vaultStatus())[0], 0n);
  check("nothing pending after the claim (wei)", (await policy.vaultStatus())[2], 0n);

  console.log(`\nDEPLOY FAIRSHARE (LOCAL) PASSED, ${checks} checks. Anvil, not Atlantic:`);
  console.log("no live transaction, no native 0x53 send, and the ALLOW above is the");
  console.log("contract judging a real signed voucher, not a sponsored receipt.");
} finally {
  stop();
}
