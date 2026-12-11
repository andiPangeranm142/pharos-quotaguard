// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {Counter} from "../src/Counter.sol";

/// @notice Deploy and configure QuotaPolicy against a SponsorRegistry.
/// @dev The policy deploys paused and this script leaves it paused unless
///      UNPAUSE=true is set explicitly (the local Anvil run does that; a
///      live deployment stays paused until the registry lock is in place).
///      Reads the deployer key from the environment; never hard-code a
///      key. The script never locks funds: funding is a separate,
///      explicit step, either `fundAndLock` by the owner or
///      `SponsorRegistry.lockFor(policy)` by an organizer.
///
///      Required env: DEPLOYER_PRIVATE_KEY, ACCOUNT_A_ADDRESS,
///      ACCOUNT_B_ADDRESS. Account C is deliberately left unlisted so the
///      decline case stays provable.
///      Optional env: SPONSOR_REGISTRY_ADDRESS (defaults to the Atlantic
///      registry), COUNTER_ADDRESS (defaults to deploying a fresh
///      Counter), EXPECTED_CHAIN_ID, MAX_GAS_LIMIT_PER_TX,
///      MAX_UPFRONT_COST_PER_TX_WEI, BUDGET_A_WEI, BUDGET_B_WEI,
///      MAX_TRANSACTIONS_PER_EPOCH, VAULT_MAX_GAS_PRICE_WEI, UNPAUSE.
///      Defaults are the values the Atlantic deployment uses; see
///      deployments/atlantic-2026-12-11.json and docs/QUOTA_RULES.md.
contract Deploy is Script {
    address internal constant ATLANTIC_REGISTRY = 0x6971878D08a820dCd2ac83a879752788aDE4F6C5;

    function run() external {
        uint256 deployerKey = vm.envUint("DEPLOYER_PRIVATE_KEY");
        address accountA = vm.envAddress("ACCOUNT_A_ADDRESS");
        address accountB = vm.envAddress("ACCOUNT_B_ADDRESS");
        address registry = vm.envOr("SPONSOR_REGISTRY_ADDRESS", ATLANTIC_REGISTRY);
        address existingCounter = vm.envOr("COUNTER_ADDRESS", address(0));

        uint256 chainId = vm.envOr("EXPECTED_CHAIN_ID", uint256(688689));
        uint256 maxGasLimitPerTx = vm.envOr("MAX_GAS_LIMIT_PER_TX", uint256(300_000));
        uint256 maxUpfrontCostPerTx = vm.envOr("MAX_UPFRONT_COST_PER_TX_WEI", uint256(0.006 ether));
        uint256 budgetA = vm.envOr("BUDGET_A_WEI", uint256(0.02 ether));
        uint256 budgetB = vm.envOr("BUDGET_B_WEI", uint256(0.01 ether));
        uint256 maxTransactions = vm.envOr("MAX_TRANSACTIONS_PER_EPOCH", uint256(25));
        uint256 vaultMaxGasPrice = vm.envOr("VAULT_MAX_GAS_PRICE_WEI", uint256(20 gwei));
        bool unpause = vm.envOr("UNPAUSE", false);

        console.log("Deploy config:");
        console.log("  registry:", registry);
        console.log("  expectedChainId:", chainId);
        console.log("  maxGasLimitPerTx:", maxGasLimitPerTx);
        console.log("  maxUpfrontCostPerTx (wei):", maxUpfrontCostPerTx);
        console.log("  budgetA (wei):", budgetA);
        console.log("  budgetB (wei):", budgetB);
        console.log("  maxTransactionsPerEpoch:", maxTransactions);
        console.log("  vaultMaxGasPrice (wei):", vaultMaxGasPrice);
        console.log("  unpause at the end:", unpause);

        vm.startBroadcast(deployerKey);

        QuotaPolicy policy = new QuotaPolicy(registry, chainId, maxGasLimitPerTx, maxUpfrontCostPerTx);
        Counter counter = existingCounter == address(0) ? new Counter() : Counter(existingCounter);

        policy.setSenderRule(accountA, true, budgetA, maxTransactions);
        policy.setSenderRule(accountB, true, budgetB, maxTransactions);
        policy.setTargetAllowed(address(counter), true);
        policy.setSelectorAllowed(address(counter), Counter.ping.selector, true);
        policy.setSelectorAllowed(address(counter), Counter.pingOrRevert.selector, true);
        policy.setVaultMaxGasPrice(vaultMaxGasPrice);
        if (unpause) {
            policy.setPaused(false);
        }

        vm.stopBroadcast();

        console.log("QuotaPolicy:", address(policy));
        console.log("Counter:", address(counter));
        console.log("Paused:", !unpause);
        console.log("Next live steps: secure the registry lock, read vaultStatus(),");
        console.log("then setPaused(false). Export QUOTA_POLICY_ADDRESS / COUNTER_ADDRESS");
        console.log("to point the guard at this deployment.");
    }
}
