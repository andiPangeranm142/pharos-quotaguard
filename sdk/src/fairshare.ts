// FairShare client: starvation-proof campaign gas budgets on Pharos.
//
// The contract decides; this file does the work around the decision that
// every campaign backend otherwise rewrites badly. It sizes a campaign
// from the numbers a team actually knows (users, actions each, what one
// action reserves), prices the SponsorRegistry water level for a chosen
// gas-price cap so the lock is a decision instead of a surprise, issues
// the standing budget voucher a backend signs once per user per epoch,
// and reads verdicts from the contract's own preview(), which shares one
// decision function with willPay().
//
// Keys stay where they belong. issueVoucher takes the team's own signer
// object and asks it for one EIP-712 signature; this library never sees,
// stores, or asks for a private key.

import { AbiCoder, Contract, Signature, decodeBytes32String, getAddress } from "ethers";
import type { Provider, Signer, TypedDataDomain } from "ethers";
import { ATLANTIC } from "./quotaguard.js";
import type { PaymentContext } from "./quotaguard.js";

const CONTEXT =
  "(uint256 chainId, address sender, uint64 nonce, uint64 gasLimit, uint256 maxFeePerGas, " +
  "uint256 effectivePriorityFeePerGas, (address to, uint256 value, bytes data)[] calls, bytes payerData)";

export const FAIR_SHARE_ABI = [
  `function preview(${CONTEXT} ctx) view returns (bool allowed, bytes32 reason, uint256 upfrontCostWei, uint256 fromFloorWei, uint256 fromSurplusWei, uint256 floorRemainingWei, uint256 surplusSenderRemainingWei, uint256 surplusBucketRemainingWei, uint256 transactions, bool enrolled)`,
  `function willPay(${CONTEXT} ctx) returns (bool)`,
  "function campaigns(uint256 campaignId) view returns (address signer, bool active, uint256 epoch, uint256 generation, uint256 floorWei, uint256 surplusPerBucketWei, uint256 surplusPerSenderWei, uint256 maxSenders, uint256 enrolled, uint256 maxTransactionsPerSender, uint256 bucketCount)",
  "function campaignCount() view returns (uint256)",
  "function campaignCommitment(uint256 campaignId) view returns (uint256 guaranteedWei, uint256 surplusWei, uint256 totalWei)",
  "function usageOf(uint256 campaignId, address sender) view returns (uint256 epoch, bool enrolled, uint256 floorSpentWei, uint256 floorRemainingWei, uint256 surplusSpentWei, uint256 transactions, uint256 bucket, uint256 surplusBucketRemainingWei)",
  "function bucketOf(uint256 campaignId, address sender) view returns (uint256)",
  "function voucherDigest(uint256 campaignId, address sender, address target, bytes4 selector, uint256 epoch, uint256 generation, uint256 voucherId, uint256 maxGasLimit, uint256 maxFeePerGas) view returns (bytes32)",
  "function domainSeparator() view returns (bytes32)",
  "function paused() view returns (bool)",
  "function vaultStatus() view returns (uint256 lockedWei, uint256 maxGasPriceWei, uint256 pendingExitWei, uint256 exitReadyBlock, uint256 withdrawDelayBlocks)",
  "function createCampaign(address signer, uint256 floorWei, uint256 surplusPerBucketWei, uint256 surplusPerSenderWei, uint256 maxSenders, uint256 maxTransactionsPerSender, uint256 bucketCount) returns (uint256)",
  "function advanceCampaignEpoch(uint256 campaignId) returns (uint256)",
  "function bumpCampaignGeneration(uint256 campaignId) returns (uint256)",
  "function revokeVoucher(uint256 campaignId, address sender, uint256 voucherId)",
  "event BudgetReserved(uint256 indexed campaignId, address indexed sender, address indexed target, bytes4 selector, uint256 epoch, uint256 upfrontCostWei, uint256 fromFloorWei, uint256 fromSurplusWei, uint256 transactions)",
  "event SenderEnrolled(uint256 indexed campaignId, address indexed sender, uint256 epoch, uint256 enrolled)",
] as const;

