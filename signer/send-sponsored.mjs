#!/usr/bin/env node
// Send one native type 0x53 sponsored transaction on Pharos Atlantic,
// with your own fresh account and your own key. This is the piece a
// browser wallet cannot do: no standard provider API signs a raw 0x53
// digest, and ethers, viem, and web3.js do not know the type.
//
// Dry by default. Without --broadcast this tool reads the chain, asks
// the payer contract itself whether it would approve the exact context,
// signs the envelope locally, decodes it back to prove the bytes say
// what you asked, and sends nothing. The signed raw bytes are printed
// only with --show-raw, because a signed transaction is a bearer object.
//
// Your key comes from one place only: the PHAROS_SENDER_PRIVATE_KEY
// environment variable, set by you, for a testnet account of yours. It
// is never taken from an argument (arguments land in shell history and
// process lists), never read from a file this tool chooses, never
// printed, and redacted out of any error. No key of the QuotaGuard team
// is in this repository, and none is needed here: any account the payer
// has a rule for can sign for itself.
//
// Refusals, all before anything is signed or sent:
// - the RPC is not chain 688689
// - the key is missing, malformed, or derives a different address than
//   --expect-sender
// - the payer has no registry cap, or your max fee is above that cap
//   (the node would reject it as TX_SPONSOR_GASPRICE_TOO_HIGH)
// - a withdrawal is pending for the payer (TX_SPONSOR_WITHDRAW_PENDING)
// - the payer contract's own preview() declines, unless you pass
//   --allow-decline on purpose to record decline evidence, in which
//   case you are told plainly that an included decline charges you
// - broadcasting while the payer has 0 locked, unless you pass
//   --allow-unfunded on purpose. A dry run against an unfunded payer is
//   allowed and labelled, because judging the rules should not need
//   the lock to exist first
//
// What this tool cannot promise: admission. The registry water level is
// a node rule (see docs/CAP_AND_WATER_LEVEL.md), so a payer can hold a
// real lock and still be below it. If the node refuses the broadcast,
// the exact refusal is printed and nothing is retried behind your back.
//
// Envelope encoding is the challenge organizers' starter kit encoder,
// vendored unmodified with attribution in sponsored_tx.js (Apache-2.0).
//
// Example, dry, against FairSharePolicy as payer and its Counter, with
// the 384 voucher bytes a campaign backend issued the sender:
//   PHAROS_SENDER_PRIVATE_KEY=0x... node signer/send-sponsored.mjs \
//     --payer 0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD \
//     --to 0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d \
//     --data 0x5c36b186 --gas-limit 250000 --max-fee-gwei 1.2 \
//     --payer-data 0x<the 384 voucher bytes>
// The earlier QuotaPolicy at 0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05
// takes the same command without --payer-data, and stays paused with 0
// locked as predecessor and fallback. FairShare is live and funded, so its
// dry run answers from real state, voucher and epoch included.
// Add --broadcast only when the dry run says ALLOW and you mean it.

import { ethers } from 'ethers';
import {
  WILLPAY_SELECTOR,
  WILLPAY_SIGNATURE,
  decodeSponsoredTransaction,
  signSponsoredTransaction,
} from './sponsored_tx.js';

export const CHAIN_ID = 688689n;
export const DEFAULT_RPC = 'https://atlantic.dplabs-internal.com';
export const DEFAULT_REGISTRY = '0x6971878d08a820dcd2ac83a879752788ade4f6c5';
export const KEY_VARIABLE = 'PHAROS_SENDER_PRIVATE_KEY';

const CONTEXT =
  '(uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes)';
