// QuotaGuard client for teams sponsoring gas on Pharos.
//
// One rule shapes this whole file: never reimplement the policy. Every
// verdict here comes from the deployed contract's own preview(), which
// shares a single decision function with willPay(), so a client built
// on this SDK cannot drift from the contract that will actually judge
// the sponsored transaction. What the SDK adds around that call is the
// work every integrating team otherwise rewrites badly: building the
// exact PaymentContext the node will build, turning reason codes into
// actions a user or operator can take, sizing budgets against a
// registry lock, metering QuotaReserved logs, planning configuration
// as unsigned transactions, and assembling the type 0x53 envelope
// fields and sender digest.
//
// Honest limits. This SDK holds no key and signs nothing. The digest
// it returns is the exact 32 bytes a sender signs offline; signing and
// broadcast belong to the sender's own tooling, because a browser
// wallet cannot sign a raw 0x53 digest through the standard provider
// API and no page or library should ask for a key to work around that.

import { Contract, Interface, concat, decodeBytes32String, encodeRlp, getAddress, hexlify, keccak256 } from "ethers";
import type { Provider } from "ethers";

export const ATLANTIC = {
  chainId: 688689,
  rpcUrl: "https://atlantic.dplabs-internal.com",
  explorer: "https://atlantic.pharosscan.xyz",
  sponsorRegistry: "0x6971878d08a820dcd2ac83a879752788ade4f6c5",
  // The contract this entry stands on, and the earlier policy kept as
  // predecessor and fallback. Both paused, both 0 locked at their
  // deployment read-backs; read the vault before promising anything.
  fairSharePolicy: "0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD",
  quotaPolicy: "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05",
  counter: "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d",
} as const;

const CONTEXT =
  "(uint256 chainId, address sender, uint64 nonce, uint64 gasLimit, uint256 maxFeePerGas, " +
  "uint256 effectivePriorityFeePerGas, (address to, uint256 value, bytes data)[] calls, bytes payerData)";

export const QUOTA_POLICY_ABI = [
  `function preview(${CONTEXT} ctx) view returns (bool allowed, bytes32 reason, uint256 upfrontCostWei, uint256 spentWei, uint256 remainingWei, uint256 transactions)`,
  "function usageOf(address sender) view returns (uint256 epoch, uint256 spentWei, uint256 remainingWei, uint256 transactions)",
  "function senderRules(address sender) view returns (bool allowed, uint256 budgetWei, uint256 maxTransactions)",
  "function allowedTarget(address target) view returns (bool)",
  "function allowedSelector(address target, bytes4 selector) view returns (bool)",
  "function vaultStatus() view returns (uint256 lockedWei, uint256 maxGasPriceWei, uint256 pendingExitWei, uint256 exitReadyBlock, uint256 withdrawDelayBlocks)",
  "function paused() view returns (bool)",
  "function currentEpoch() view returns (uint256)",
  "function maxGasLimitPerTx() view returns (uint256)",
  "function maxUpfrontCostPerTx() view returns (uint256)",
  "function owner() view returns (address)",
  "function setSenderRule(address sender, bool allowed, uint256 budgetWei, uint256 maxTransactions)",
  "function setTargetAllowed(address target, bool allowed)",
  "function setSelectorAllowed(address target, bytes4 selector, bool allowed)",
  "function setLimits(uint256 maxGasLimitPerTx, uint256 maxUpfrontCostPerTx)",
  "function advanceEpoch() returns (uint256)",
  "function setPaused(bool paused)",
  "event QuotaReserved(address indexed sender, address indexed target, bytes4 indexed selector, uint256 epoch, uint256 upfrontCostWei, uint256 spentWei, uint256 transactions)",
] as const;

export type ReasonCode =
  | "ALLOW" | "PAUSED" | "SENDER_MISMATCH" | "WRONG_CHAIN" | "NOT_SINGLE_CALL"
  | "NONZERO_VALUE" | "SENDER_NOT_ALLOWED" | "TARGET_NOT_ALLOWED" | "DATA_TOO_SHORT"
  | "SELECTOR_NOT_ALLOWED" | "GAS_LIMIT_ZERO" | "GAS_CAP_EXCEEDED" | "ZERO_MAX_FEE"
  | "COST_OVERFLOW" | "TX_COST_CAP_EXCEEDED" | "TX_COUNT_EXCEEDED" | "QUOTA_EXCEEDED";

