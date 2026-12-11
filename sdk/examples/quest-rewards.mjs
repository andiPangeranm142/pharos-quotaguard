// A second team adopting QuotaGuard, start to finish, on a disposable
// local chain: a game studio sponsoring quest claims and marketplace
// listings for its players. Nothing here is the Atlantic deployment and
// nothing is a mockup either. The policy is the real compiled contract,
// the configuration is the SDK's own unsigned plan executed by the
// operator, every verdict is the contract's preview(), and the one
// place Anvil cannot follow Pharos, the native 0x53 envelope, is
// labelled where it happens instead of papered over.
//
//   forge build            (repository root, once)
//   npm --prefix sdk run example
//
// Exit code 1 on any failed assertion, so this doubles as a test.

import assert from "node:assert/strict";
import { Contract, Interface, formatEther, parseEther } from "ethers";
import { QuotaGuardClient, planBudgets } from "../dist/quotaguard.js";
import { deployPolicy, startLocalChain } from "./local-chain.mjs";

const GWEI = 1000000000n;
const CLAIM = "0x5c36b186"; // the target's ping(), standing in for claimQuest()
const chain = await startLocalChain(18777);

try {
  const { provider } = chain;
  const { operator, policy, policyAbi, deployTarget } = await deployPolicy(provider);
  const policyAddress = await policy.getAddress();
  const quests = await (await deployTarget()).getAddress();
  const market = await (await deployTarget()).getAddress();
  const players = [];
  for (const i of [1, 2, 3]) players.push(await (await provider.getSigner(i)).getAddress());
  const [ana, ben, stranger] = players;
  const sdk = new QuotaGuardClient(provider, policyAddress);
  console.log(`Game policy ${policyAddress}\n  quests ${quests}\n  market ${market}`);

  // 1. Size the epoch before configuring anything. The contract has no
  //    aggregate cap, so the lock arithmetic happens here, in the open.
  const senders = [
    { sender: ana, budgetWei: parseEther("0.02"), maxTransactions: 25n },
    { sender: ben, budgetWei: parseEther("0.004"), maxTransactions: 3n },
  ];
  const sizing = planBudgets({
    lockedWei: parseEther("1"), senders,
    typicalUpfrontWei: 200000n * 10n * GWEI, maxUpfrontCostPerTx: parseEther("0.006"),
  });
  assert.equal(sizing.fitsLock, true);
  console.log(`\nEpoch exposure ${formatEther(sizing.epochExposureWei)} against a 1.0 lock, ` +
    `headroom ${formatEther(sizing.headroomWei)}`);
  for (const s of sizing.perSender) {
    console.log(`  ${s.sender.slice(0, 10)}: ${s.typicalCallsByMoney} typical calls by money, ` +
      `${s.typicalCallsByCount} by count, ${s.bindingLimit} binds first`);
  }
  // The planner also refuses to stay quiet about a bad plan.
  const bad = planBudgets({
    lockedWei: parseEther("0.01"), senders,
    typicalUpfrontWei: 200000n * 10n * GWEI, maxUpfrontCostPerTx: parseEther("0.006"),
  });
  assert.equal(bad.fitsLock, false);
  assert.ok(bad.warnings.some((w) => w.includes("exceeds the registry lock")));
  console.log(`  planner on a 0.01 lock: "${bad.warnings[0]}"`);

  // 2. Configure through the SDK plan. The SDK signs nothing; the
  //    operator's own signer executes the unsigned calls in order.
  const plan = sdk.planConfiguration({
    targets: [
      { target: quests, selectors: [CLAIM] },
      { target: market, selectors: [CLAIM] },
    ],
    senders,
  });
  for (const call of plan) {
    await (await operator.sendTransaction({ to: call.to, data: call.data })).wait();
    console.log(`  configured: ${call.describe}`);
  }
  await (await policy.setVaultMaxGasPrice(20n * GWEI)).wait();
  await (await policy.fundAndLock({ value: parseEther("1") })).wait();
  await (await policy.setPaused(false)).wait();
  const state = await sdk.state();
  assert.equal(state.paused, false);
  assert.equal(state.vault.lockedWei, parseEther("1"));
  console.log(`\nLive locally: epoch ${state.epoch}, locked ${formatEther(state.vault.lockedWei)}, ` +
    `cap ${state.maxGasLimitPerTx} gas`);

  // 3. The app path. Preview first, always; the envelope exists only
  //    on ALLOW, and the digest is what Ana would sign offline.
  const claim = { sender: ana, to: quests, data: CLAIM, gasLimit: 200000n, maxFeePerGas: 10n * GWEI };
  const prepared = await sdk.prepareSponsored(claim);
  assert.equal(prepared.verdict.reason, "ALLOW");
  assert.equal(prepared.verdict.upfrontCostWei, parseEther("0.002"));
  assert.equal(prepared.envelope.payer, policyAddress);
  assert.match(prepared.digest, /^0x[0-9a-f]{64}$/);
  console.log(`\nAna claims a quest: ALLOW, worst case ${formatEther(prepared.verdict.upfrontCostWei)}, ` +
    `digest ${prepared.digest.slice(0, 18)}...`);

  // Anvil has no 0x53, so the node frame is played honestly: willPay
  // called from the sender with the exact context the SDK built. On
  // Pharos the node makes this call inside the signed envelope.
  const asAna = new Contract(policyAddress, policyAbi, await provider.getSigner(1));
  assert.equal(await asAna.willPay.staticCall(prepared.verdict.context), true);
  await (await asAna.willPay(prepared.verdict.context)).wait();
  let status = await sdk.senderStatus(ana);
  assert.equal(status.spentWei, parseEther("0.002"));
  assert.equal(status.transactions, 1n);
  console.log(`  reserved on-chain: spent ${formatEther(status.spentWei)}, ` +
    `${status.callsLeftAt(parseEther("0.002"))} typical calls left this epoch`);

  // 4. The declines a real app must surface, each with its fix.
  const cases = [
    ["stranger with no rule", { ...claim, sender: stranger }, "SENDER_NOT_ALLOWED"],
    ["one gas past the cap", { ...claim, gasLimit: 300001n }, "GAS_CAP_EXCEEDED"],
    ["value smuggled in", { ...claim, value: 1n }, "NONZERO_VALUE"],
    ["admin function on the quest contract", { ...claim, data: "0xdeadbeef" }, "SELECTOR_NOT_ALLOWED"],
    ["Ben asking for more than his epoch", { ...claim, sender: ben, gasLimit: 300000n, maxFeePerGas: 20n * GWEI }, "QUOTA_EXCEEDED"],
  ];
  console.log("");
  for (const [name, call, want] of cases) {
    const verdict = await sdk.preview(call);
    assert.equal(verdict.reason, want, name);
    console.log(`  ${name}: ${verdict.reason} (retry: ${verdict.retry})`);
    console.log(`    ${verdict.fix}`);
  }
  await assert.rejects(() => sdk.prepareSponsored({ ...claim, sender: stranger }), /SENDER_NOT_ALLOWED/);

  // 5. A second target under the same policy, then metering from the
  //    contract's own logs, then a fresh epoch in one operator call.
  const listing = await sdk.prepareSponsored({ ...claim, to: market });
  await (await asAna.willPay(listing.verdict.context)).wait();
  const logs = await sdk.reservations(0);
  assert.equal(logs.length, 2);
  assert.deepEqual(logs.map((l) => l.target), [quests, market]);
  console.log(`\nMetering: ${logs.length} reservations, ` +
    logs.map((l) => `${formatEther(l.upfrontCostWei)} in epoch ${l.epoch}`).join(", "));

  const turn = sdk.advanceEpochCall();
  await (await operator.sendTransaction({ to: turn.to, data: turn.data })).wait();
  status = await sdk.senderStatus(ana);
  assert.equal(status.epoch, 2n);
  assert.equal(status.spentWei, 0n);
  assert.equal(status.remainingWei, parseEther("0.02"));
  console.log(`Epoch ${status.epoch}: Ana is whole again, ${formatEther(status.remainingWei)} to spend, ` +
    `and not one storage slot had to be walked to reset her.`);

  // The interface the node calls, for anyone checking the selector.
  const iface = new Interface(policyAbi);
  assert.equal(iface.getFunction("willPay").selector, "0x1e0cf379");
  console.log("\nQUEST REWARDS EXAMPLE PASSED");
} finally {
  chain.stop();
}
