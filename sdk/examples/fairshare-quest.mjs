// A second team, start to finish: Lantern Quest wants every player in a
// weekend event to get five sponsored actions no matter how hard the
// fastest players grind, without sending an on-chain transaction per
// player and without a voucher server in the hot path of every action.
//
//   npm run example:fairshare
//
// Everything runs on a disposable Anvil chain with Anvil's own unlocked
// accounts. The backend signer below is one of those accounts asked for
// an EIP-712 signature, exactly the call a real campaign server makes
// with its own signer object. Anvil has no native type 0x53, so the
// willPay calls here are made from the sender the way the Pharos node
// makes them inside a sponsored frame, and labelled as that: the real
// compiled contract, the real decision, the real reservation, not a
// sponsored receipt.

import { Interface, formatEther } from "ethers";
import { FairShareClient, issueVoucher, planCampaign, planLock } from "../dist/fairshare.js";
import { deployFairShare, startLocalChain } from "./local-chain.mjs";

const assert = (ok, what) => { if (!ok) throw new Error(`FAILED: ${what}`); console.log(`  ok  ${what}`); };
const GWEI = 1_000_000_000n;
// Measured on a disposable local chain: a first FairShare willPay
// transaction uses 128,150 gas, later approvals 88,279, and Counter.ping
// 45,059, each including transaction intrinsic gas. A sponsored envelope
// must carry the decision and the call, so 120,000 would be too tight for
// a first approval. 250,000 leaves headroom under the 300,000 policy cap;
// the node's own frame accounting still has to be measured live.
const GAS_LIMIT = 250_000n;
const MAX_FEE = 1_200_000_000n; // base fee 1 gwei plus headroom, not eth_gasPrice
const PER_ACTION = GAS_LIMIT * MAX_FEE;

