// QuotaGuard configuration. No private keys here, ever.
//
// Defaults point at the earlier QuotaPolicy recorded in
// deployments/atlantic-2026-12-11.json, because this guard reads allowlist
// rules. FairShare, the contract the entry stands on, is at
// 0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD and is read by
// scripts/verify-claims.py, scripts/preview-fairshare-live.py, the SDK
// client, and app/fairshare.html. Every value can be overridden
// from the environment (12-factor config), which is what
// scripts/local-verify.sh uses to point the guard at a local Anvil
// deployment without editing this file:
//
//   PHAROS_RPC_URL, QUOTA_POLICY_ADDRESS, COUNTER_ADDRESS,
//   SPONSOR_REGISTRY_ADDRESS
const ZERO = "0x0000000000000000000000000000000000000000";

const envAddress = (name, fallback) => {
  const value = process.env[name];
  return value && value !== "" ? value : fallback;
};

export const config = {
  chainId: 688689,
  rpcUrl: process.env.PHAROS_RPC_URL || "https://atlantic.dplabs-internal.com",
  explorer: "https://atlantic.pharosscan.xyz",
  // Live on Atlantic Testnet (see deployments/atlantic-2026-12-11.json):
  //   QuotaPolicy     0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05
  //   Counter         0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d
  //   SponsorRegistry 0x6971878d08a820dcd2ac83a879752788ade4f6c5
  // FairShare was funded with 45 PROS at a 2 gwei cap, is unpaused, and
  // stands at 44.994981624 PROS locked: 44.999204033 after its
  // fifteen-step evidence run (epoch 2, Counter 7, then 8 after the
  // TargetedSponsor allowlist proof in evidence/targeted-sponsor.json),
  // and the forty-six-step campaign 1 draw by five disclosed team test
  // wallets ended enrolled 5 of 100 in epoch 1 with Counter 49
  // (evidence/campaign1-draw.json), and one independent outside tester, Maskur,
  // then drew on campaign 1 from a wallet of his own, Counter 50,
  // enrolled 6 of 100, sender delta exactly 0
  // (evidence/outside-user.json).
  // The earlier QuotaPolicy this guard reads
  // stays paused with 0 locked, so a
  // live check against it answers PAUSED.
  // That is the contract telling the truth, not a guard error.
  quotaPolicyAddress: envAddress(
    "QUOTA_POLICY_ADDRESS",
    "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05"
  ),
  counterAddress: envAddress(
    "COUNTER_ADDRESS",
    "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d"
  ),
  sponsorRegistryAddress: envAddress(
    "SPONSOR_REGISTRY_ADDRESS",
    "0x6971878d08a820dcd2ac83a879752788ade4f6c5"
  ),
};

export const ZERO_ADDRESS = ZERO;

// Only the addresses the calling command actually needs are required.
export function assertConfigured(required = null) {
  const keys = required ?? Object.keys(config).filter((key) => key.endsWith("Address"));
  const missing = keys.filter((key) => config[key] === ZERO);
  if (missing.length > 0) {
    throw new Error(
      `Not configured: these addresses are still zero: ${missing.join(", ")}. ` +
        `Run the deploy script first (see repo README), or export the ` +
        `matching env vars (QUOTA_POLICY_ADDRESS, COUNTER_ADDRESS, ` +
        `SPONSOR_REGISTRY_ADDRESS).`
    );
  }
}

// The slice of the QuotaPolicy ABI the guard reads. preview() shares one
// decision function with willPay(), so the guard can never disagree with
// the contract that will actually judge the sponsored transaction.
export const POLICY_ABI = [
  "function preview((uint256 chainId, address sender, uint64 nonce, uint64 gasLimit, uint256 maxFeePerGas, uint256 effectivePriorityFeePerGas, (address to, uint256 value, bytes data)[] calls, bytes payerData) ctx) view returns (bool allowed, bytes32 reason, uint256 upfrontCostWei, uint256 spentWei, uint256 remainingWei, uint256 transactions)",
  "function usageOf(address sender) view returns (uint256 epoch, uint256 spentWei, uint256 remainingWei, uint256 transactions)",
  "function senderRules(address sender) view returns (bool allowed, uint256 budgetWei, uint256 maxTransactions)",
  "function vaultStatus() view returns (uint256 lockedWei, uint256 maxGasPriceWei, uint256 pendingExitWei, uint256 exitReadyBlock, uint256 withdrawDelayBlocks)",
  "function paused() view returns (bool)",
  "function currentEpoch() view returns (uint256)",
  "function maxGasLimitPerTx() view returns (uint256)",
  "function maxUpfrontCostPerTx() view returns (uint256)",
];