const REGISTRY_ABI = [
  'function lockedBalanceOf(address) view returns (uint256)',
  'function maxGasPriceOf(address) view returns (uint256)',
  'function withdrawalOf(address) view returns (uint256,uint256)',
];
// Two policies share the preview selector and differ in what they
// answer: QuotaPolicy returns six words, FairShare ten (the floor and
// surplus split). The shape is read from the answer itself, never
// assumed, because decoding ten words as six would quietly mislabel
// the floor as money spent.
const PREVIEW_SHAPES = {
  6: {
    policy: 'QuotaPolicy',
    types: ['bool', 'bytes32', 'uint256', 'uint256', 'uint256', 'uint256'],
    names: ['allowed', 'reason', 'upfrontCostWei', 'spentWei', 'remainingWei', 'transactions'],
  },
  10: {
    policy: 'FairSharePolicy',
    types: ['bool', 'bytes32', 'uint256', 'uint256', 'uint256', 'uint256',
      'uint256', 'uint256', 'uint256', 'bool'],
    names: ['allowed', 'reason', 'upfrontCostWei', 'fromFloorWei', 'fromSurplusWei',
      'floorRemainingWei', 'surplusSenderRemainingWei', 'surplusBucketRemainingWei',
      'transactions', 'enrolled'],
  },
};
const PREVIEW_ABI = [`function preview(${CONTEXT}) view`];

export class Refusal extends Error {}

function refuse(message) {
  throw new Refusal(message);
}

export function redact(text) {
  return String(text)
    .replace(/0x[0-9a-fA-F]{64}/g, '0x[redacted]')
    .replace(/\b[0-9a-fA-F]{64}\b/g, '[redacted]');
}

export function parseArgs(argv) {
  const opts = {
    rpc: DEFAULT_RPC,
    registry: DEFAULT_REGISTRY,
    data: '0x',
    payerData: '0x',
    valueWei: '0',
    priorityGwei: '0',
    broadcast: false,
    allowDecline: false,
    allowUnfunded: false,
    showRaw: false,
    noPreview: false,
  };
  const valued = {
    '--rpc': 'rpc', '--registry': 'registry', '--payer': 'payer',
    '--to': 'to', '--data': 'data', '--payer-data': 'payerData',
    '--value-wei': 'valueWei', '--gas-limit': 'gasLimit',
    '--max-fee-gwei': 'maxFeeGwei', '--max-fee-wei': 'maxFeeWei',
    '--priority-gwei': 'priorityGwei', '--nonce': 'nonce',
    '--expect-sender': 'expectSender',
  };
  const flags = {
    '--broadcast': 'broadcast', '--allow-decline': 'allowDecline',
    '--allow-unfunded': 'allowUnfunded', '--show-raw': 'showRaw',
    '--no-preview': 'noPreview',
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (flags[arg]) { opts[flags[arg]] = true; continue; }
    if (valued[arg]) {
      if (i + 1 >= argv.length) refuse(`${arg} needs a value`);
      opts[valued[arg]] = argv[i + 1];
      i += 1;
      continue;
    }
    refuse(`unknown argument ${arg}. A key is never an argument; ` +
      `set ${KEY_VARIABLE} in your environment instead`);
  }
  for (const name of ['payer', 'to', 'gasLimit']) {
    if (!opts[name]) refuse(`--${name === 'gasLimit' ? 'gas-limit' : name} is required`);
  }
  if (!opts.maxFeeGwei && !opts.maxFeeWei) {
    refuse('--max-fee-gwei (or --max-fee-wei for an exact boundary) is required. ' +
      'There is no default fee on purpose: the fee you sign is the quota ' +
      'you reserve, gasLimit times maxFeePerGas');
  }
  if (opts.maxFeeGwei && opts.maxFeeWei) refuse('give one of --max-fee-gwei and --max-fee-wei');
  return opts;
}

function asBigInt(value, field) {
  let n;
  try { n = BigInt(value); } catch { refuse(`${field} is not an integer`); }
  if (n < 0n) refuse(`${field} must not be negative`);
  return n;
}

// Gwei may carry a decimal (1.5), wei never may. Integer arithmetic only,
// so a boundary fee is never rounded by a float.
export function gweiToWei(value, field) {
  const match = String(value).match(/^(\d+)(?:\.(\d{1,9}))?$/);
  if (!match) refuse(`${field} must be a non-negative gwei amount with at most 9 decimals`);
  return BigInt(match[1]) * 10n ** 9n + BigInt((match[2] ?? '').padEnd(9, '0') || '0');
}