/** What each verdict means and who can fix it. `retry` says whether the
 *  same call can succeed later without changing its shape. */
export const REASONS: Record<ReasonCode, { meaning: string; fix: string; retry: "now" | "next-epoch" | "after-config" | "never-this-shape" }> = {
  ALLOW: { meaning: "The policy would reserve the worst case and sponsor this call.", fix: "Sign the envelope before state moves; re-preview right before sending.", retry: "now" },
  PAUSED: { meaning: "The owner has the policy switched off.", fix: "Operator unpauses, normally only after the registry lock is confirmed.", retry: "after-config" },
  SENDER_MISMATCH: { meaning: "The context names a different sender than the caller.", fix: "Build the context from the real sender; identity is never taken from payerData.", retry: "never-this-shape" },
  WRONG_CHAIN: { meaning: "The context chain ID is not the one the policy was deployed for.", fix: "Point the client at the right network.", retry: "never-this-shape" },
  NOT_SINGLE_CALL: { meaning: "The envelope carries zero or several calls.", fix: "Sponsor one call per transaction, so the allowlist check is exact.", retry: "never-this-shape" },
  NONZERO_VALUE: { meaning: "The call moves native value.", fix: "Gas sponsorship pays fees, not transfers. Send value in a separate, self-paid transaction.", retry: "never-this-shape" },
  SENDER_NOT_ALLOWED: { meaning: "This sender has no rule.", fix: "Operator adds a sender rule with a budget and a count.", retry: "after-config" },
  TARGET_NOT_ALLOWED: { meaning: "The target contract is not listed.", fix: "Operator lists the target and each selector it may receive.", retry: "after-config" },
  DATA_TOO_SHORT: { meaning: "Calldata is shorter than a selector.", fix: "Encode a real function call.", retry: "never-this-shape" },
  SELECTOR_NOT_ALLOWED: { meaning: "That function is not listed for that target.", fix: "Operator lists the selector, or the app calls a listed function.", retry: "after-config" },
  GAS_LIMIT_ZERO: { meaning: "The gas limit is zero.", fix: "Estimate the call, then add room for the willPay frame.", retry: "never-this-shape" },
  GAS_CAP_EXCEEDED: { meaning: "The gas limit is above the per-transaction cap.", fix: "Lower the gas limit to the cap or split the work; the cap is inclusive.", retry: "never-this-shape" },
  ZERO_MAX_FEE: { meaning: "The fee ceiling is zero.", fix: "Quote a real maxFeePerGas; the reservation is gasLimit times this number.", retry: "never-this-shape" },
  COST_OVERFLOW: { meaning: "gasLimit times maxFeePerGas overflows 256 bits.", fix: "Quote sane fees. The contract answers instead of reverting.", retry: "never-this-shape" },
  TX_COST_CAP_EXCEEDED: { meaning: "The worst case is above the per-transaction fee cap.", fix: "Lower the gas limit or the fee ceiling until their product fits.", retry: "never-this-shape" },
  TX_COUNT_EXCEEDED: { meaning: "The sender used every transaction in this epoch.", fix: "Wait for the operator to advance the epoch, or ask for a larger count.", retry: "next-epoch" },
  QUOTA_EXCEEDED: { meaning: "The worst case does not fit the sender's remaining budget.", fix: "Shrink the envelope, wait for the next epoch, or ask for a larger budget. Remember the budget holds worst cases, not settled fees.", retry: "next-epoch" },
};

export interface SponsoredCall {
  sender: string;
  to: string;
  data: string;
  gasLimit: bigint;
  maxFeePerGas: bigint;
  /** Fetched from the chain when omitted. */
  nonce?: number;
  maxPriorityFeePerGas?: bigint;
  value?: bigint;
  payerData?: string;
}

export interface PaymentContext {
  chainId: number;
  sender: string;
  nonce: number;
  gasLimit: bigint;
  maxFeePerGas: bigint;
  effectivePriorityFeePerGas: bigint;
  calls: { to: string; value: bigint; data: string }[];
  payerData: string;
}

export interface Verdict {
  allowed: boolean;
  reason: ReasonCode;
  meaning: string;
  fix: string;
  retry: string;
  upfrontCostWei: bigint;
  spentWei: bigint;
  remainingWei: bigint;
  transactions: bigint;
  context: PaymentContext;
}

