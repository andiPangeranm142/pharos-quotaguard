#!/usr/bin/env node
// Exact tests for signer/send-sponsored.mjs. No Atlantic transaction, no
// real key: the dummy key is the integer 1, built in code so no
// key-shaped string sits in the tree, and the chain is a disposable
// local Anvil running the real compiled QuotaPolicy, Counter, and the
// test mock registry.
//
// What is proven here, and what is not. Proven: the 0x53 envelope round
// trips field for field with the sender recovered, the willPay selector
// is 0x1e0cf379 derived from the signature rather than trusted, every
// refusal fires before signing, and a dry run against a real deployed
// policy gets the contract's own ALLOW and reason-coded declines. Not
// proven, and said plainly in the output: Anvil does not implement the
// Pharos 0x53 type, so the broadcast test asserts the node rejection is
// surfaced exactly and no receipt is claimed. The admissible broadcast
// exists only on Atlantic, through a funded payer.

import { spawn, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ethers } from 'ethers';
import {
  WILLPAY_SELECTOR,
  WILLPAY_SIGNATURE,
  decodeSponsoredTransaction,
  signSponsoredTransaction,
} from './sponsored_tx.js';
import {
  CHAIN_ID,
  KEY_VARIABLE,
  Refusal,
  gweiToWei,
  makeRpc,
  parseArgs,
  run,
} from './send-sponsored.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const DUMMY_KEY = `0x${'0'.repeat(63)}1`; // the integer 1, nobody's key
const ENV = { [KEY_VARIABLE]: DUMMY_KEY };
const dummy = new ethers.Wallet(DUMMY_KEY);
let passed = 0;
function check(label, condition, detail = '') {
  if (!condition) throw new Error(`FAIL ${label} ${detail}`);
  passed += 1;
  console.log(`PASS ${label}`);
}
async function refuses(label, promise, needle) {
  try {
    await promise;
  } catch (error) {
    check(label, error instanceof Refusal && error.message.includes(needle),
      `got: ${error.message}`);
    return;
  }
  throw new Error(`FAIL ${label}: no refusal`);
}

// --- selector, derived not trusted -------------------------------------
check('willPay selector is 0x1e0cf379',
  WILLPAY_SELECTOR === '0x1e0cf379'
  && ethers.id(WILLPAY_SIGNATURE).slice(0, 10) === '0x1e0cf379');
check('ping() selector is 0x5c36b186', ethers.id('ping()').slice(0, 10) === '0x5c36b186');
check('gwei parsing is exact integer arithmetic',
  gweiToWei('1.5', 'x') === 1500000000n && gweiToWei('20', 'x') === 20000000000n
  && gweiToWei('0.000000001', 'x') === 1n);

// --- envelope round trip, every field ----------------------------------
const fields = {
  chainId: CHAIN_ID, nonce: 7n, maxPriorityFeePerGas: 0n,
  maxFeePerGas: 2000000000n, gasLimit: 200000n,
  to: '0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d', value: 0n,
  data: '0x5c36b186', accessList: [],
  payer: '0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05', payerData: '0x',
};
const signed = signSponsoredTransaction(dummy, fields);
const decoded = decodeSponsoredTransaction(signed.raw);
check('envelope starts with the 0x53 type byte', signed.raw.startsWith('0x53'));
check('round trip: type, chain, nonce',
  decoded.type === '0x53' && decoded.chainId === 688689n && decoded.nonce === 7n);
check('round trip: fees and gas',
  decoded.maxFeePerGas === 2000000000n && decoded.maxPriorityFeePerGas === 0n
  && decoded.gasLimit === 200000n
  && decoded.upfrontMaxCostWei === 200000n * 2000000000n);
check('round trip: target, value, data, payer, payerData',
  decoded.to.toLowerCase() === fields.to && decoded.value === 0n
  && decoded.data === '0x5c36b186'
  && decoded.payer === fields.payer && decoded.payerData === '0x');
check('round trip: sender recovered from the signature alone',
  decoded.sender === dummy.address && decoded.hash === signed.hash);
const withData = decodeSponsoredTransaction(signSponsoredTransaction(dummy, {
  ...fields, nonce: 8n, payerData: '0xdeadbeef', value: 1n,
}).raw);
check('round trip: non-empty payerData and 1 wei value survive',
  withData.payerData === '0xdeadbeef' && withData.value === 1n);
console.log(`pinned dummy envelope hash ${signed.hash}`);

// --- refusals that need no chain ---------------------------------------
const base = ['--payer', fields.payer, '--to', fields.to, '--data', '0x5c36b186',
  '--gas-limit', '200000', '--max-fee-gwei', '2'];
await refuses('no key in the environment refuses',
  run(parseArgs(base), {}, async () => { throw new Error('unreachable'); }),
  'is not set');
await refuses('a key-shaped argument is not an interface',
  Promise.resolve().then(() => parseArgs([...base, '--private-key', 'x'])),
  'never an argument');