function asAddress(value, field) {
  try { return ethers.getAddress(value); } catch { refuse(`${field} is not an address`); }
}

function asHexBytes(value, field) {
  if (typeof value !== 'string' || !/^0x([0-9a-fA-F]{2})*$/.test(value)) {
    refuse(`${field} is not even-length 0x hex`);
  }
  return value.toLowerCase();
}

export function walletFromEnvironment(env) {
  const raw = env[KEY_VARIABLE];
  if (!raw) {
    refuse(`${KEY_VARIABLE} is not set. Set it to your own Atlantic testnet ` +
      'key in your shell; this tool reads no other key source');
  }
  const trimmed = String(raw).trim();
  const normalized = trimmed.startsWith('0x') ? trimmed : `0x${trimmed}`;
  if (!/^0x[0-9a-fA-F]{64}$/.test(normalized)) {
    refuse(`${KEY_VARIABLE} is not a 32-byte hex private key`);
  }
  try {
    return new ethers.Wallet(normalized);
  } catch {
    refuse(`${KEY_VARIABLE} could not be loaded`);
  }
}

export function makeRpc(url) {
  return async (method, params = []) => {
    let response;
    try {
      response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
      });
    } catch (error) {
      refuse(`RPC ${method} could not be reached: ${redact(error.message)}`);
    }
    const body = await response.json().catch(() => null);
    if (!body || (body.result === undefined && !body.error)) {
      refuse(`RPC ${method} answered HTTP ${response.status} with no JSON-RPC result`);
    }
    if (body.error) {
      const error = new Error(redact(body.error.message ?? JSON.stringify(body.error)));
      error.rpcCode = body.error.code;
      throw error;
    }
    return body.result;
  };
}

async function view(rpc, to, abi, name, args, from) {
  const iface = new ethers.Interface(abi);
  const call = { to, data: iface.encodeFunctionData(name, args) };
  if (from) call.from = from;
  const result = await rpc('eth_call', [call, 'latest']);
  return iface.decodeFunctionResult(name, result);
}

export function previewContext(fields, sender) {
  return [[
    CHAIN_ID, sender, fields.nonce, fields.gasLimit, fields.maxFeePerGas,
    fields.maxPriorityFeePerGas,
    [[fields.to, fields.value, fields.data]],
    fields.payerData,
  ]];
}

