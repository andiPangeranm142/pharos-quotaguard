// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {SponsorPool} from "../src/SponsorPool.sol";
import {Counter} from "../src/Counter.sol";

/// @notice Deploy QuotaPolicy, SponsorPool and Counter to Atlantic Testnet.
/// @dev Run only after the address pack arrives and the adapter is aligned.
///      Reads the deployer key from the environment (DEPLOYER_PRIVATE_KEY);
///      never hard-code a key. Does NOT fund the pool — funding is a
///      separate, explicit step (see SponsorPool.fund).
///
///      Every quota parameter is configurable from the environment so a
///      developer reusing QuotaGuard tunes one place, not the code. See
///      docs/QUOTA_RULES.md for what each parameter means and why its
///      default was chosen. Defaults below are the challenge defaults.
///
///      Required env: DEPLOYER_PRIVATE_KEY, ACCOUNT_A_ADDRESS,
///      ACCOUNT_B_ADDRESS. Optional env: ACCOUNT_C_ADDRESS (boundary case,
///      allowed only when set), MAX_GAS_PER_TX, QUOTA_PER_SENDER_WEI,
///      WINDOW_SECONDS, COOLDOWN_SECONDS.
contract Deploy is Script {
    function run() external {
        uint256 deployerKey = vm.envUint("DEPLOYER_PRIVATE_KEY");
        address accountA = vm.envAddress("ACCOUNT_A_ADDRESS");
        address accountB = vm.envAddress("ACCOUNT_B_ADDRESS");
        address accountC = vm.envOr("ACCOUNT_C_ADDRESS", address(0));

        uint256 maxGasPerTx = vm.envOr("MAX_GAS_PER_TX", uint256(200_000));
        uint256 quotaPerSender = vm.envOr("QUOTA_PER_SENDER_WEI", uint256(0.01 ether));
        uint256 windowSeconds = vm.envOr("WINDOW_SECONDS", uint256(1 days));
        uint256 cooldownSeconds = vm.envOr("COOLDOWN_SECONDS", uint256(0));

        console.log("Deploy config:");
        console.log("  maxGasPerTx:", maxGasPerTx);
        console.log("  quotaPerSender (wei):", quotaPerSender);
        console.log("  windowSeconds:", windowSeconds);
        console.log("  cooldownSeconds:", cooldownSeconds);

        vm.startBroadcast(deployerKey);

        QuotaPolicy policy = new QuotaPolicy(maxGasPerTx, quotaPerSender, windowSeconds, cooldownSeconds);
        SponsorPool pool = new SponsorPool(address(policy));
        Counter counter = new Counter();

        policy.setPool(address(pool));
        policy.setSenderAllowed(accountA, true);
        policy.setSenderAllowed(accountB, true);
        if (accountC != address(0)) {
            policy.setSenderAllowed(accountC, true);
        }
        policy.setTargetAllowed(address(counter), true);

        vm.stopBroadcast();

        console.log("QuotaPolicy:", address(policy));
        console.log("SponsorPool:", address(pool));
        console.log("Counter:", address(counter));
        console.log("Copy these addresses into guard/src/pharos-config.mjs and app/app.js");
        console.log("or export QUOTA_POLICY_ADDRESS / SPONSOR_POOL_ADDRESS / COUNTER_ADDRESS");
    }
}