const { provider, stop } = await startLocalChain(18779);
try {
  const { operator, policy, deployTarget } = await deployFairShare(provider);
  const quest = await deployTarget();
  const policyAddress = await policy.getAddress();
  const questAddress = await quest.getAddress();
  const backend = await provider.getSigner(1); // Lantern Quest's server key
  const players = [];
  for (let i = 2; i < 7; i++) players.push(await provider.getSigner(i));
  const addresses = await Promise.all(players.map((p) => p.getAddress()));
  const client = new FairShareClient(policyAddress, provider);
  const ping = new Interface(["function ping()"]).encodeFunctionData("ping");

  console.log("Lantern Quest, one weekend event, four guaranteed places\n");
  const plan = planCampaign({
    users: 4n, guaranteedActionsEach: 5n, surplusActionsEach: 5n, surplusActionsTotal: 10n,
    upfrontPerActionWei: PER_ACTION, maxTransactionsPerSender: 20n,
  });
  console.log(`  ${plan.describe}`);
  const lock = planLock({
    maxGasPriceWei: 2_000_000_000n, expectedTransactions: 500n,
    settledFeePerTransactionWei: 60_000n * GWEI,
  });
  console.log(`  registry cap 2 gwei: water level ${formatEther(lock.waterLevelWei)} PROS, ` +
    `plus ${formatEther(lock.bufferWei)} of settled-fee buffer, ask for ${formatEther(lock.lockWei)}`);
  console.log(`  the same sponsor at a 20 gwei cap would need ` +
    `${formatEther(planLock({ maxGasPriceWei: 20n * GWEI, expectedTransactions: 500n, settledFeePerTransactionWei: 60_000n * GWEI }).lockWei)} PROS\n`);

  await (await policy.setVaultMaxGasPrice(2_000_000_000n)).wait();
  await (await policy.createCampaign(
    await backend.getAddress(), plan.floorWei, plan.surplusPerBucketWei,
    plan.surplusPerSenderWei, plan.maxSenders, plan.maxTransactionsPerSender, plan.bucketCount
  )).wait();
  await (await policy.fundAndLock({ value: 1_000_000_000_000_000_000n })).wait(); // local test funds
  await (await policy.setPaused(false)).wait();
  const campaign = await client.campaign(1n);
  assert(campaign.totalCommitmentWei === plan.totalCommitmentWei, "contract commitment matches the plan to the wei");

  // One signature per player. No onboarding transaction for anybody.
  const vouchers = new Map();
  for (const sender of addresses) {
    const { payerData } = await issueVoucher(backend, policyAddress, {
      campaignId: 1n, sender, target: questAddress, selector: ping.slice(0, 10),
      epoch: 1n, generation: 1n, voucherId: 1n, maxGasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE,
    });
    vouchers.set(sender, payerData);
  }
  assert([...vouchers.values()].every((d) => (d.length - 2) / 2 === 384), "every voucher is exactly 384 bytes of payerData");

  const act = async (index) => {
    const sender = addresses[index];
    const verdict = await client.preview({
      sender, to: questAddress, data: ping, gasLimit: GAS_LIMIT,
      maxFeePerGas: MAX_FEE, payerData: vouchers.get(sender),
    });
    if (!verdict.allowed) return verdict;
    const paid = await policy.connect(players[index]).willPay.staticCall(verdict.context);
    assert(paid === true, "preview and willPay agree");
    await (await policy.connect(players[index]).willPay(verdict.context, { gasLimit: 600_000n })).wait();
    return verdict;
  };

  console.log("\n  Sari plays once on Friday, then goes to sleep.");
  assert((await act(0)).allowed, "her first action enrolls her and takes her floor");

  console.log("  Three grinders take everything the campaign will give them.");
  let grinderActions = 0;
  for (const index of [1, 2, 3]) {
    for (let i = 0; i < 20; i++) {
      const verdict = await act(index);
      if (!verdict.allowed) { console.log(`    player ${index} stops at ${verdict.reason}`); break; }
      grinderActions++;
    }
  }
  assert(grinderActions >= 15, `the grinders got ${grinderActions} sponsored actions between them`);

  const late = await act(4);
  assert(late.reason === "CAMPAIGN_FULL", "a fifth player is told the truth: every floor is taken");

  console.log("  Sunday night, Sari comes back.");
  const standing = await client.standing(1n, addresses[0]);
  assert(standing.floorRemainingWei === 4n * PER_ACTION, "her four remaining guaranteed actions are still there, to the wei");
  for (let i = 0; i < 4; i++) assert((await act(0)).allowed, `guaranteed action ${i + 2} of 5 sponsored`);

  console.log("\n  The backend spots a bot and revokes one voucher, then the event rolls over.");
  await (await policy.connect(backend).revokeVoucher(1n, addresses[1], 1n)).wait();
  const revoked = await client.preview({
    sender: addresses[1], to: questAddress, data: ping, gasLimit: GAS_LIMIT,
    maxFeePerGas: MAX_FEE, payerData: vouchers.get(addresses[1]),
  });
  assert(revoked.reason === "VOUCHER_REVOKED", "the revoked voucher dies on the next call");
  await (await policy.connect(backend).advanceCampaignEpoch(1n)).wait();
  const stale = await client.preview({
    sender: addresses[0], to: questAddress, data: ping, gasLimit: GAS_LIMIT,
    maxFeePerGas: MAX_FEE, payerData: vouchers.get(addresses[0]),
  });
  assert(stale.reason === "VOUCHER_EPOCH_STALE", "last epoch's voucher cannot replay, and no clock was consulted");
  const { payerData } = await issueVoucher(backend, policyAddress, {
    campaignId: 1n, sender: addresses[4], target: questAddress, selector: ping.slice(0, 10),
    epoch: 2n, generation: 1n, voucherId: 1n, maxGasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE,
  });
  vouchers.set(addresses[4], payerData);
  assert((await act(4)).allowed, "the player who was shut out gets a floor in the new epoch");

  console.log("\nFairShare quest example passed: one signature per player, nobody starved,");
  console.log("nobody onboarded on-chain, and the lock priced before it was asked for.");
} finally {
  stop();
}
