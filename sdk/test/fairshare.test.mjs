// FairShare SDK tests: the planning math by hand, the water level against
// the numbers observed on Atlantic, and the voucher path against the real
// compiled contract on a disposable Anvil chain. The digest check is the
// one that matters most: the SDK's EIP-712 encoding and the contract's
// own voucherDigest must be the same 32 bytes, or nothing else here means
// anything.

import { Interface, TypedDataEncoder } from "ethers";
import {
  FairShareClient, VOUCHER_TYPES, fairShareDomain, issueVoucher,
  planCampaign, planLock, waterLevelWei,
} from "../dist/fairshare.js";
import { deployFairShare, startLocalChain } from "../examples/local-chain.mjs";

let passed = 0;
const eq = (got, want, what) => {
  if (got !== want) throw new Error(`${what}: got ${got}, want ${want}`);
  passed++; console.log(`  ok  ${what}`);
};
const GWEI = 1_000_000_000n;
const ETHER = 1_000_000_000_000_000_000n;

// Water level: 20 PROS per gwei of cap, the shape the field runs on.
eq(waterLevelWei(1n * GWEI), 20n * ETHER, "1 gwei cap needs 20 PROS, as the live 1 gwei sponsor shows");
eq(waterLevelWei(1_500_000_000n), 30n * ETHER, "1.5 gwei cap needs 30 PROS");
eq(waterLevelWei(2n * GWEI), 40n * ETHER, "2 gwei cap needs 40 PROS");
eq(waterLevelWei(10n * GWEI), 200n * ETHER, "10 gwei cap needs 200 PROS, the kit's own figure");
eq(waterLevelWei(20n * GWEI), 400n * ETHER, "20 gwei cap needs 400 PROS");
const lock = planLock({ maxGasPriceWei: 2n * GWEI, expectedTransactions: 500n, settledFeePerTransactionWei: 60_000n * GWEI });
eq(lock.bufferWei, 1n * ETHER, "the buffer never goes thinner than the organizers' own margin");
eq(lock.lockWei, 41n * ETHER, "2 gwei, ask 41 PROS: the level plus the buffer, nothing else");
eq(planLock({ maxGasPriceWei: 20n * GWEI, expectedTransactions: 500n, settledFeePerTransactionWei: 60_000n * GWEI }).lockWei, 410n * ETHER, "and at 20 gwei it reproduces the organizers' own 410");

// Campaign planning, including the fairness inequality by construction.
const small = planCampaign({ users: 4n, guaranteedActionsEach: 5n, surplusActionsEach: 5n, surplusActionsTotal: 10n, upfrontPerActionWei: 100n, maxTransactionsPerSender: 20n });
eq(small.floorWei, 500n, "floor is guaranteed actions times the reservation");
eq(small.surplusPerSenderWei, 500n, "personal surplus likewise");
eq(small.bucketCount, 1n, "a four-person campaign runs one bucket, not sixteen on paper");
eq(small.surplusPerBucketWei, 1000n, "and that bucket holds exactly the budgeted surplus");
eq(small.totalCommitmentWei, 500n * 4n + 1000n, "commitment is floors plus buckets");
const big = planCampaign({ users: 1600n, guaranteedActionsEach: 3n, surplusActionsEach: 2n, surplusActionsTotal: 1600n, upfrontPerActionWei: 100n, maxTransactionsPerSender: 10n });
eq(big.bucketCount, 64n, "a large campaign gets the full sixty-four buckets");
eq(big.surplusPerBucketWei, 2500n, "each holding its share of the scarce surplus");
if (big.surplusPerSenderWei > big.surplusPerBucketWei / 2n) throw new Error("plan broke the fairness inequality");
passed++; console.log("  ok  every plan satisfies the contract's fairness inequality");

const { provider, stop } = await startLocalChain(18780);
try {
  const { policy, deployTarget } = await deployFairShare(provider);
  const quest = await deployTarget();
  const policyAddress = await policy.getAddress();
  const questAddress = await quest.getAddress();
  const backend = await provider.getSigner(1);
  const rogue = await provider.getSigner(5);
  const player = await provider.getSigner(2);
  const sender = await player.getAddress();
  const client = new FairShareClient(policyAddress, provider);
  const ping = new Interface(["function ping()"]).encodeFunctionData("ping");

  await (await policy.createCampaign(await backend.getAddress(), 500_000n, 400_000n, 200_000n, 4n, 20n, 1n)).wait();
  await (await policy.setPaused(false)).wait();

  const voucher = {
    campaignId: 1n, sender, target: questAddress, selector: ping.slice(0, 10),
    epoch: 1n, generation: 1n, voucherId: 1n, maxGasLimit: 300_000n, maxFeePerGas: 10n * GWEI,
  };
  const sdkDigest = TypedDataEncoder.hash(fairShareDomain(policyAddress), VOUCHER_TYPES, voucher);
  const contractDigest = await policy.voucherDigest(1n, sender, questAddress, ping.slice(0, 10), 1n, 1n, 1n, 300_000n, 10n * GWEI);
  eq(sdkDigest, contractDigest, "SDK EIP-712 digest equals the contract's voucherDigest");

  const { payerData } = await issueVoucher(backend, policyAddress, voucher);
  eq((payerData.length - 2) / 2, 384, "payerData is exactly 384 bytes");
  const call = { sender, to: questAddress, data: ping, gasLimit: 600_000n / 2n, maxFeePerGas: 1n, payerData };
  // 300,000 wei against a 500,000 floor: floor only.
  let verdict = await client.preview({ ...call, gasLimit: 300_000n });
  eq(verdict.reason, "ALLOW", "a real backend signature is accepted");
  eq(verdict.fromFloorWei, 300_000n, "floor pays first");
  eq(verdict.fromSurplusWei, 0n, "surplus untouched while the floor lasts");
  // Explicit gas, and a real lesson in it: an estimator binary-searches
  // for the cheapest success, and a willPay that runs short inside the
  // ecrecover allowance declines cleanly instead of reverting, so the
  // estimate can land under the approval path. Size sponsored envelopes
  // from an estimate that includes willPay, then add room.
  await (await policy.connect(player).willPay(verdict.context, { gasLimit: 600_000n })).wait();
  // 300,000 more: 200,000 of floor left, 100,000 of surplus.
  verdict = await client.preview({ ...call, gasLimit: 300_000n });
  eq(verdict.fromFloorWei, 200_000n, "the straddle split names the floor part");
  eq(verdict.fromSurplusWei, 100_000n, "and the surplus part, to the wei");
  await (await policy.connect(player).willPay(verdict.context, { gasLimit: 600_000n })).wait();
  const standing = await client.standing(1n, sender);
  eq(standing.floorRemainingWei, 0n, "standing reads the spent floor");
  eq(standing.transactions, 2n, "and the count");

  const forged = await issueVoucher(rogue, policyAddress, voucher);
  verdict = await client.preview({ ...call, gasLimit: 1_000n, payerData: forged.payerData });
  eq(verdict.reason, "VOUCHER_SIGNATURE_INVALID", "another key's voucher is a forgery");
  if (!verdict.fix.includes("not signed")) throw new Error("fix text missing");
  passed++; console.log("  ok  every verdict carries its fix");

  await (await policy.connect(backend).bumpCampaignGeneration(1n)).wait();
  verdict = await client.preview({ ...call, gasLimit: 1_000n });
  eq(verdict.reason, "VOUCHER_GENERATION_STALE", "one bump revokes the whole campaign");
} finally {
  stop();
}
console.log(`\nFairShare SDK: ${passed} checks passed`);
