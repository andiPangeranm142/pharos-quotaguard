// SDK tests. The digest vectors were produced by the Pharos starter
// kit's own 0x53 encoder (lib/sponsored_tx.js) and are pinned here, so
// this SDK cannot quietly drift from the envelope the node accepts.
// The integration half runs against the real compiled policy on a
// disposable Anvil chain; examples/quest-rewards.mjs is the same path
// told as a story, and it asserts as it goes.

import assert from "node:assert/strict";
import { Interface, parseEther } from "ethers";
import { QUOTA_POLICY_ABI, REASONS, QuotaGuardClient, planBudgets, senderDigest } from "../dist/quotaguard.js";
import { deployPolicy, startLocalChain } from "../examples/local-chain.mjs";

let passed = 0;
const check = (name, fn) => { fn(); passed++; console.log(`PASS  ${name}`); };

const POLICY = "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05";
const COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d";

check("digest matches the starter kit encoder, plain ping", () => {
  assert.equal(senderDigest({
    chainId: 688689, nonce: 0, maxPriorityFeePerGas: 0n, maxFeePerGas: 10000000000n,
    gasLimit: 200000n, to: COUNTER, value: 0n, data: "0x5c36b186", payer: POLICY, payerData: "0x",
  }), "0x8d8f98c818d38644c28cf0d5fc7903ba376d5af262740dac9f7580dd255fb02b");
});

check("digest matches the starter kit encoder, tip, nonce, payerData", () => {
  assert.equal(senderDigest({
    chainId: 688689, nonce: 7, maxPriorityFeePerGas: 1000000000n, maxFeePerGas: 18000000000n,
    gasLimit: 300000n, to: COUNTER, value: 0n,
    data: "0x3f8977bf0000000000000000000000000000000000000000000000000000000000000001",
    payer: POLICY, payerData: "0x1234",
  }), "0xfe9a4fee96d6f4b5e27d21003784839b9ace5735d722093ea9157c44c2b89277");
});

check("every contract reason code has a meaning, a fix, and a retry class", () => {
  // The 17 constants in src/QuotaPolicy.sol, ALLOW included.
  const contract = ["ALLOW", "PAUSED", "SENDER_MISMATCH", "WRONG_CHAIN", "NOT_SINGLE_CALL",
    "NONZERO_VALUE", "SENDER_NOT_ALLOWED", "TARGET_NOT_ALLOWED", "DATA_TOO_SHORT",
    "SELECTOR_NOT_ALLOWED", "GAS_LIMIT_ZERO", "GAS_CAP_EXCEEDED", "ZERO_MAX_FEE",
    "COST_OVERFLOW", "TX_COST_CAP_EXCEEDED", "TX_COUNT_EXCEEDED", "QUOTA_EXCEEDED"];
  assert.deepEqual(Object.keys(REASONS).sort(), [...contract].sort());
  for (const r of Object.values(REASONS)) assert.ok(r.meaning && r.fix && r.retry);
});

check("budget planner: exposure, binding limit, and loud warnings", () => {
  const senders = [
    { sender: "0x70997970C51812dc3A010C7d01b50e0d17dc79C8", budgetWei: parseEther("0.02"), maxTransactions: 25n },
    { sender: "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC", budgetWei: parseEther("0.1"), maxTransactions: 2n },
  ];
  const ok = planBudgets({ lockedWei: parseEther("1"), senders, typicalUpfrontWei: parseEther("0.002"), maxUpfrontCostPerTx: parseEther("0.006") });
  assert.equal(ok.epochExposureWei, parseEther("0.12"));
  assert.equal(ok.perSender[0].bindingLimit, "money");
  assert.equal(ok.perSender[1].bindingLimit, "count");
  const over = planBudgets({ lockedWei: parseEther("0.05"), senders, typicalUpfrontWei: parseEther("0.002"), maxUpfrontCostPerTx: parseEther("0.006") });
  assert.equal(over.fitsLock, false);
  assert.equal(over.headroomWei, 0n);
  const tiny = planBudgets({
    lockedWei: parseEther("1"), typicalUpfrontWei: parseEther("0.002"), maxUpfrontCostPerTx: parseEther("0.006"),
    senders: [{ sender: senders[0].sender, budgetWei: parseEther("0.001"), maxTransactions: 5n }],
  });
  assert.equal(tiny.warnings.length, 2); // cannot afford one call, cap above budget
});