export const MAX_BUCKETS = 64n;

export type FairShareReason =
  | "ALLOW" | "PAUSED" | "SENDER_MISMATCH" | "WRONG_CHAIN" | "NOT_SINGLE_CALL"
  | "NONZERO_VALUE" | "DATA_TOO_SHORT" | "VOUCHER_MALFORMED" | "CAMPAIGN_UNKNOWN"
  | "CAMPAIGN_INACTIVE" | "VOUCHER_SENDER_MISMATCH" | "VOUCHER_TARGET_MISMATCH"
  | "VOUCHER_SELECTOR_MISMATCH" | "VOUCHER_EPOCH_STALE" | "VOUCHER_GENERATION_STALE"
  | "VOUCHER_REVOKED" | "VOUCHER_SIGNATURE_INVALID" | "CAMPAIGN_FULL"
  | "GAS_LIMIT_ZERO" | "GAS_CAP_EXCEEDED" | "VOUCHER_GAS_CEILING" | "ZERO_MAX_FEE"
  | "VOUCHER_FEE_CEILING" | "COST_OVERFLOW" | "TX_COST_CAP_EXCEEDED"
  | "TX_COUNT_EXCEEDED" | "SURPLUS_SENDER_CAP" | "SURPLUS_BUCKET_EMPTY";

/** What the user or the backend should do about each verdict. The split
 *  that matters in a campaign is who can act: shrink the call, ask the
 *  backend for a fresh voucher, or wait for the next epoch. */
export const FAIR_SHARE_FIXES: Record<FairShareReason, string> = {
  ALLOW: "Send it. The floor and surplus split in the verdict is what will be reserved.",
  PAUSED: "The operator has sponsorship switched off.",
  SENDER_MISMATCH: "Build the context from the real sender.",
  WRONG_CHAIN: "Point the client at Pharos Atlantic.",
  NOT_SINGLE_CALL: "Sponsor one call per transaction.",
  NONZERO_VALUE: "Gas sponsorship pays fees, not transfers.",
  DATA_TOO_SHORT: "Encode a real function call.",
  VOUCHER_MALFORMED: "payerData must be the 384 bytes issueVoucher returns.",
  CAMPAIGN_UNKNOWN: "That campaign id does not exist on this policy.",
  CAMPAIGN_INACTIVE: "The operator switched this campaign off; other campaigns are untouched.",
  VOUCHER_SENDER_MISMATCH: "Vouchers are personal. Ask the backend for your own.",
  VOUCHER_TARGET_MISMATCH: "This voucher sponsors one contract. Ask for a voucher for the other.",
  VOUCHER_SELECTOR_MISMATCH: "This voucher sponsors one function. Ask for a voucher for the other.",
  VOUCHER_EPOCH_STALE: "A new epoch began and every floor refilled. Fetch a fresh voucher.",
  VOUCHER_GENERATION_STALE: "The campaign revoked every voucher at once. Fetch a fresh one if you are still in.",
  VOUCHER_REVOKED: "This voucher was revoked. The backend can reissue under a new id; spent budget stays spent.",
  VOUCHER_SIGNATURE_INVALID: "The voucher was not signed by the campaign backend, or was edited after signing.",
  CAMPAIGN_FULL: "Every guaranteed floor in this epoch is taken. The enrolled keep theirs; try the next epoch.",
  GAS_LIMIT_ZERO: "Estimate the call and quote a real gas limit.",
  GAS_CAP_EXCEEDED: "Lower the gas limit to the policy cap; the cap is inclusive.",
  VOUCHER_GAS_CEILING: "Lower the gas limit to what your voucher allows, or ask for a larger ceiling.",
  ZERO_MAX_FEE: "Quote a real maxFeePerGas.",
  VOUCHER_FEE_CEILING: "Lower maxFeePerGas to your voucher ceiling. On Atlantic the base fee sits far below eth_gasPrice, so quoting the base fee plus headroom also stretches the floor.",
  COST_OVERFLOW: "Quote sane fees.",
  TX_COST_CAP_EXCEEDED: "Lower gas limit or fee until their product fits the per-transaction cap.",
  TX_COUNT_EXCEEDED: "Every transaction in this epoch is used. Wait for the next epoch.",
  SURPLUS_SENDER_CAP: "Your floor is spent and so is your personal share of the surplus. Shrink the call or wait for the next epoch.",
  SURPLUS_BUCKET_EMPTY: "Your floor is spent and your surplus bucket is empty this epoch. The guarantee did its job; the shared part is simply gone.",
};