export interface PolicyState {
  paused: boolean;
  epoch: bigint;
  maxGasLimitPerTx: bigint;
  maxUpfrontCostPerTx: bigint;
  owner: string;
  vault: { lockedWei: bigint; maxGasPriceWei: bigint; pendingExitWei: bigint; exitReadyBlock: bigint; withdrawDelayBlocks: bigint };
}

export interface SenderStatus {
  sender: string;
  listed: boolean;
  budgetWei: bigint;
  maxTransactions: bigint;
  epoch: bigint;
  spentWei: bigint;
  remainingWei: bigint;
  transactions: bigint;
  /** Whole calls of `typicalUpfrontWei` still affordable, when asked. */
  callsLeftAt?: (typicalUpfrontWei: bigint) => bigint;
}

export interface UnsignedCall { to: string; data: string; describe: string }

export class QuotaGuardClient {
  readonly policy: string;
  readonly chainId: number;
  private readonly provider: Provider;
  private readonly contract: Contract;
  private readonly iface = new Interface(QUOTA_POLICY_ABI as unknown as string[]);

  constructor(provider: Provider, policy: string = ATLANTIC.quotaPolicy, chainId: number = ATLANTIC.chainId) {
    this.provider = provider;
    this.policy = getAddress(policy);
    this.chainId = chainId;
    this.contract = new Contract(this.policy, QUOTA_POLICY_ABI as unknown as string[], provider);
  }

  async state(): Promise<PolicyState> {
    const [paused, epoch, gasCap, feeCap, owner, vault] = await Promise.all([
      this.contract.paused(), this.contract.currentEpoch(), this.contract.maxGasLimitPerTx(),
      this.contract.maxUpfrontCostPerTx(), this.contract.owner(), this.contract.vaultStatus(),
    ]);
    return {
      paused, epoch, maxGasLimitPerTx: gasCap, maxUpfrontCostPerTx: feeCap, owner,
      vault: { lockedWei: vault[0], maxGasPriceWei: vault[1], pendingExitWei: vault[2], exitReadyBlock: vault[3], withdrawDelayBlocks: vault[4] },
    };
  }

  async senderStatus(sender: string): Promise<SenderStatus> {
    const who = getAddress(sender);
    const [rule, usage] = await Promise.all([this.contract.senderRules(who), this.contract.usageOf(who)]);
    const status: SenderStatus = {
      sender: who, listed: rule[0], budgetWei: rule[1], maxTransactions: rule[2],
      epoch: usage[0], spentWei: usage[1], remainingWei: usage[2], transactions: usage[3],
    };
    status.callsLeftAt = (typical: bigint) => {
      if (!status.listed || typical <= 0n) return 0n;
      const byMoney = status.remainingWei / typical;
      const byCount = status.maxTransactions > status.transactions ? status.maxTransactions - status.transactions : 0n;
      return byMoney < byCount ? byMoney : byCount;
    };
    return status;
  }

  /** The exact context the node builds from a signed 0x53 envelope. */
  async buildContext(call: SponsoredCall): Promise<PaymentContext> {
    const sender = getAddress(call.sender);
    return {
      chainId: this.chainId,
      sender,
      nonce: call.nonce ?? (await this.provider.getTransactionCount(sender, "latest")),
      gasLimit: call.gasLimit,
      maxFeePerGas: call.maxFeePerGas,
      effectivePriorityFeePerGas: call.maxPriorityFeePerGas ?? 0n,
      calls: [{ to: getAddress(call.to), value: call.value ?? 0n, data: call.data }],
      payerData: call.payerData ?? "0x",
    };
  }

  /** Ask the contract, never a local copy of its rules. preview must run
   *  with msg.sender equal to the context sender, so this is an explicit
   *  eth_call from the sender, not a plain view call. */
  async preview(call: SponsoredCall): Promise<Verdict> {
    const context = await this.buildContext(call);
    const raw = await this.provider.call({
      from: context.sender, to: this.policy,
      data: this.iface.encodeFunctionData("preview", [context]),
    });
    const r = this.iface.decodeFunctionResult("preview", raw);
    const reason = decodeBytes32String(r[1]) as ReasonCode;
    const info = REASONS[reason] ?? { meaning: "Unrecognised reason code.", fix: "Read the policy source.", retry: "after-config" };
    return {
      allowed: r[0], reason, meaning: info.meaning, fix: info.fix, retry: info.retry,
      upfrontCostWei: r[2], spentWei: r[3], remainingWei: r[4], transactions: r[5], context,
    };
  }