check("configuration plan encodes the calls it describes, in safe order", () => {
  const sdk = new QuotaGuardClient({}, POLICY);
  const plan = sdk.planConfiguration({
    limits: { maxGasLimitPerTx: 300000n, maxUpfrontCostPerTx: parseEther("0.006") },
    targets: [{ target: COUNTER, selectors: ["0x5c36b186"] }],
    senders: [{ sender: "0x70997970C51812dc3A010C7d01b50e0d17dc79C8", budgetWei: parseEther("0.02"), maxTransactions: 25n }],
  });
  const iface = new Interface(QUOTA_POLICY_ABI);
  assert.deepEqual(plan.map((c) => iface.parseTransaction({ data: c.data }).name),
    ["setLimits", "setTargetAllowed", "setSelectorAllowed", "setSenderRule"]);
  assert.ok(plan.every((c) => c.to === POLICY));
  assert.throws(() => sdk.planConfiguration({ targets: [{ target: COUNTER, selectors: ["0x1234"] }] }), /4 bytes/);
  assert.throws(() => sdk.planConfiguration({ senders: [{ sender: COUNTER, budgetWei: 0n, maxTransactions: 1n }] }), /positive/);
});

// Integration: the real contract, judged only through the SDK.
const chain = await startLocalChain(18778);
try {
  const { provider } = chain;
  const { operator, policy, deployTarget } = await deployPolicy(provider);
  const policyAddress = await policy.getAddress();
  const target = await (await deployTarget()).getAddress();
  const ana = await (await provider.getSigner(1)).getAddress();
  const sdk = new QuotaGuardClient(provider, policyAddress);
  for (const call of sdk.planConfiguration({
    targets: [{ target, selectors: ["0x5c36b186"] }],
    senders: [{ sender: ana, budgetWei: parseEther("0.01"), maxTransactions: 25n }],
  })) await (await operator.sendTransaction({ to: call.to, data: call.data })).wait();

  const ping = { sender: ana, to: target, data: "0x5c36b186", gasLimit: 200000n, maxFeePerGas: 10000000000n };
  assert.equal((await sdk.preview(ping)).reason, "PAUSED");
  passed++; console.log("PASS  a fresh policy answers PAUSED through the SDK, not a guess");

  await (await policy.setPaused(false)).wait();
  const exact = await sdk.preview({ ...ping, gasLimit: 300000n, maxFeePerGas: 20000000000n });
  assert.equal(exact.reason, "ALLOW"); // 0.006, the fee cap to the wei
  const over = await sdk.preview({ ...ping, gasLimit: 1n, maxFeePerGas: parseEther("0.006") + 1n });
  assert.equal(over.reason, "TX_COST_CAP_EXCEEDED");
  passed++; console.log("PASS  inclusive boundaries survive the SDK: cap exact allows, one wei more declines");

  const prepared = await sdk.prepareSponsored(ping);
  assert.equal(prepared.digest, senderDigest(prepared.envelope));
  assert.equal(prepared.envelope.payer, policyAddress);
  await assert.rejects(() => sdk.prepareSponsored({ ...ping, gasLimit: 300001n }), /GAS_CAP_EXCEEDED/);
  passed++; console.log("PASS  prepareSponsored hands back a signable envelope only on ALLOW");

  const status = await sdk.senderStatus(ana);
  assert.equal(status.callsLeftAt(parseEther("0.002")), 5n);
  assert.equal((await sdk.reservations(0)).length, 0);
  passed++; console.log("PASS  sender status and empty metering read the chain, not a cache");
} finally {
  chain.stop();
}

console.log(`\nSDK TESTS PASSED (${passed} checks)`);
