// QuotaGuard configuration. No private keys here — ever.
// Fill in the contract addresses after `forge script script/Deploy.s.sol`.
// Until then every address is the zero address and `check` refuses to run.
//
// Every value can be overridden from the environment (12-factor config),
// which is what `scripts/local-verify.sh` uses to point the guard at a
// local Anvil deployment without editing this file:
//
//   PHAROS_RPC_URL, QUOTA_POLICY_ADDRESS, SPONSOR_POOL_ADDRESS,
//   COUNTER_ADDRESS, SPONSOR_CONTRACT_ADDRESS
const ZERO = "0x0000000000000000000000000000000000000000";

const envAddress = (name, fallback) => {
  const value = process.env[name];
  return value && value !== "" ? value : fallback;
};

export const config = {
  chainId: 688689,
  rpcUrl: process.env.PHAROS_RPC_URL || "https://atlantic.dplabs-internal.com",
  explorer: "https://atlantic.pharosscan.xyz",
  // Deployed on Atlantic Testnet 2026-12-09 (see deployments/atlantic-2026-12-09.json):
  //   QuotaPolicy 0x6a68c7d7441560a8873216a9ed8054ce73cdfa7c (deployer A)
  //   SponsorPool 0x4b3e4f39a2b24a7564e2fbede07ebcc99eeefbd8 (deployer C, funded 0.005 PHRS)
  //   Counter     0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d (deployer C)
  //   ChallengeSponsor 0xfa219F1493D5ee63cEbC266327E40F0A299D431B (organizer)
  quotaPolicyAddress: envAddress(
    "QUOTA_POLICY_ADDRESS",
    "0x6a68c7d7441560a8873216a9ed8054ce73cdfa7c"
  ),
  sponsorPoolAddress: envAddress(
    "SPONSOR_POOL_ADDRESS",
    "0x4b3e4f39a2b24a7564e2fbede07ebcc99eeefbd8"
  ),
  counterAddress: envAddress(
    "COUNTER_ADDRESS",
    "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d"
  ),
  sponsorContractAddress: envAddress(
    "SPONSOR_CONTRACT_ADDRESS",
    "0xfa219F1493D5ee63cEbC266327E40F0A299D431B"
  ),
};

export const ZERO_ADDRESS = ZERO;

// Only the addresses the calling command actually needs are required.
// The sponsor contract address is a Quickstart TODO and is NOT needed by
// `check` or `monitor`, so it must never block them.
export function assertConfigured(required = null) {
  const keys = required ?? Object.keys(config).filter((key) => key.endsWith("Address"));
  const missing = keys.filter((key) => config[key] === ZERO);
  if (missing.length > 0) {
    throw new Error(
      `Not deployed yet — these addresses are still zero: ${missing.join(", ")}. ` +
        `Run the deploy script first (see repo README), or export the ` +
        `matching env vars (QUOTA_POLICY_ADDRESS, SPONSOR_POOL_ADDRESS, ` +
        `COUNTER_ADDRESS, SPONSOR_CONTRACT_ADDRESS).`
    );
  }
}