export async function run(opts, env = process.env, rpc = makeRpc(opts.rpc)) {
  const wallet = walletFromEnvironment(env);
  if (opts.expectSender) {
    const expected = asAddress(opts.expectSender, '--expect-sender');
    if (wallet.address !== expected) {
      refuse(`your key derives ${wallet.address}, not ${expected}; nothing was signed`);
    }
  }
  const payer = asAddress(opts.payer, '--payer');
  const registry = asAddress(opts.registry, '--registry');
  if (payer === ethers.ZeroAddress) refuse('--payer must not be the zero address');
  const fields = {
    to: asAddress(opts.to, '--to'),
    data: asHexBytes(opts.data, '--data'),
    payerData: asHexBytes(opts.payerData, '--payer-data'),
    value: asBigInt(opts.valueWei, '--value-wei'),
    gasLimit: asBigInt(opts.gasLimit, '--gas-limit'),
    maxFeePerGas: opts.maxFeeWei
      ? asBigInt(opts.maxFeeWei, '--max-fee-wei')
      : gweiToWei(opts.maxFeeGwei, '--max-fee-gwei'),
    maxPriorityFeePerGas: gweiToWei(opts.priorityGwei, '--priority-gwei'),
  };
  if (fields.gasLimit === 0n) refuse('--gas-limit must be above zero');
  if (fields.maxFeePerGas === 0n) refuse('the max fee must be above zero');
  if (fields.maxPriorityFeePerGas > fields.maxFeePerGas) {
    refuse('--priority-gwei is above the max fee');
  }

  const chainId = BigInt(await rpc('eth_chainId'));
  if (chainId !== CHAIN_ID) {
    refuse(`the RPC is chain ${chainId}, not Pharos Atlantic ${CHAIN_ID}; ` +
      'refusing to sign a sponsored envelope for the wrong chain');
  }
  fields.nonce = opts.nonce !== undefined
    ? asBigInt(opts.nonce, '--nonce')
    : BigInt(await rpc('eth_getTransactionCount', [wallet.address, 'pending']));

  const [cap] = await view(rpc, registry, REGISTRY_ABI, 'maxGasPriceOf', [payer]);
  const [locked] = await view(rpc, registry, REGISTRY_ABI, 'lockedBalanceOf', [payer]);
  const [pendingExit] = await view(rpc, registry, REGISTRY_ABI, 'withdrawalOf', [payer]);
  if (cap === 0n) {
    refuse(`payer ${payer} has no SponsorRegistry gas-price cap (0). ` +
      'It is not wired to the registry, so no sponsored transaction ' +
      'through it can be admitted');
  }
  if (fields.maxFeePerGas > cap) {
    refuse(`your max fee ${fields.maxFeePerGas} wei is above the payer ` +
      `registry cap ${cap} wei; the node would reject this before ` +
      'inclusion as TX_SPONSOR_GASPRICE_TOO_HIGH. Sign at or below the cap');
  }
  if (pendingExit !== 0n) {
    refuse(`payer ${payer} has a pending registry withdrawal of ` +
      `${pendingExit} wei; sponsorship is stopped while an exit is pending`);
  }

  let preview = null;
  if (!opts.noPreview) {
    let raw;
    try {
      const iface = new ethers.Interface(PREVIEW_ABI);
      raw = await rpc('eth_call', [{
        to: payer, from: wallet.address,
        data: iface.encodeFunctionData('preview', previewContext(fields, wallet.address)),
      }, 'latest']);
    } catch (error) {
      refuse(`the payer preview() call failed (${redact(error.message)}). ` +
        'If this payer is not a QuotaGuard-shaped policy with a preview, ' +
        'say so on purpose with --no-preview and judge it yourself first');
    }
    const words = (String(raw).length - 2) / 64;
    const shape = PREVIEW_SHAPES[words];
    if (!shape) {
      refuse(`the payer preview() answered ${words} words, neither QuotaPolicy ` +
        '(6) nor FairSharePolicy (10); refusing to guess at its meaning. ' +
        'Judge it yourself and pass --no-preview on purpose if you mean it');
    }
    const answer = ethers.AbiCoder.defaultAbiCoder().decode(shape.types, raw);
    preview = { policy: shape.policy };
    shape.names.forEach((name, i) => { preview[name] = answer[i]; });
    preview.reason = ethers.decodeBytes32String(answer[1]).replace(/\0+$/, '');
    if (!preview.allowed && !opts.allowDecline) {
      refuse(`the payer contract declines this exact context: ${preview.reason}. ` +
        'Nothing was signed. Fix the context, or pass --allow-decline if ' +
        'recording an included decline is the point; an included decline ' +
        'charges its gas to you, the sender');
    }
  }
  if (opts.broadcast && locked === 0n && !opts.allowUnfunded) {
    refuse(`payer ${payer} has 0 locked in SponsorRegistry, so the node ` +
      'cannot admit a sponsored transaction through it yet. The dry run ' +
      'above is the honest evidence available today; pass ' +
      '--allow-unfunded only if you want the node refusal itself');
  }

  const signed = signSponsoredTransaction(wallet, {
    chainId: CHAIN_ID,
    nonce: fields.nonce,
    maxPriorityFeePerGas: fields.maxPriorityFeePerGas,
    maxFeePerGas: fields.maxFeePerGas,
    gasLimit: fields.gasLimit,
    to: fields.to,
    value: fields.value,
    data: fields.data,
    accessList: [],
    payer,
    payerData: fields.payerData,
  });

  // Prove the bytes before anyone trusts them: decode the envelope back
  // and compare every field, including the recovered sender.
  const decoded = decodeSponsoredTransaction(signed.raw);
  const same = (label, a, b) => {
    if (String(a).toLowerCase() !== String(b).toLowerCase()) {
      refuse(`signed envelope ${label} reads ${a}, not ${b}; refusing to hand it over`);
    }
  };
  same('type', decoded.type, '0x53');
  same('chainId', decoded.chainId, CHAIN_ID);
  same('nonce', decoded.nonce, fields.nonce);
  same('gasLimit', decoded.gasLimit, fields.gasLimit);
  same('maxFeePerGas', decoded.maxFeePerGas, fields.maxFeePerGas);
  same('maxPriorityFeePerGas', decoded.maxPriorityFeePerGas, fields.maxPriorityFeePerGas);
  same('to', decoded.to, fields.to);
  same('value', decoded.value, fields.value);
  same('data', decoded.data, fields.data);
  same('payer', decoded.payer, payer);
  same('payerData', decoded.payerData, fields.payerData);
  same('sender', decoded.sender, wallet.address);
  same('hash', decoded.hash, signed.hash);

  const report = {
    mode: opts.broadcast ? 'broadcast' : 'dry run, nothing sent',
    chainId: Number(CHAIN_ID),
    willPaySelector: WILLPAY_SELECTOR,
    sender: wallet.address,
    payer,
    registry,
    payerCapWei: cap.toString(),
    payerLockedWei: locked.toString(),
    nonce: fields.nonce.toString(),
    to: fields.to,
    data: fields.data,
    valueWei: fields.value.toString(),
    gasLimit: fields.gasLimit.toString(),
    maxFeePerGasWei: fields.maxFeePerGas.toString(),
    worstCaseReservationWei: (fields.gasLimit * fields.maxFeePerGas).toString(),
    preview: preview && Object.fromEntries(Object.entries(preview)
      .map(([name, value]) => [name, typeof value === 'bigint' ? value.toString() : value])),
    transactionHash: signed.hash,
    envelopeRoundTrip: 'every field decoded back equal, sender recovered',
  };
  if (preview && !preview.allowed) {
    report.warning = 'this context is declined by the payer; if included, ' +
      'its gas is charged to you, the sender, and no quota moves';
  }
  if (locked === 0n) {
    report.funding = 'the payer has 0 locked today, so this is rule ' +
      'evidence, not an admissible sponsored transaction yet';
  }
  if (opts.showRaw) report.raw = signed.raw;

  if (!opts.broadcast) return report;

  let nodeHash;
  try {
    nodeHash = await rpc('eth_sendRawTransaction', [signed.raw]);
  } catch (error) {
    refuse(`the node refused the broadcast and nothing was retried: ` +
      `${redact(error.message)}. Signed hash was ${signed.hash}; a refusal ` +
      'before inclusion means no receipt exists, so do not cite that hash ' +
      'as evidence');
  }
  report.nodeHash = nodeHash;
  if (String(nodeHash).toLowerCase() !== signed.hash.toLowerCase()) {
    report.warning = `the node returned ${nodeHash}, not the locally ` +
      `computed ${signed.hash}; trust the receipt, not this line`;
  }
  for (let attempt = 0; attempt < 30; attempt += 1) {
    const receipt = await rpc('eth_getTransactionReceipt', [nodeHash]);
    if (receipt) {
      report.receipt = {
        status: receipt.status,
        blockNumber: Number(BigInt(receipt.blockNumber)),
        gasUsed: Number(BigInt(receipt.gasUsed)),
        logs: (receipt.logs ?? []).length,
      };
      return report;
    }
    await new Promise((resolve) => { setTimeout(resolve, 2000); });
  }
  report.receipt = 'not seen within 60 seconds; check the explorer by hash';
  return report;
}

const isMain = process.argv[1]
  && import.meta.url === new URL(`file://${process.argv[1]}`).href;
if (isMain) {
  try {
    const opts = parseArgs(process.argv.slice(2));
    const report = await run(opts);
    process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
    if (!opts.broadcast) {
      process.stderr.write('Dry run: nothing was sent. Add --broadcast ' +
        'only when this report says what you mean.\n');
    }
  } catch (error) {
    process.stderr.write(`refused: ${redact(error?.message ?? error)}\n`);
    process.exit(1);
  }
}

export { WILLPAY_SELECTOR, WILLPAY_SIGNATURE };