  /** Preview, and only on ALLOW hand back the envelope to sign. A decline
   *  throws with the reason and the fix, so an app cannot accidentally
   *  build a transaction the sponsor already refused. Re-run this right
   *  before signing: the decision is deterministic for a given state,
   *  but the state can move. */
  async prepareSponsored(call: SponsoredCall): Promise<{ verdict: Verdict; envelope: SponsoredEnvelope; digest: string }> {
    const verdict = await this.preview(call);
    if (!verdict.allowed) {
      throw new Error(`QuotaGuard declined: ${verdict.reason}. ${verdict.meaning} ${verdict.fix}`);
    }
    const envelope: SponsoredEnvelope = {
      chainId: this.chainId,
      nonce: verdict.context.nonce,
      maxPriorityFeePerGas: verdict.context.effectivePriorityFeePerGas,
      maxFeePerGas: verdict.context.maxFeePerGas,
      gasLimit: verdict.context.gasLimit,
      to: verdict.context.calls[0].to,
      value: verdict.context.calls[0].value,
      data: verdict.context.calls[0].data,
      payer: this.policy,
      payerData: verdict.context.payerData,
    };
    return { verdict, envelope, digest: senderDigest(envelope) };
  }

  /** Metering from the contract's own logs: every approval, what it
   *  reserved, and the sender totals the contract recorded at that
   *  moment. Reservations are worst cases; settled fees live in the
   *  receipts, and this function does not pretend otherwise. */
  async reservations(fromBlock: number, toBlock: number | "latest" = "latest", sender?: string) {
    const filter = this.contract.filters.QuotaReserved(sender ? getAddress(sender) : null);
    const logs = await this.contract.queryFilter(filter, fromBlock, toBlock);
    return logs.map((log) => {
      const a = (log as unknown as { args: unknown[] }).args;
      return {
        sender: a[0] as string, target: a[1] as string, selector: a[2] as string,
        epoch: a[3] as bigint, upfrontCostWei: a[4] as bigint, spentWei: a[5] as bigint,
        transactions: a[6] as bigint, blockNumber: log.blockNumber, transactionHash: log.transactionHash,
      };
    });
  }

  /** Configuration as unsigned transactions, in safe order, for the
   *  operator's own signer. Targets and selectors first, sender rules
   *  next, the pause switch never touched here: unpausing belongs after
   *  the registry lock is read back, as its own deliberate step. */
  planConfiguration(plan: {
    targets?: { target: string; selectors: string[] }[];
    senders?: { sender: string; budgetWei: bigint; maxTransactions: bigint }[];
    limits?: { maxGasLimitPerTx: bigint; maxUpfrontCostPerTx: bigint };
  }): UnsignedCall[] {
    const out: UnsignedCall[] = [];
    const push = (fn: string, args: unknown[], describe: string) =>
      out.push({ to: this.policy, data: this.iface.encodeFunctionData(fn, args), describe });
    if (plan.limits) push("setLimits", [plan.limits.maxGasLimitPerTx, plan.limits.maxUpfrontCostPerTx],
      `caps: ${plan.limits.maxGasLimitPerTx} gas, ${plan.limits.maxUpfrontCostPerTx} wei worst case`);
    for (const t of plan.targets ?? []) {
      push("setTargetAllowed", [getAddress(t.target), true], `list target ${getAddress(t.target)}`);
      for (const s of t.selectors) {
        if (!/^0x[0-9a-fA-F]{8}$/.test(s)) throw new Error(`Selector must be 4 bytes of hex: ${s}`);
        push("setSelectorAllowed", [getAddress(t.target), s, true], `list selector ${s} on ${getAddress(t.target)}`);
      }
    }
    for (const s of plan.senders ?? []) {
      if (s.budgetWei <= 0n || s.maxTransactions <= 0n) throw new Error(`Sender ${s.sender} needs a positive budget and count`);
      push("setSenderRule", [getAddress(s.sender), true, s.budgetWei, s.maxTransactions],
        `rule ${getAddress(s.sender)}: ${s.budgetWei} wei, ${s.maxTransactions} transactions per epoch`);
    }
    return out;
  }