export interface BudgetVoucher {
  campaignId: bigint;
  sender: string;
  target: string;
  selector: string;
  epoch: bigint;
  generation: bigint;
  voucherId: bigint;
  maxGasLimit: bigint;
  maxFeePerGas: bigint;
}

export const VOUCHER_TYPES = {
  BudgetVoucher: [
    { name: "campaignId", type: "uint256" },
    { name: "sender", type: "address" },
    { name: "target", type: "address" },
    { name: "selector", type: "bytes4" },
    { name: "epoch", type: "uint256" },
    { name: "generation", type: "uint256" },
    { name: "voucherId", type: "uint256" },
    { name: "maxGasLimit", type: "uint256" },
    { name: "maxFeePerGas", type: "uint256" },
  ],
} as const;

export function fairShareDomain(policyAddress: string, chainId: number = ATLANTIC.chainId): TypedDataDomain {
  return {
    name: "QuotaGuard FairShare",
    version: "fairshare",
    chainId,
    verifyingContract: getAddress(policyAddress),
  };
}

/** The 384 bytes that go in payerData: nine voucher words, then r, s, v. */
export function encodePayerData(voucher: BudgetVoucher, signature: string): string {
  const sig = Signature.from(signature);
  return AbiCoder.defaultAbiCoder().encode(
    ["uint256", "address", "address", "bytes4", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"],
    [
      voucher.campaignId, getAddress(voucher.sender), getAddress(voucher.target), voucher.selector,
      voucher.epoch, voucher.generation, voucher.voucherId, voucher.maxGasLimit, voucher.maxFeePerGas,
      BigInt(sig.r), BigInt(sig.s), BigInt(sig.v),
    ]
  );
}

/** One backend signature, valid for the whole campaign epoch. The signer
 *  is the team's own object: a server wallet, a KMS-backed signer, or a
 *  local test account. Nothing here touches a key. */
export async function issueVoucher(
  backend: Signer,
  policyAddress: string,
  voucher: BudgetVoucher,
  chainId: number = ATLANTIC.chainId
): Promise<{ voucher: BudgetVoucher; signature: string; payerData: string }> {
  const signature = await backend.signTypedData(fairShareDomain(policyAddress, chainId), VOUCHER_TYPES as any, {
    ...voucher,
    sender: getAddress(voucher.sender),
    target: getAddress(voucher.target),
  });
  return { voucher, signature, payerData: encodePayerData(voucher, signature) };
}

// ---------------------------------------------------------------------
// Sizing: the campaign, and the lock it needs
// ---------------------------------------------------------------------

/** SponsorRegistry admission, in the open. The water level a sponsor must
 *  stay above scales with the gas-price cap it chooses: the kit rule is
 *  maximum transactions per block times maximum gas per transaction
 *  times the cap, a product of twenty billion gas on the published
 *  figures (the exact pair behind it is an inference, labelled as one
 *  in docs/CAP_AND_WATER_LEVEL.md), which is 20 PROS per gwei of cap. That is why the cap is the most expensive
 *  number in a deployment: at 20 gwei the level is about 400 PROS, at
 *  2 gwei it is 40, and a sponsor on Atlantic has been observed live at
 *  a 1 gwei cap with just over 20 PROS locked. Choose the cap from the
 *  base fee you must survive, not from habit. */
export function waterLevelWei(maxGasPriceWei: bigint): bigint {
  return 1_000n * 20_000_000n * maxGasPriceWei;
}

export interface CampaignPlanInput {
  /** Users who must each get a guaranteed floor. */
  users: bigint;
  /** Actions every enrolled user is guaranteed, worst case. */
  guaranteedActionsEach: bigint;
  /** Extra actions one busy user may draw from the shared surplus. */
  surplusActionsEach: bigint;
  /** Shared actions in total, across everybody. This is the scarce
   *  number a real campaign budgets: enough for the users who show up,
   *  nowhere near enough for everybody at once, which is exactly why
   *  the floor has to be a separate promise. */
  surplusActionsTotal: bigint;
  /** Worst-case reservation of one action: gasLimit times maxFeePerGas.
   *  Budgets hold worst cases, not settled fees, so quote the envelope
   *  users will really sign. */
  upfrontPerActionWei: bigint;
  maxTransactionsPerSender: bigint;
}

export interface CampaignPlan {
  floorWei: bigint;
  surplusPerBucketWei: bigint;
  surplusPerSenderWei: bigint;
  maxSenders: bigint;
  maxTransactionsPerSender: bigint;
  bucketCount: bigint;
  guaranteedWei: bigint;
  surplusWei: bigint;
  totalCommitmentWei: bigint;
  /** createCampaign arguments, in order, minus the signer. */
  describe: string;
}

/** Turns campaign intent into contract numbers that satisfy the fairness
 *  inequality by construction: the bucket count shrinks before the
 *  budget grows, because the contract refuses any campaign where one
 *  sender could take more than half a bucket. */
export function planCampaign(input: CampaignPlanInput): CampaignPlan {
  const { users, guaranteedActionsEach, surplusActionsEach, surplusActionsTotal, upfrontPerActionWei } = input;
  if (users <= 0n || guaranteedActionsEach <= 0n || upfrontPerActionWei <= 0n) {
    throw new Error("A campaign needs users, guaranteed actions, and a real per-action reservation.");
  }
  const floorWei = guaranteedActionsEach * upfrontPerActionWei;
  const surplusPerSenderWei = surplusActionsEach * upfrontPerActionWei;
  // Buckets keep senders parallel; they must not multiply a small budget
  // on paper. One bucket per eight users, at least one, at most the
  // contract maximum, and never so many that the fairness inequality
  // would inflate the surplus past what was budgeted.
  let bucketCount = (users + 7n) / 8n;
  if (bucketCount > MAX_BUCKETS) bucketCount = MAX_BUCKETS;
  while (bucketCount > 1n && surplusActionsTotal / bucketCount < surplusActionsEach * 2n) bucketCount--;
  const bucketActions = bucketCount === 0n ? 0n : (surplusActionsTotal + bucketCount - 1n) / bucketCount;
  const surplusPerBucketWei = bucketActions * upfrontPerActionWei;
  const guaranteedWei = floorWei * users;
  const surplusWei = surplusPerBucketWei * bucketCount;
  return {
    floorWei,
    surplusPerBucketWei,
    surplusPerSenderWei,
    maxSenders: users,
    maxTransactionsPerSender: input.maxTransactionsPerSender,
    bucketCount,
    guaranteedWei,
    surplusWei,
    totalCommitmentWei: guaranteedWei + surplusWei,
    describe:
      `${users} users guaranteed ${guaranteedActionsEach} actions each, ` +
      `${bucketActions * bucketCount} shared actions over ${bucketCount} bucket(s) for whoever shows up; ` +
      `the most one epoch can reserve is ${guaranteedWei + surplusWei} wei.`,
  };
}

/** The lock a deployment should ask for: the water level for its cap,
 *  plus the fees it will actually settle while staying above that level.
 *  Settled fees are small next to the level on Atlantic, which is the
 *  whole argument for a low cap. */
export function planLock(input: {
  maxGasPriceWei: bigint;
  expectedTransactions: bigint;
  settledFeePerTransactionWei: bigint;
}): { waterLevelWei: bigint; bufferWei: bigint; lockWei: bigint } {
  const level = waterLevelWei(input.maxGasPriceWei);
  const settled = input.expectedTransactions * input.settledFeePerTransactionWei;
  // Never thinner than the margin the organizers used themselves: their
  // own sponsor sits at about 410 PROS against a 400 PROS level.
  const floor = level / 40n;
  const bufferWei = settled > floor ? settled : floor;
  return { waterLevelWei: level, bufferWei, lockWei: level + bufferWei };
}

// ---------------------------------------------------------------------
// Reading the contract
// ---------------------------------------------------------------------

export interface FairShareVerdict {
  allowed: boolean;
  reason: FairShareReason;
  fix: string;
  upfrontCostWei: bigint;
  fromFloorWei: bigint;
  fromSurplusWei: bigint;
  floorRemainingWei: bigint;
  surplusSenderRemainingWei: bigint;
  surplusBucketRemainingWei: bigint;
  transactions: bigint;
  enrolled: boolean;
  context: PaymentContext;
}

/** The deployed FairSharePolicy on Atlantic, funded with 45 PROS locked
 *  at a 2 gwei cap, two campaigns configured, fifteen evidence steps
 *  verified. Pass your own address for a deployment of your own; nothing
 *  else changes. */
export const ATLANTIC_FAIR_SHARE = ATLANTIC.fairSharePolicy;

export class FairShareClient {
  readonly contract: Contract;

  constructor(
    readonly address: string,
    readonly provider: Provider,
    readonly chainId: number = ATLANTIC.chainId
  ) {
    this.contract = new Contract(address, FAIR_SHARE_ABI as any, provider);
  }

  async campaign(campaignId: bigint) {
    const c = await this.contract.campaigns(campaignId);
    const [guaranteedWei, surplusWei, totalWei] = await this.contract.campaignCommitment(campaignId);
    return {
      signer: c[0] as string, active: c[1] as boolean, epoch: c[2] as bigint, generation: c[3] as bigint,
      floorWei: c[4] as bigint, surplusPerBucketWei: c[5] as bigint, surplusPerSenderWei: c[6] as bigint,
      maxSenders: c[7] as bigint, enrolled: c[8] as bigint, maxTransactionsPerSender: c[9] as bigint, bucketCount: c[10] as bigint,
      guaranteedWei: guaranteedWei as bigint, surplusWei: surplusWei as bigint, totalCommitmentWei: totalWei as bigint,
    };
  }

  async standing(campaignId: bigint, sender: string) {
    const u = await this.contract.usageOf(campaignId, sender);
    return {
      epoch: u[0] as bigint, enrolled: u[1] as boolean, floorSpentWei: u[2] as bigint,
      floorRemainingWei: u[3] as bigint, surplusSpentWei: u[4] as bigint, transactions: u[5] as bigint,
      bucket: u[6] as bigint, surplusBucketRemainingWei: u[7] as bigint,
    };
  }

  /** The contract's own verdict, asked from the real sender, exactly as
   *  the node will ask it inside the sponsored frame. */
  async preview(call: {
    sender: string; to: string; data: string; gasLimit: bigint; maxFeePerGas: bigint;
    payerData: string; nonce?: number; value?: bigint;
  }): Promise<FairShareVerdict> {
    const context: PaymentContext = {
      chainId: this.chainId,
      sender: getAddress(call.sender),
      nonce: call.nonce ?? (await this.provider.getTransactionCount(call.sender)),
      gasLimit: call.gasLimit,
      maxFeePerGas: call.maxFeePerGas,
      effectivePriorityFeePerGas: 0n,
      calls: [{ to: getAddress(call.to), value: call.value ?? 0n, data: call.data }],
      payerData: call.payerData,
    };
    const r = await this.contract.preview.staticCall(context, { from: context.sender });
    const reason = decodeBytes32String(r[1]) as FairShareReason;
    return {
      allowed: r[0], reason, fix: FAIR_SHARE_FIXES[reason] ?? "Ask the contract; it knows.",
      upfrontCostWei: r[2], fromFloorWei: r[3], fromSurplusWei: r[4], floorRemainingWei: r[5],
      surplusSenderRemainingWei: r[6], surplusBucketRemainingWei: r[7], transactions: r[8],
      enrolled: r[9], context,
    };
  }
}
