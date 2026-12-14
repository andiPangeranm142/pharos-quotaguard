// Campaign 1 sponsored draw runner, kept as the record of how the draw in
// evidence/campaign1-draw.json was produced. Four fresh grinder test
// wallets sharing one surplus bucket drain it to exactly zero; a fresh
// calm test sender arriving after that still receives her full guaranteed
// floor. The five senders are team test wallets, disclosed as such in
// evidence/campaign1-predictions.json; no outside user is claimed.
// Predictions are written and fsynced before any broadcast, every hash is
// recorded before it is sent, and every receipt is checked in full before
// the next step. The recorded run is complete; the files in evidence/ are
// its output and this script refuses nothing on its own, so point
// CAMPAIGN1_WORKDIR somewhere disposable before any rerun and never at
// evidence/. Keys are read from mode-600 files outside the repository,
// named by environment variables, and never printed:
//
//   CAMPAIGN1_PACK_ENV     file holding PRIVATE_KEY_B (dust funder)
//   CAMPAIGN1_BACKEND_ENV  file holding FAIRSHARE_BACKEND_PRIVATE_KEY
//   CAMPAIGN1_WALLETS_ENV  file the fresh test wallet keys are written to
//   CAMPAIGN1_WORKDIR      predictions, state, and evidence output folder
//
//   node signer/campaign1-draw.mjs prepare    # predictions only, no send
//   node signer/campaign1-draw.mjs broadcast  # the recorded sequence
import { ethers } from 'ethers';
import { readFileSync, writeFileSync, openSync, fsyncSync, closeSync, existsSync, mkdirSync } from 'node:fs';
import { signSponsoredTransaction, decodeSponsoredTransaction } from './sponsored_tx.js';

