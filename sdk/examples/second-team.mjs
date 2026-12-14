// A second team redeploys FairShare with its own numbers, timed.
//
//   bash scripts/second-team-local.sh
//   TEAM_USERS=40 TEAM_GUARANTEED=10 TEAM_CAP_GWEI=3 \
//     bash scripts/second-team-local.sh
//
// The story examples beside this file show why a team would adopt the
// policy. This one answers the colder question a second team asks first:
// how long from a bare clone to my own campaign answering ALLOW, with my
// users, my guarantee, and my registry cap, and does every number read
// back from chain state instead of from the script that set it. Each
// stage prints its own elapsed time and the last line prints the total,
// so the speed claim is measured on the machine that ran it, never
// quoted from ours.
//
// Disposable Anvil only, Anvil unlocked accounts only, local test funds
// only. No Atlantic transaction, no key anywhere, and no native 0x53
// receipt claimed: willPay is called from the sender the way the Pharos
// node calls it inside a sponsored frame. On Atlantic the same order
// holds with the real SponsorRegistry, and the lock to ask for is the
// planLock figure printed below, not the 1 ether of local test funds
// this script locks to prove the cycle.
import { Interface, formatEther } from "ethers";
import { FairShareClient, issueVoucher, planCampaign, planLock } from "../dist/fairshare.js";
import { deployFairShare, startLocalChain } from "./local-chain.mjs";

const started = performance.now();
let stageStart = started;
const stage = (name) => {
  const now = performance.now();
  console.log(`  [${((now - stageStart) / 1000).toFixed(2)}s] ${name}`);
  stageStart = now;
};
let checks = 0;
const check = (name, got, want) => {
  if (got !== want) throw new Error(`FAIL ${name}: got ${got}, want ${want}`);
  checks++;
  console.log(`PASS  ${name}: ${got}`);
};
const knob = (name, fallback) => {
  const raw = process.env[name];
  if (raw === undefined) return fallback;
  if (!/^[0-9]+$/.test(raw) || BigInt(raw) === 0n) {
    throw new Error(`${name} must be a positive whole number, got "${raw}"`);
  }
  return BigInt(raw);
};

const USERS = knob("TEAM_USERS", 250n);
const GUARANTEED = knob("TEAM_GUARANTEED", 3n);
const SURPLUS_EACH = knob("TEAM_SURPLUS_EACH", 2n);
const SURPLUS_TOTAL = knob("TEAM_SURPLUS_TOTAL", 120n);
const CAP = knob("TEAM_CAP_GWEI", 2n) * 1_000_000_000n;
const GAS_LIMIT = 250_000n;
const MAX_FEE = 1_200_000_000n;
const PER_ACTION = GAS_LIMIT * MAX_FEE;

console.log(
  `Second team, own numbers: ${USERS} users, ${GUARANTEED} guaranteed actions each, ` +
  `${SURPLUS_TOTAL} shared actions, registry cap ${CAP / 1_000_000_000n} gwei\n`
);
const { provider, stop } = await startLocalChain(Number(process.env.ANVIL_PORT ?? 18783));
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
  stage(`mock registry, policy paused at birth, and target deployed (${policyAddress})`);
  check("paused at birth", await policy.paused(), true);

  const lock = planLock({
    maxGasPriceWei: CAP,
    expectedTransactions: USERS * GUARANTEED,
    settledFeePerTransactionWei: 60_000_000_000_000n,
  });
  console.log(
    `cap priced, not copied: water level ${formatEther(lock.waterLevelWei)} PROS, ` +
    `ask ${formatEther(lock.lockWei)} PROS on Atlantic`
  );
  await (await policy.setVaultMaxGasPrice(CAP)).wait();
  const plan = planCampaign({
    users: USERS,
    guaranteedActionsEach: GUARANTEED,
    surplusActionsEach: SURPLUS_EACH,
    surplusActionsTotal: SURPLUS_TOTAL,
    upfrontPerActionWei: PER_ACTION,
    maxTransactionsPerSender: GUARANTEED + SURPLUS_EACH,
  });
  console.log(plan.describe);
  await (await policy.createCampaign(
    await backend.getAddress(), plan.floorWei, plan.surplusPerBucketWei,
    plan.surplusPerSenderWei, plan.maxSenders, plan.maxTransactionsPerSender,
    plan.bucketCount
  )).wait();
  const campaign = await client.campaign(1n);
  check("campaign floor read back (wei)", campaign.floorWei, plan.floorWei);
  check("campaign commitment read back (wei)", campaign.totalCommitmentWei, plan.totalCommitmentWei);
  check("nobody enrolled yet", campaign.enrolled, 0n);
  stage("cap set before any lock, campaign created from the planner, read back exact");

  const voucher = {
    campaignId: 1n, sender, target: targetAddress, selector: ping.slice(0, 10),
    epoch: 1n, generation: 1n, voucherId: 1n, maxGasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE,
  };
  const { payerData } = await issueVoucher(backend, policyAddress, voucher);
  const call = { sender, to: targetAddress, data: ping, gasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE, payerData };
  check("preview before funding answers honestly", (await client.preview(call)).reason, "PAUSED");
  await (await policy.fundAndLock({ value: 1_000_000_000_000_000_000n })).wait();
  check("registry cap read back (wei)", (await policy.vaultStatus())[1], CAP);
  await (await policy.setPaused(false)).wait();
  stage("one backend signature issued off chain, local test funds locked, unpaused last");

  const verdict = await client.preview(call);
  check("voucher holder preview", verdict.reason, "ALLOW");
  check("worst-case reservation (wei)", verdict.upfrontCostWei, PER_ACTION);
  check("the floor pays all of it", verdict.fromFloorWei, PER_ACTION);
  check("a stranger with her voucher", (await client.preview({ ...call, sender: stranger })).reason, "VOUCHER_SENDER_MISMATCH");
  check("one wei above the fee ceiling", (await client.preview({ ...call, maxFeePerGas: MAX_FEE + 1n })).reason, "VOUCHER_FEE_CEILING");
  stage("the contract itself answers ALLOW and reason-coded DENYs");

  await (await policy.connect(player).willPay(verdict.context, { gasLimit: 600_000n })).wait();
  const standing = await client.standing(1n, sender);
  check("enrolled by the first approval", standing.enrolled, true);
  check("floor left after one action (wei)", standing.floorRemainingWei, plan.floorWei - PER_ACTION);
  await (await policy.connect(backend).advanceCampaignEpoch(1n)).wait();
  check("the same voucher after the epoch moves", (await client.preview(call)).reason, "VOUCHER_EPOCH_STALE");
  stage("reservation written by willPay, epoch advance retires the voucher, no clock anywhere");

  await (await policy.requestVaultExit()).wait();
  await provider.send("anvil_mine", [256]);
  await (await policy.claimVaultExit()).wait();
  check("locked after exit and claim (wei)", (await policy.vaultStatus())[0], 0n);
  stage("full exit cycle, money proven able to leave");

  console.log(
    `\nSECOND TEAM (LOCAL) PASSED, ${checks} checks in ` +
    `${((performance.now() - started) / 1000).toFixed(2)}s on this machine. ` +
    `Anvil, not Atlantic: no live transaction and no native 0x53 send is claimed.`
  );
} finally {
  stop();
}