  advanceEpochCall(): UnsignedCall {
    return { to: this.policy, data: this.iface.encodeFunctionData("advanceEpoch", []), describe: "start a fresh allowance epoch for every sender" };
  }
}

export interface SponsoredEnvelope {
  chainId: number;
  nonce: number;
  maxPriorityFeePerGas: bigint;
  maxFeePerGas: bigint;
  gasLimit: bigint;
  to: string;
  value: bigint;
  data: string;
  payer: string;
  payerData: string;
}

function rlpUint(value: bigint | number): string {
  const n = BigInt(value);
  if (n < 0n) throw new Error(`Negative value cannot be RLP-encoded: ${value}`);
  if (n === 0n) return "0x";
  const hex = n.toString(16);
  return "0x" + (hex.length % 2 ? "0" + hex : hex);
}

/** The type 0x53 sender digest: keccak256(0x53 || rlp([chainId, nonce,
 *  tip, maxFee, gasLimit, to, value, data, accessList, payer,
 *  payerData])). Field order and canonical integer encoding match the
 *  Pharos starter kit encoder, and the test suite pins this function to
 *  vectors produced by that encoder. Access lists are empty here: the
 *  policy decision never reads one. */
export function senderDigest(tx: SponsoredEnvelope): string {
  const payload = encodeRlp([
    rlpUint(tx.chainId), rlpUint(tx.nonce), rlpUint(tx.maxPriorityFeePerGas),
    rlpUint(tx.maxFeePerGas), rlpUint(tx.gasLimit), getAddress(tx.to).toLowerCase(),
    rlpUint(tx.value), hexlify(tx.data), [], getAddress(tx.payer).toLowerCase(), hexlify(tx.payerData),
  ]);
  return keccak256(concat([new Uint8Array([0x53]), payload]));
}

/** Size sender budgets against a registry lock before anyone signs
 *  anything. There is no aggregate cap in the contract, on purpose and
 *  stated in docs/QUOTA_RULES.md, so this is where that trust assumption
 *  becomes arithmetic: the sum of one epoch's budgets is the most the
 *  policy can reserve before the operator must act, and it should sit
 *  inside the lock with headroom the operator chooses knowingly. */
export function planBudgets(input: {
  lockedWei: bigint;
  senders: { sender: string; budgetWei: bigint; maxTransactions: bigint }[];
  typicalUpfrontWei: bigint;
  maxUpfrontCostPerTx: bigint;
}): {
  epochExposureWei: bigint;
  fitsLock: boolean;
  headroomWei: bigint;
  warnings: string[];
  perSender: { sender: string; typicalCallsByMoney: bigint; typicalCallsByCount: bigint; bindingLimit: "money" | "count" }[];
} {
  const warnings: string[] = [];
  let exposure = 0n;
  const perSender = input.senders.map((s) => {
    exposure += s.budgetWei;
    if (s.budgetWei < input.typicalUpfrontWei) {
      warnings.push(`${s.sender}: budget cannot afford even one typical call; budgets hold worst cases, not settled fees.`);
    }
    if (input.maxUpfrontCostPerTx > s.budgetWei) {
      warnings.push(`${s.sender}: the per-transaction cap is larger than the whole epoch budget, so one envelope can drain the epoch.`);
    }
    const byMoney = input.typicalUpfrontWei > 0n ? s.budgetWei / input.typicalUpfrontWei : 0n;
    return {
      sender: getAddress(s.sender), typicalCallsByMoney: byMoney, typicalCallsByCount: s.maxTransactions,
      bindingLimit: (byMoney < s.maxTransactions ? "money" : "count") as "money" | "count",
    };
  });
  if (exposure > input.lockedWei) {
    warnings.push("One epoch of budgets exceeds the registry lock. The contract has no aggregate cap, so later senders in a busy epoch meet an empty lock at the registry, not a reason code here.");
  }
  return {
    epochExposureWei: exposure, fitsLock: exposure <= input.lockedWei,
    headroomWei: input.lockedWei > exposure ? input.lockedWei - exposure : 0n,
    warnings, perSender,
  };
}