const RPC = 'https://atlantic.dplabs-internal.com';
const CHAIN_ID = 688689n;
const POLICY = '0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD';
const COUNTER = '0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d';
const REGISTRY = '0x6971878d08a820dcd2ac83a879752788ade4f6c5';
const ACCOUNT_B = '0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa';
const CAMPAIGN_SIGNER = '0xaaDe1EAcdb084e5EF2884f8334Fc76FaA93F7b7c';
function requiredEnv(name) {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set; refusing to guess a key file path`);
  return value;
}
const PACK = requiredEnv('CAMPAIGN1_PACK_ENV');
const BACKEND = requiredEnv('CAMPAIGN1_BACKEND_ENV');
const WALLETS = requiredEnv('CAMPAIGN1_WALLETS_ENV');
const HERE = process.env.CAMPAIGN1_WORKDIR || '/tmp/campaign1-draw';
mkdirSync(HERE, { recursive: true });
const PRED = `${HERE}/predictions.json`;
const STATE = `${HERE}/state.json`;
const EVIDENCE = `${HERE}/evidence.json`;

const GAS_LIMIT = 250000n;
const MAX_FEE = 1200000000n; // 1.2 gwei, below the 2 gwei registry cap
const UPFRONT = GAS_LIMIT * MAX_FEE; // 300000000000000
const FLOOR = 1500000000000000n;
const BUCKET_WEI = 4800000000000000n;
const SURPLUS_SENDER = 1500000000000000n;
const FUND_WEI = 500000000000000n; // 0.0005 PHRS dust so each fresh sender exists on chain
const LABELS = ['G1', 'G2', 'G3', 'G4', 'CALM'];

const provider = new ethers.JsonRpcProvider(RPC);
const policyIface = new ethers.Interface([
  'function campaigns(uint256) view returns (address,bool,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256)',
  'function usageOf(uint256,address) view returns (uint256,bool,uint256,uint256,uint256,uint256,uint256,uint256)',
  'function bucketOf(uint256,address) view returns (uint256)',
  'function paused() view returns (bool)',
  'function preview((uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes)) view returns (bool,bytes32,uint256,uint256,uint256,uint256,uint256,uint256,uint256,bool)',
  'event BudgetReserved(uint256 indexed campaignId, address indexed sender, address indexed target, bytes4 selector, uint256 epoch, uint256 upfrontCostWei, uint256 fromFloorWei, uint256 fromSurplusWei, uint256 transactions)',
  'event SenderEnrolled(uint256 indexed campaignId, address indexed sender, uint256 epoch, uint256 enrolled)',
]);
const counterIface = new ethers.Interface([
  'function count() view returns (uint256)',
  'event Pinged(address indexed sender, uint256 indexed count)',
]);
const registryIface = new ethers.Interface([
  'function lockedBalanceOf(address) view returns (uint256)',
  'function maxGasPriceOf(address) view returns (uint256)',
]);

function envValue(path, name) {
  const m = readFileSync(path, 'utf8').match(new RegExp(`^${name}=(.+)$`, 'm'));
  if (!m) throw new Error(`${name} missing in key file`);
  return m[1].trim();
}
function writeFsync(path, text, mode) {
  writeFileSync(path, text, mode ? { mode } : undefined);
  const fd = openSync(path, 'r'); fsyncSync(fd); closeSync(fd);
}
const S = (x) => x.toString();
async function view(to, iface, name, args = [], from = undefined) {
  const data = iface.encodeFunctionData(name, args);
  const out = await provider.call({ to, data, from });
  return iface.decodeFunctionResult(name, out);
}
function bucketLocal(address) {
  const enc = ethers.AbiCoder.defaultAbiCoder().encode(['uint256', 'address'], [1n, address]);
  return Number(BigInt(ethers.keccak256(enc)) % 13n);
}

// Plan arithmetic, simulated in full before anything is signed for broadcast.
function buildSteps(counterStart) {
  const steps = [];
  let counter = counterStart;
  let bucketSpent = 0n;
  const usage = {};
  for (const l of LABELS) usage[l] = { floorSpent: 0n, surplusSpent: 0n, transactions: 0 };
  const sponsored = (label, note) => {
    const u = usage[label];
    const floorRem = FLOOR - u.floorSpent;
    const fromFloor = UPFRONT < floorRem ? UPFRONT : floorRem;
    const fromSurplus = UPFRONT - fromFloor;
    let reason = 'ALLOW';
    if (fromSurplus > SURPLUS_SENDER - u.surplusSpent) reason = 'SURPLUS_SENDER_CAP';
    else if (fromSurplus > BUCKET_WEI - bucketSpent) reason = 'SURPLUS_BUCKET_EMPTY';
    const allowed = reason === 'ALLOW';
    if (allowed) {
      u.floorSpent += fromFloor; u.surplusSpent += fromSurplus;
      u.transactions += 1; bucketSpent += fromSurplus; counter += 1;
    }
    steps.push({
      id: `S${steps.length + 1}`, kind: 'sponsored', sender: label, note,
      expectedReason: reason, expectedStatus: allowed ? 1 : 0,
      fromFloorWei: S(allowed ? fromFloor : 0n), fromSurplusWei: S(allowed ? fromSurplus : 0n),
      feePayer: allowed ? 'sponsor' : 'sender',
      senderDelta: allowed ? 'exactly 0' : 'negative decline fee',
      counterAfter: counter, bucketSpentAfterWei: S(bucketSpent),
      usageAfter: { floorSpentWei: S(u.floorSpent), surplusSpentWei: S(u.surplusSpent), transactions: u.transactions },
    });
  };
  for (const g of ['G1', 'G2', 'G3']) {
    for (let i = 1; i <= 10; i++) sponsored(g, `grinder ${g} action ${i} of 10 reachable`);
    sponsored(g, `grinder ${g} action 11, everything reachable taken`);
  }
  for (let i = 1; i <= 6; i++) sponsored('G4', `grinder G4 action ${i}, bucket runs dry inside this sender`);
  sponsored('G4', 'grinder G4 next action, shared bucket empty');
  for (let i = 1; i <= 5; i++) sponsored('CALM', `calm sender floor action ${i} of 5, after the bucket was drained`);
  sponsored('CALM', 'calm sender action 6, floor spent and shared bucket empty');
  return { steps, finalCounter: counter, finalBucketSpent: bucketSpent, usage };
}

async function liveBaseline() {
  const call = (to, iface, name, args = []) => ['eth_call', [{ to, data: iface.encodeFunctionData(name, args) }, 'latest']];
  const [pausedHex, c1Hex, c2Hex, lockedHex, capHex, countHex, block] = await rpcBatch([
    call(POLICY, policyIface, 'paused'),
    call(POLICY, policyIface, 'campaigns', [1n]),
    call(POLICY, policyIface, 'campaigns', [2n]),
    call(REGISTRY, registryIface, 'lockedBalanceOf', [POLICY]),
    call(REGISTRY, registryIface, 'maxGasPriceOf', [POLICY]),
    call(COUNTER, counterIface, 'count'),
    ['eth_getBlockByNumber', ['latest', false]],
  ]);
  const [paused] = policyIface.decodeFunctionResult('paused', pausedHex);
  const c1 = policyIface.decodeFunctionResult('campaigns', c1Hex);
  const c2 = policyIface.decodeFunctionResult('campaigns', c2Hex);
  const [locked] = registryIface.decodeFunctionResult('lockedBalanceOf', lockedHex);
  const [cap] = registryIface.decodeFunctionResult('maxGasPriceOf', capHex);
  const [count] = counterIface.decodeFunctionResult('count', countHex);
  return {
    block: Number(BigInt(block.number)), baseFeeWei: S(BigInt(block.baseFeePerGas ?? '0x0')), paused,
    campaign1: { signer: c1[0], active: c1[1], epoch: S(c1[2]), generation: S(c1[3]), floorWei: S(c1[4]), surplusPerBucketWei: S(c1[5]), surplusPerSenderWei: S(c1[6]), maxSenders: S(c1[7]), enrolled: S(c1[8]), maxTransactionsPerSender: S(c1[9]), bucketCount: S(c1[10]) },
    campaign2: { epoch: S(c2[2]), enrolled: S(c2[8]) },
    lockedWei: S(locked), registryCapWei: S(cap), counter: Number(count),
  };
}

async function prepare() {
  if (existsSync(PRED)) throw new Error('predictions.json already exists; refusing to regenerate over a written prediction');
  const base = await liveBaseline();
  console.log('baseline', JSON.stringify(base));
  if (base.paused) throw new Error('policy paused');
  if (base.campaign1.epoch !== '1' || base.campaign1.enrolled !== '0') throw new Error('campaign 1 not pristine epoch 1 enrolled 0');
  if (base.campaign1.floorWei !== S(FLOOR) || base.campaign1.surplusPerBucketWei !== S(BUCKET_WEI)) throw new Error('campaign 1 amounts differ from plan');
  if (BigInt(base.baseFeeWei) > MAX_FEE) throw new Error('base fee above signed max fee');
  if (BigInt(base.lockedWei) < 402n * 10n ** 17n) throw new Error('locked below 40.2 PROS water-level floor');

  // Fresh wallets, selected so all five share one surplus bucket: the worst
  // case for the calm sender, disclosed as a deliberate selection.
  const byBucket = new Map(); let generated = 0; let chosen = null;
  while (!chosen) {
    const w = ethers.Wallet.createRandom(); generated += 1;
    const b = bucketLocal(w.address);
    if (!byBucket.has(b)) byBucket.set(b, []);
    byBucket.get(b).push(w);
    if (byBucket.get(b).length >= 5) chosen = { bucket: b, wallets: byBucket.get(b).slice(0, 5) };
  }
  console.log(`generated ${generated} fresh wallets to find five sharing bucket ${chosen.bucket}`);
  const senders = {};
  LABELS.forEach((l, i) => { senders[l] = chosen.wallets[i]; });
  for (const l of LABELS) {
    const [onChain] = await view(POLICY, policyIface, 'bucketOf', [1n, senders[l].address]);
    if (Number(onChain) !== chosen.bucket) throw new Error(`bucketOf mismatch for ${l}`);
    const bal = await provider.getBalance(senders[l].address);
    const nonce = await provider.getTransactionCount(senders[l].address);
    if (bal !== 0n || nonce !== 0) throw new Error(`${l} is not fresh on chain`);
    console.log(l, senders[l].address, 'bucket', chosen.bucket, 'fresh, balance 0, nonce 0');
  }
  writeFsync(WALLETS,
    '# Campaign 1 draw fresh disclosed test wallets. Mode 600. Never commit.\n' +
    LABELS.map((l) => `CAMPAIGN1_${l}_PRIVATE_KEY=${senders[l].privateKey}`).join('\n') + '\n', 0o600);

  // Vouchers from the campaign backend signer, SDK issueVoucher shape.
  const backend = new ethers.Wallet(envValue(BACKEND, 'FAIRSHARE_BACKEND_PRIVATE_KEY'));
  if (backend.address !== CAMPAIGN_SIGNER) throw new Error('backend key does not derive the campaign signer');
  const domain = { name: 'QuotaGuard FairShare', version: 'fairshare', chainId: 688689, verifyingContract: POLICY };
  const types = { BudgetVoucher: [
    { name: 'campaignId', type: 'uint256' }, { name: 'sender', type: 'address' },
    { name: 'target', type: 'address' }, { name: 'selector', type: 'bytes4' },
    { name: 'epoch', type: 'uint256' }, { name: 'generation', type: 'uint256' },
    { name: 'voucherId', type: 'uint256' }, { name: 'maxGasLimit', type: 'uint256' },
    { name: 'maxFeePerGas', type: 'uint256' }] };
  const vouchers = {};
  for (const [i, l] of LABELS.entries()) {
    const voucher = { campaignId: 1n, sender: senders[l].address, target: COUNTER, selector: '0x5c36b186', epoch: 1n, generation: 1n, voucherId: BigInt(101 + i), maxGasLimit: GAS_LIMIT, maxFeePerGas: MAX_FEE };
    const sig = ethers.Signature.from(await backend.signTypedData(domain, types, voucher));
    const payerData = ethers.AbiCoder.defaultAbiCoder().encode(
      ['uint256', 'address', 'address', 'bytes4', 'uint256', 'uint256', 'uint256', 'uint256', 'uint256', 'uint256', 'uint256', 'uint256'],
      [voucher.campaignId, voucher.sender, voucher.target, voucher.selector, voucher.epoch, voucher.generation, voucher.voucherId, voucher.maxGasLimit, voucher.maxFeePerGas, BigInt(sig.r), BigInt(sig.s), BigInt(sig.v)]);
    vouchers[l] = { voucherId: 101 + i, payerData };
  }

  const plan = buildSteps(base.counter);
  const allow = plan.steps.filter((s) => s.expectedReason === 'ALLOW').length;
  console.log(`plan: ${plan.steps.length} sponsored steps, ${allow} ALLOW, ${plan.steps.length - allow} declines, counter ${base.counter} -> ${plan.finalCounter}, bucket spent ${plan.finalBucketSpent} of ${BUCKET_WEI}`);

  // Live preview simulation of each sender's first exact context, plus a
  // dry sign + decode of that envelope. Nothing is broadcast here.
  const dryRun = {};
  for (const l of LABELS) {
    const ctx = [[CHAIN_ID, senders[l].address, 0n, GAS_LIMIT, MAX_FEE, 0n, [[COUNTER, 0n, '0x5c36b186']], vouchers[l].payerData]];
    const r = await view(POLICY, policyIface, 'preview', ctx, senders[l].address);
    const reason = ethers.decodeBytes32String(r[1]);
    dryRun[l] = { previewAllowed: r[0], previewReason: reason, fromFloorWei: S(r[3]), fromSurplusWei: S(r[4]), bucket: chosen.bucket };
    if (!r[0] || reason !== 'ALLOW' || r[3] !== UPFRONT || r[4] !== 0n) throw new Error(`dry preview for ${l} is not ALLOW from floor`);
    const signed = signSponsoredTransaction(senders[l], { chainId: CHAIN_ID, nonce: 0n, maxPriorityFeePerGas: 0n, maxFeePerGas: MAX_FEE, gasLimit: GAS_LIMIT, to: COUNTER, value: 0n, data: '0x5c36b186', payer: POLICY, payerData: vouchers[l].payerData });
    const dec = decodeSponsoredTransaction(signed.raw);
    if (dec.sender !== senders[l].address || dec.hash !== signed.hash) throw new Error(`dry sign decode mismatch for ${l}`);
    console.log(l, 'dry preview ALLOW fromFloor', S(r[3]), 'dry sign ok', signed.hash);
  }

  const predictions = {
    title: 'Campaign 1 first sponsored draw: four fresh grinder test wallets drain the shared surplus bucket to zero, then a fresh calm test sender still receives her full guaranteed floor',
    honestScope: 'All five senders are fresh test wallets created for this run by the team and funded with dust by account B so they exist on chain. They are not outside users and no outside-user claim is made. The five were deliberately selected to share one surplus bucket, the worst case for the calm sender. Campaign 2 and the fifteen-step evidence run are untouched.',
    writtenAtWib: new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Jakarta' }) + ' WIB',
    policy: POLICY, counter: COUNTER, campaignId: 1, bucket: chosen.bucket,
    walletsGeneratedToSelectFiveSharingOneBucket: generated,
    senders: Object.fromEntries(LABELS.map((l) => [l, { address: senders[l].address, voucherId: vouchers[l].voucherId, payerData: vouchers[l].payerData }])),
    envelope: { gasLimit: S(GAS_LIMIT), maxFeePerGasWei: S(MAX_FEE), upfrontWei: S(UPFRONT), target: COUNTER, selector: '0x5c36b186', payer: POLICY },
    funding: { from: ACCOUNT_B, eachWei: S(FUND_WEI), kind: 'type 2 transfer, maxFee 2 gwei, tip 0, gas 21000' },
    baseline: base, dryRunFirstStepPerSender: dryRun,
    steps: plan.steps,
    finalExpectation: {
      counter: plan.finalCounter, bucketSpentWei: S(plan.finalBucketSpent), bucketRemainingWei: '0',
      campaign1Enrolled: 5, campaign1Epoch: 1, campaign2Epoch: 2, campaign2Enrolled: 1,
      calmFloorSpentWei: S(FLOOR), calmSurplusSpentWei: '0',
      lockedFallsByExactlySponsorFees: true,
    },
  };
  writeFsync(PRED, JSON.stringify(predictions, null, 2) + '\n');
  console.log('predictions written and fsynced:', PRED, 'keccak', ethers.keccak256(ethers.toUtf8Bytes(readFileSync(PRED, 'utf8'))));
}


// Batched raw JSON-RPC: the Atlantic endpoint takes seconds per request, so
// reads that can travel together do. Read-only batches retry once on a
// network error; a send never retries.
async function rpcBatch(calls) {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const res = await fetch(RPC, {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify(calls.map(([method, params], i) => ({ jsonrpc: '2.0', id: i, method, params }))),
        signal: AbortSignal.timeout(60000),
      });
      const arr = await res.json();
      return calls.map((_, i) => {
        const r = arr.find((x) => x.id === i);
        if (!r || r.error) throw new Error(`rpc ${calls[i][0]} error ${JSON.stringify(r?.error)}`);
        return r.result;
      });
    } catch (e) { if (attempt === 1) throw e; }
  }
}
async function waitReceiptRaw(hash) {
  for (let i = 0; i < 60; i++) {
    const [r] = await rpcBatch([['eth_getTransactionReceipt', [hash]]]);
    if (r) return r;
    await new Promise((res) => setTimeout(res, 3000));
  }
  throw new Error(`no receipt after 180s for ${hash}; not resending, check by hash and nonce`);
}


async function sendRawOnce(raw) {
  const res = await fetch(RPC, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'eth_sendRawTransaction', params: [raw] }),
    signal: AbortSignal.timeout(90000),
  });
  const j = await res.json();
  if (j.error) throw new Error(`eth_sendRawTransaction error ${JSON.stringify(j.error)}`);
  return j.result;
}

function loadState() { return existsSync(STATE) ? JSON.parse(readFileSync(STATE, 'utf8')) : { funding: {}, steps: {} }; }
function saveState(st) { writeFsync(STATE, JSON.stringify(st, null, 2) + '\n'); }

async function waitReceipt(hash) {
  for (let i = 0; i < 90; i++) {
    const r = await provider.getTransactionReceipt(hash);
    if (r) return r;
    await new Promise((res) => setTimeout(res, 2000));
  }
  throw new Error(`no receipt after 180s for ${hash}; not resending, check by hash and nonce`);
}


async function verifyStepReceipt(step, entry) {
  const raw = await waitReceiptRaw(entry.hash);
  const [balHex, countHex] = await rpcBatch([
    ['eth_getBalance', [entry.senderAddress, 'latest']],
    ['eth_call', [{ to: COUNTER, data: counterIface.encodeFunctionData('count') }, 'latest']],
  ]);
  const balBefore = BigInt(entry.balanceBeforeWei);
  const balAfter = BigInt(balHex);
  const countAfter = Number(BigInt(countHex));
  const gasUsed = BigInt(raw.gasUsed);
  const gasPrice = BigInt(raw.effectiveGasPrice);
  const fee = gasUsed * gasPrice;
  const reserved = raw.logs.filter((x) => x.address.toLowerCase() === POLICY.toLowerCase())
    .map((x) => { try { return policyIface.parseLog(x); } catch { return null; } })
    .filter((x) => x && x.name === 'BudgetReserved');
  const pinged = raw.logs.filter((x) => x.address.toLowerCase() === COUNTER.toLowerCase())
    .map((x) => { try { return counterIface.parseLog(x); } catch { return null; } })
    .filter((x) => x && x.name === 'Pinged');
  const status = Number(BigInt(raw.status));
  const checks = {
    status: status === step.expectedStatus,
    type53: raw.type === '0x53',
    from: raw.from.toLowerCase() === entry.senderAddress.toLowerCase(),
    to: (raw.to ?? '').toLowerCase() === COUNTER.toLowerCase(),
    payer: (raw.payer ?? '').toLowerCase() === POLICY.toLowerCase(),
    counter: countAfter === step.counterAfter,
    senderDelta: step.feePayer === 'sponsor' ? balAfter === balBefore : balBefore - balAfter === fee,
    reserved: step.expectedReason === 'ALLOW'
      ? reserved.length === 1 && reserved[0].args.fromFloorWei === BigInt(step.fromFloorWei) && reserved[0].args.fromSurplusWei === BigInt(step.fromSurplusWei) && reserved[0].args.campaignId === 1n
      : reserved.length === 0,
    pinged: step.expectedReason === 'ALLOW' ? pinged.length === 1 : pinged.length === 0,
  };
  entry.receipt = { status, type: '0x53', block: Number(BigInt(raw.blockNumber)), gasUsed: S(gasUsed), effectiveGasPriceWei: S(gasPrice), feeWei: S(fee), balanceAfterWei: S(balAfter), counterAfter: countAfter, checks };
  const failed = Object.entries(checks).filter(([, v]) => !v).map(([k]) => k);
  return { receipt: entry.receipt, fee, failed };
}

async function broadcast() {
  const pred = JSON.parse(readFileSync(PRED, 'utf8'));
  const st = loadState();
  const base = await liveBaseline();
  console.log('preflight', JSON.stringify(base));
  const alreadyStarted = Object.keys(st.funding).length > 0;
  if (!alreadyStarted) {
    if (base.counter !== pred.baseline.counter) throw new Error('counter moved since predictions; refusing, re-prepare');
    if (base.campaign1.enrolled !== '0' || base.campaign1.epoch !== '1') throw new Error('campaign 1 moved since predictions; refusing');
    if (base.lockedWei !== pred.baseline.lockedWei) throw new Error('locked moved since predictions; refusing');
  }
  if (base.paused) throw new Error('policy paused');
  if (BigInt(base.baseFeeWei) > MAX_FEE) throw new Error('base fee above signed max fee; stopping before broadcast');

  const wallets = {};
  for (const l of LABELS) {
    wallets[l] = new ethers.Wallet(envValue(WALLETS, `CAMPAIGN1_${l}_PRIVATE_KEY`));
    if (wallets[l].address !== pred.senders[l].address) throw new Error(`${l} key does not derive predicted address`);
  }
  const bWallet = new ethers.Wallet(envValue(PACK, 'PRIVATE_KEY_B'));
  if (bWallet.address !== ACCOUNT_B) throw new Error('pack B does not derive account B');

  // Funding dust, hash recorded before each send, receipt checked in full.
  for (const l of LABELS) {
    if (st.funding[l]?.receipt) { console.log('funding', l, 'already verified', st.funding[l].hash); continue; }
    if (st.funding[l]?.hash) throw new Error(`funding ${l} hash recorded but no verified receipt; check manually, not resending`);
    const nonce = await provider.getTransactionCount(ACCOUNT_B, 'pending');
    const tx = { type: 2, chainId: 688689, nonce, to: pred.senders[l].address, value: FUND_WEI, gasLimit: 21000n, maxFeePerGas: 2000000000n, maxPriorityFeePerGas: 0n };
    const raw = await bWallet.signTransaction(tx);
    const hash = ethers.keccak256(raw);
    st.funding[l] = { hash, nonce, to: tx.to, valueWei: S(FUND_WEI) }; saveState(st);
    console.log('funding', l, 'hash recorded pre-send', hash);
    const sent = await provider.broadcastTransaction(raw);
    if (sent.hash !== hash) throw new Error('node hash differs from recorded hash');
    const r = await waitReceipt(hash);
    const bal = await provider.getBalance(pred.senders[l].address);
    if (r.status !== 1 || bal !== FUND_WEI) throw new Error(`funding ${l} receipt/balance mismatch status=${r.status} bal=${bal}`);
    st.funding[l].receipt = { status: r.status, block: r.blockNumber, gasUsed: S(r.gasUsed), effectiveGasPriceWei: S(r.gasPrice), feeWei: S(r.gasUsed * r.gasPrice) };
    saveState(st);
    console.log('funding', l, 'verified block', r.blockNumber, 'gas', S(r.gasUsed));
  }

  let sponsorFees = 0n;
  for (const step of pred.steps) {
    const done = st.steps[step.id];
    if (done?.receipt) {
      if (step.feePayer === 'sponsor') sponsorFees += BigInt(done.receipt.feeWei);
      console.log(step.id, step.sender, 'already verified', done.hash); continue;
    }
    if (done?.hash) {
      done.senderAddress = pred.senders[step.sender].address;
      // A recorded hash with no receipt and the planned nonce still
      // unconsumed means the send itself timed out before the node took
      // it. Resending the identical signed envelope is the same
      // transaction with the same hash, never a second spend; the hash
      // equality assertion below is what makes that safe.
      const [existing, nonceHex] = await rpcBatch([
        ['eth_getTransactionReceipt', [done.hash]],
        ['eth_getTransactionCount', [done.senderAddress, 'pending']],
      ]);
      if (!existing && Number(BigInt(nonceHex)) === done.nonce) {
        const signed = signSponsoredTransaction(wallets[step.sender], { chainId: CHAIN_ID, nonce: BigInt(done.nonce), maxPriorityFeePerGas: 0n, maxFeePerGas: MAX_FEE, gasLimit: GAS_LIMIT, to: COUNTER, value: 0n, data: '0x5c36b186', payer: POLICY, payerData: pred.senders[step.sender].payerData });
        if (signed.hash !== done.hash) throw new Error(`${step.id} re-signed hash differs from recorded hash; refusing to send anything`);
        console.log(step.id, 'send timed out before acceptance, nonce unconsumed; resending identical envelope', done.hash);
        const nodeHash = await sendRawOnce(signed.raw);
        if (nodeHash !== done.hash) throw new Error('node hash differs from recorded hash');
      }
      const v = await verifyStepReceipt(step, done); saveState(st);
      if (v.failed.length) throw new Error(`${step.id} resumed receipt checks failed: ${v.failed.join(', ')}`);
      if (step.feePayer === 'sponsor') sponsorFees += v.fee;
      console.log(step.id, step.sender, 'resumed and verified by recorded hash', done.hash);
      continue;
    }
    const l = step.sender;
    const nonce = pred.steps.filter((s) => s.sender === l && Number(s.id.slice(1)) < Number(step.id.slice(1))).length;
    // Exact-context preview simulation immediately before broadcast, batched
    // with the nonce, balance, and Counter reads it must agree with.
    const ctx = [[CHAIN_ID, pred.senders[l].address, BigInt(nonce), GAS_LIMIT, MAX_FEE, 0n, [[COUNTER, 0n, '0x5c36b186']], pred.senders[l].payerData]];
    const [nonceHex, balHex, countHex, pvHex] = await rpcBatch([
      ['eth_getTransactionCount', [pred.senders[l].address, 'pending']],
      ['eth_getBalance', [pred.senders[l].address, 'latest']],
      ['eth_call', [{ to: COUNTER, data: counterIface.encodeFunctionData('count') }, 'latest']],
      ['eth_call', [{ to: POLICY, from: pred.senders[l].address, data: policyIface.encodeFunctionData('preview', ctx) }, 'latest']],
    ]);
    if (Number(BigInt(nonceHex)) !== nonce) throw new Error(`${step.id} live nonce ${nonceHex} != planned ${nonce}; stopping before broadcast`);
    const pv = policyIface.decodeFunctionResult('preview', pvHex);
    const pvReason = ethers.decodeBytes32String(pv[1]);
    const pvFromFloor = step.expectedReason === 'ALLOW' ? BigInt(step.fromFloorWei) : null;
    if (pvReason !== step.expectedReason) throw new Error(`${step.id} preview ${pvReason} != predicted ${step.expectedReason}; stopping before broadcast`);
    if (pvFromFloor !== null && (pv[3] !== pvFromFloor || pv[4] !== BigInt(step.fromSurplusWei))) throw new Error(`${step.id} preview split differs from prediction; stopping`);
    const balBefore = BigInt(balHex);
    const countBefore = BigInt(countHex);
    const signed = signSponsoredTransaction(wallets[l], { chainId: CHAIN_ID, nonce: BigInt(nonce), maxPriorityFeePerGas: 0n, maxFeePerGas: MAX_FEE, gasLimit: GAS_LIMIT, to: COUNTER, value: 0n, data: '0x5c36b186', payer: POLICY, payerData: pred.senders[l].payerData });
    const dec = decodeSponsoredTransaction(signed.raw);
    if (dec.sender !== pred.senders[l].address) throw new Error(`${step.id} decoded sender mismatch`);
    st.steps[step.id] = { hash: signed.hash, sender: l, senderAddress: pred.senders[l].address, nonce, previewReason: pvReason, balanceBeforeWei: S(balBefore), counterBefore: Number(countBefore) };
    saveState(st);
    console.log(step.id, l, step.expectedReason, 'hash recorded pre-send', signed.hash);
    const nodeHash = await sendRawOnce(signed.raw);
    if (nodeHash !== signed.hash) throw new Error('node hash differs from recorded hash');
    const v = await verifyStepReceipt(step, st.steps[step.id]);
    saveState(st);
    if (v.failed.length) throw new Error(`${step.id} receipt checks failed: ${v.failed.join(', ')}; stopping, state saved`);
    if (step.feePayer === 'sponsor') sponsorFees += v.fee;
    console.log(step.id, l, 'verified status', v.receipt.status, 'block', v.receipt.block, 'gas', v.receipt.gasUsed, 'fee', S(v.fee), 'counter', v.receipt.counterAfter);
  }

  // Final read-back against every prediction.
  const fin = await liveBaseline();
  const usage = {};
  const usageHexes = await rpcBatch(LABELS.map((l) => ['eth_call', [{ to: POLICY, data: policyIface.encodeFunctionData('usageOf', [1n, pred.senders[l].address]) }, 'latest']]));
  LABELS.forEach((l, i) => {
    const u = policyIface.decodeFunctionResult('usageOf', usageHexes[i]);
    usage[l] = { epoch: S(u[0]), enrolled: u[1], floorSpentWei: S(u[2]), floorRemainingWei: S(u[3]), surplusSpentWei: S(u[4]), transactions: S(u[5]), bucket: S(u[6]), surplusBucketRemainingWei: S(u[7]) };
  });
  const lockedDelta = BigInt(pred.baseline.lockedWei) - BigInt(fin.lockedWei);
  const finalChecks = {
    counter: fin.counter === pred.finalExpectation.counter,
    campaign1Enrolled5: fin.campaign1.enrolled === '5',
    campaign1Epoch1: fin.campaign1.epoch === '1',
    campaign2Untouched: fin.campaign2.epoch === '2' && fin.campaign2.enrolled === '1',
    bucketEmpty: LABELS.every((l) => usage[l].surplusBucketRemainingWei === '0'),
    calmFullFloor: usage.CALM.floorSpentWei === S(FLOOR) && usage.CALM.surplusSpentWei === '0' && usage.CALM.transactions === '5',
    lockedDeltaEqualsSponsorFees: lockedDelta === sponsorFees,
    unpaused: fin.paused === false,
  };
  const evidence = { predictionsKeccak: ethers.keccak256(ethers.toUtf8Bytes(readFileSync(PRED, 'utf8'))), baseline: pred.baseline, final: fin, usage, sponsorFeesWei: S(sponsorFees), lockedDeltaWei: S(lockedDelta), finalChecks, funding: st.funding, steps: st.steps };
  writeFsync(EVIDENCE, JSON.stringify(evidence, null, 2) + '\n');
  console.log('final', JSON.stringify({ fin, usage, sponsorFeesWei: S(sponsorFees), lockedDeltaWei: S(lockedDelta), finalChecks }, null, 2));
  if (Object.values(finalChecks).some((v) => !v)) throw new Error('final checks failed; evidence saved');
  console.log('ALL CHECKS PASSED');
}

const phase = process.argv[2];
if (phase === 'prepare') await prepare();
else if (phase === 'broadcast') await broadcast();
else throw new Error('usage: campaign1-draw.mjs prepare|broadcast');