await refuses('no fee refuses, there is no default fee',
  Promise.resolve().then(() => parseArgs(base.slice(0, -2))), 'no default fee');
await refuses('wrong expected sender refuses before the chain is read',
  run(parseArgs([...base, '--expect-sender',
    '0x000000000000000000000000000000000000dEaD']), ENV,
  async () => { throw new Error('unreachable'); }), 'nothing was signed');
await refuses('a different chain refuses',
  run(parseArgs(base), ENV, async (method) => (method === 'eth_chainId' ? '0x1' : '0x0')),
  'not Pharos Atlantic');

// --- the real contracts on a disposable Anvil --------------------------
function artifact(relative) {
  const path = join(ROOT, 'out', relative);
  if (!existsSync(path)) {
    const build = spawnSync('forge', ['build'], { cwd: ROOT, encoding: 'utf8' });
    if (build.status !== 0) throw new Error(`forge build failed:\n${build.stdout}\n${build.stderr}`);
  }
  return JSON.parse(readFileSync(path, 'utf8'));
}
const PORT = 18753;
const RPC_URL = `http://127.0.0.1:${PORT}`;
const anvil = spawn('anvil',
  ['--chain-id', '688689', '--port', String(PORT), '--silent'],
  { stdio: 'ignore' });
try {
  const provider = new ethers.JsonRpcProvider(RPC_URL, 688689, { staticNetwork: true });
  for (let i = 0; ; i += 1) {
    try { await provider.getBlockNumber(); break; } catch {
      if (i > 50) throw new Error('anvil did not come up');
      await new Promise((r) => { setTimeout(r, 200); });
    }
  }
  // Anvil account 0, from its own unlocked list. No key is written here.
  const owner = await provider.getSigner(0);
  const deploy = async (relative, args = []) => {
    const a = artifact(relative);
    const factory = new ethers.ContractFactory(a.abi, a.bytecode.object, owner);
    const contract = await factory.deploy(...args);
    await contract.waitForDeployment();
    return contract;
  };
  const registry = await deploy('QuotaPolicy.t.sol/MockSponsorRegistry.json');
  const policy = await deploy('QuotaPolicy.sol/QuotaPolicy.json',
    [await registry.getAddress(), 688689, 300000, 6000000000000000n]);
  const counter = await deploy('Counter.sol/Counter.json');
  const [registryAt, policyAt, counterAt] = await Promise.all(
    [registry.getAddress(), policy.getAddress(), counter.getAddress()]);
  await (await policy.setVaultMaxGasPrice(20000000000n)).wait();
  await (await policy.setSenderRule(dummy.address, true, 10000000000000000n, 25)).wait();
  await (await policy.setTargetAllowed(counterAt, true)).wait();
  await (await policy.setSelectorAllowed(counterAt, '0x5c36b186', true)).wait();

  const local = ['--rpc', RPC_URL, '--registry', registryAt, '--payer', policyAt,
    '--to', counterAt, '--data', '0x5c36b186', '--gas-limit', '200000',
    '--max-fee-gwei', '2'];
  const rpc = makeRpc(RPC_URL);

  await refuses('paused policy: the contract decline refuses the dry run',
    run(parseArgs(local), ENV, rpc), 'PAUSED');
  const declined = await run(parseArgs([...local, '--allow-decline']), ENV, rpc);
  check('decline evidence on purpose is labelled sender-pays',
    declined.preview.allowed === false && declined.preview.reason === 'PAUSED'
    && declined.warning.includes('charged to you'));
  check('unfunded dry run is allowed and labelled, nothing sent',
    declined.mode.startsWith('dry run') && declined.funding.includes('0 locked')
    && declined.raw === undefined);

  await (await policy.setPaused(false)).wait();
  const dry = await run(parseArgs(local), ENV, rpc);
  check('dry run ALLOW from the deployed contract itself',
    dry.preview.allowed === true && dry.preview.reason === 'ALLOW');
  check('reservation is gasLimit times maxFeePerGas, to the wei',
    dry.worstCaseReservationWei === '400000000000000'
    && dry.preview.upfrontCostWei === '400000000000000');
  check('dry run sends nothing and hides the raw bytes by default',
    dry.mode === 'dry run, nothing sent' && dry.raw === undefined
    && Number(await counter.count()) === 0);
  const shown = await run(parseArgs([...local, '--show-raw']), ENV, rpc);
  check('--show-raw envelope decodes to the same sender, payer, target',
    (() => { const d = decodeSponsoredTransaction(shown.raw);
      return d.sender === dummy.address && d.payer === policyAt
        && d.to === counterAt && d.data === '0x5c36b186'; })());

  await refuses('one gas above the policy cap declines by name',
    run(parseArgs(local.map((a) => (a === '200000' ? '300001' : a))), ENV, rpc),
    'GAS_CAP_EXCEEDED');
  await refuses('a fee above the registry cap refuses before signing',
    run(parseArgs([...local.slice(0, -2), '--max-fee-gwei', '20.000000001']), ENV, rpc),
    'TX_SPONSOR_GASPRICE_TOO_HIGH');
  await refuses('broadcast with 0 locked refuses',
    run(parseArgs([...local, '--broadcast']), ENV, rpc), '0 locked');

  await (await policy.fundAndLock({ value: ethers.parseEther('500') })).wait();
  check('mock registry lock read back',
    (await registry.lockedBalanceOf(policyAt)) === ethers.parseEther('500'));
  // Anvil has no Pharos 0x53 type. The honest assertion is that the node
  // rejection surfaces exactly, once, with no receipt claimed.
  await refuses('Anvil broadcast: node rejection surfaced, no receipt claimed',
    run(parseArgs([...local, '--broadcast']), ENV, rpc),
    'no receipt exists');
  check('Counter never moved: no local send was dressed up as sponsored',
    Number(await counter.count()) === 0);

  // FairShare answers preview() with ten words, not six. A signer that
  // assumed the QuotaPolicy shape would mislabel the floor as money
  // spent, so the real contract and a real backend voucher run here.
  const fair = await deploy('FairSharePolicy.sol/FairSharePolicy.json',
    [registryAt, 688689, 300000, 600000000000000n]);
  const fairAt = await fair.getAddress();
  const backend = new ethers.Wallet(`0x${'0'.repeat(63)}2`); // integer 2
  await (await fair.setVaultMaxGasPrice(2000000000n)).wait();
  // Floor 0.0015, surplus bucket 0.001, per sender 0.0005, 4 senders.
  await (await fair.createCampaign(backend.address, 1500000000000000n,
    1000000000000000n, 500000000000000n, 4, 20, 1)).wait();
  await (await fair.setPaused(false)).wait();
  const voucher = {
    campaignId: 1n, sender: dummy.address, target: counterAt, selector: '0x5c36b186',
    epoch: 1n, generation: 1n, voucherId: 1n, maxGasLimit: 250000n,
    maxFeePerGas: 1200000000n,
  };
  const signature = await backend.signTypedData(
    { name: 'QuotaGuard FairShare', version: 'fairshare', chainId: 688689, verifyingContract: fairAt },
    { BudgetVoucher: [
      { name: 'campaignId', type: 'uint256' }, { name: 'sender', type: 'address' },
      { name: 'target', type: 'address' }, { name: 'selector', type: 'bytes4' },
      { name: 'epoch', type: 'uint256' }, { name: 'generation', type: 'uint256' },
      { name: 'voucherId', type: 'uint256' }, { name: 'maxGasLimit', type: 'uint256' },
      { name: 'maxFeePerGas', type: 'uint256' }] },
    voucher);
  const sig = ethers.Signature.from(signature);
  const payerData = ethers.AbiCoder.defaultAbiCoder().encode(
    ['uint256', 'address', 'address', 'bytes4', 'uint256', 'uint256', 'uint256',
      'uint256', 'uint256', 'uint256', 'uint256', 'uint256'],
    [voucher.campaignId, voucher.sender, voucher.target, voucher.selector, voucher.epoch,
      voucher.generation, voucher.voucherId, voucher.maxGasLimit, voucher.maxFeePerGas,
      BigInt(sig.r), BigInt(sig.s), BigInt(sig.v)]);
  const fairArgs = ['--rpc', RPC_URL, '--registry', registryAt, '--payer', fairAt,
    '--to', counterAt, '--data', '0x5c36b186', '--gas-limit', '250000',
    '--max-fee-gwei', '1.2', '--payer-data', payerData];
  const fairDry = await run(parseArgs(fairArgs), ENV, rpc);
  check('FairShare voucher dry run ALLOW, shape read from the answer',
    fairDry.preview.policy === 'FairSharePolicy' && fairDry.preview.allowed === true
    && fairDry.preview.reason === 'ALLOW' && payerData.length === 2 + 384 * 2);
  check('FairShare split named honestly: floor pays, surplus untouched',
    fairDry.preview.upfrontCostWei === '300000000000000'
    && fairDry.preview.fromFloorWei === '300000000000000'
    && fairDry.preview.fromSurplusWei === '0'
    && fairDry.preview.floorRemainingWei === '1500000000000000'
    && fairDry.preview.spentWei === undefined);
  await refuses('the same envelope without its voucher declines by name',
    run(parseArgs(fairArgs.slice(0, -2)), ENV, rpc), 'VOUCHER_MALFORMED');
} finally {
  anvil.kill('SIGTERM');
}

console.log(`SIGNER TESTS PASSED (${passed} checks). Local Anvil and a dummy ` +
  'key only: no Atlantic transaction, and Anvil cannot produce a native ' +
  '0x53 receipt, which the broadcast test proves rather than hides.');
