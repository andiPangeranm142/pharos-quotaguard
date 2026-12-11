// A disposable local chain for the SDK example and tests. Anvil only,
// unlocked local accounts only, no key anywhere: the operator and the
// players are Anvil's own accounts, asked from the node itself.
//
// What this can and cannot prove, stated once. Anvil has no native type
// 0x53, so nothing here is a sponsored receipt. What runs is the real
// compiled QuotaPolicy, configured through the SDK's own plan, judged
// through preview(), and, where a step says so, called at willPay()
// from the sender exactly as the Pharos node calls it inside a 0x53
// frame. That is the decision and the reservation, honestly labelled,
// not the envelope around them.

import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { ContractFactory, JsonRpcProvider } from "ethers";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

function artifact(path) {
  const file = join(REPO, "out", path);
  if (!existsSync(file)) {
    throw new Error(`Missing ${file}. Run "forge build" in the repository root first.`);
  }
  const json = JSON.parse(readFileSync(file, "utf8"));
  return { abi: json.abi, bytecode: json.bytecode.object };
}

function anvilBin() {
  if (process.env.ANVIL_BIN) return process.env.ANVIL_BIN;
  const home = join(homedir(), ".foundry", "bin", "anvil");
  return existsSync(home) ? home : "anvil";
}

export async function startLocalChain(port = 18777) {
  const child = spawn(anvilBin(), ["--port", String(port), "--chain-id", "688689", "--silent"], {
    stdio: "ignore",
  });
  const provider = new JsonRpcProvider(`http://127.0.0.1:${port}`, 688689, { staticNetwork: true });
  for (let i = 0; i < 100; i++) {
    try {
      await provider.getBlockNumber();
      break;
    } catch {
      if (i === 99) throw new Error("Anvil did not come up. Is Foundry installed?");
      await new Promise((r) => setTimeout(r, 100));
    }
  }
  return { provider, stop: () => child.kill("SIGTERM") };
}

export async function deployPolicy(provider, { gasCap = 300000n, feeCap = 6000000000000000n } = {}) {
  const operator = await provider.getSigner(0);
  const registryArt = artifact("QuotaPolicy.t.sol/MockSponsorRegistry.json");
  const policyArt = artifact("QuotaPolicy.sol/QuotaPolicy.json");
  const counterArt = artifact("Counter.sol/Counter.json");
  const registry = await new ContractFactory(registryArt.abi, registryArt.bytecode, operator).deploy();
  await registry.waitForDeployment();
  const policy = await new ContractFactory(policyArt.abi, policyArt.bytecode, operator).deploy(
    await registry.getAddress(), 688689, gasCap, feeCap
  );
  await policy.waitForDeployment();
  const deployTarget = async () => {
    const target = await new ContractFactory(counterArt.abi, counterArt.bytecode, operator).deploy();
    await target.waitForDeployment();
    return target;
  };
  return { operator, registry, policy, policyAbi: policyArt.abi, deployTarget };
}

// Fee cap follows the priced 2 gwei registry cap: 300,000 gas times
// 2 gwei is 600000000000000 wei, not the old 20 gwei figure.
export async function deployFairShare(provider, { gasCap = 300000n, feeCap = 600000000000000n } = {}) {
  const operator = await provider.getSigner(0);
  const registryArt = artifact("QuotaPolicy.t.sol/MockSponsorRegistry.json");
  const policyArt = artifact("FairSharePolicy.sol/FairSharePolicy.json");
  const counterArt = artifact("Counter.sol/Counter.json");
  const registry = await new ContractFactory(registryArt.abi, registryArt.bytecode, operator).deploy();
  await registry.waitForDeployment();
  const policy = await new ContractFactory(policyArt.abi, policyArt.bytecode, operator).deploy(
    await registry.getAddress(), 688689, gasCap, feeCap
  );
  await policy.waitForDeployment();
  const deployTarget = async () => {
    const target = await new ContractFactory(counterArt.abi, counterArt.bytecode, operator).deploy();
    await target.waitForDeployment();
    return target;
  };
  return { operator, registry, policy, deployTarget };
}
