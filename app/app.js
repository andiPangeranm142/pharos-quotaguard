// Minimal Gasless App: QuotaGuard on Pharos Atlantic Testnet.
// Flow: connect wallet, read the policy state (paused flag, epoch,
// registry vault, your rule and usage), run the contract's own
// preview() for a sponsored Counter ping, and, only when the contract
// answers ALLOW, show the exact type 0x53 fields and sender digest.
//
// HONEST LIMITS, stated on the page itself:
//   1. A browser wallet cannot sign a raw 0x53 digest through the
//      standard provider API (eth_sendTransaction only supports
//      standard transaction types); the 0x53 envelope must be signed
//      offline with a key, which this page will never ask for.
//   2. This page reads the earlier QuotaPolicy, the predecessor and
//      fallback. It is wired to SponsorRegistry with a 20 gwei cap and
//      stays paused with a locked balance of 0 by design, so preview()
//      answers PAUSED here and the page shows exactly that. No
//      sponsored transaction has run through this earlier policy. The
//      entry itself stands on FairShare: funded by the organizer with
//      45 PROS locked at a 2 gwei cap, 44.994981624 PROS remaining
//      locked after sponsor fees in the recorded proof, unpaused,
//      campaign 1 enrolled 6 of 100 in epoch 1, campaign 2 in epoch 2,
//      15 of 15 evidence steps verified, a forty-six-step campaign
//      1 draw by five disclosed team test wallets, and one genuine
//      outside tester Maskur on campaign 1 from a wallet of his own.
//      fairshare.html reads that contract live.
(function () {
  "use strict";

  // Live on Atlantic Testnet (see deployments/atlantic-2026-12-11.json).
  var CONFIG = {
    chainId: 688689,
    explorer: "https://atlantic.pharosscan.xyz",
    quotaPolicyAddress: "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05",
    counterAddress: "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d",
    sponsorRegistryAddress: "0x6971878d08a820dcd2ac83a879752788ade4f6c5",
  };
  var PING_DATA = "0x5c36b186"; // Counter.ping() selector
  var GAS_LIMIT = 200000; // target call plus the willPay frame, under the 300000 cap
  var MAX_FEE_GWEI = 10;

  var POLICY_ABI = [
    "function preview((uint256 chainId, address sender, uint64 nonce, uint64 gasLimit, uint256 maxFeePerGas, uint256 effectivePriorityFeePerGas, (address to, uint256 value, bytes data)[] calls, bytes payerData) ctx) view returns (bool allowed, bytes32 reason, uint256 upfrontCostWei, uint256 spentWei, uint256 remainingWei, uint256 transactions)",
    "function usageOf(address sender) view returns (uint256 epoch, uint256 spentWei, uint256 remainingWei, uint256 transactions)",
    "function senderRules(address sender) view returns (bool allowed, uint256 budgetWei, uint256 maxTransactions)",
    "function vaultStatus() view returns (uint256 lockedWei, uint256 maxGasPriceWei, uint256 pendingExitWei, uint256 exitReadyBlock, uint256 withdrawDelayBlocks)",
    "function paused() view returns (bool)",
  ];

  var statusEl = document.getElementById("status");
  var accountEl = document.getElementById("account");
  var quotaEl = document.getElementById("quota");
  var policyEl = document.getElementById("policy");
  var txEl = document.getElementById("tx");
  var sendBtn = document.getElementById("send");
  var currentAccount = null;
  var currentProvider = null;

  function setStatus(msg) {
    statusEl.textContent = "Status: " + msg;
  }

  // Minimal port of the starter kit's 0x53 sender digest (read-only math,
  // no signing): digest = keccak256(0x53 || rlp([chainId, nonce, tip,
  // maxFee, gasLimit, to, value, data, accessList, payer, payerData])).
  function rlpUint(value) {
    var n = BigInt(value);
    if (n === 0n) return "0x";
    var hex = n.toString(16);
    if (hex.length % 2 !== 0) hex = "0" + hex;
    return "0x" + hex;
  }

  function senderDigest(fields) {
    var payload = ethers.encodeRlp([
      rlpUint(fields.chainId),
      rlpUint(fields.nonce),
      rlpUint(fields.maxPriorityFeePerGas),
      rlpUint(fields.maxFeePerGas),
      rlpUint(fields.gasLimit),
      ethers.getAddress(fields.to).toLowerCase(),
      rlpUint(fields.value),
      ethers.hexlify(fields.data),
      [],
      ethers.getAddress(fields.payer).toLowerCase(),
      ethers.hexlify(fields.payerData),
    ]);
    return ethers.keccak256(ethers.concat([new Uint8Array([0x53]), payload]));
  }

  function policyContract() {
    return new ethers.Contract(CONFIG.quotaPolicyAddress, POLICY_ABI, currentProvider);
  }

  // The contract judges the exact context the node would build from a
  // signed 0x53 transaction. preview() must run with msg.sender equal to
  // the context sender, so this is an explicit eth_call from the account.
  async function guardDecision(account) {
    var nonce = await currentProvider.getTransactionCount(account, "latest");
    var ctx = {
      chainId: CONFIG.chainId,
      sender: account,
      nonce: nonce,
      gasLimit: GAS_LIMIT,
      maxFeePerGas: BigInt(MAX_FEE_GWEI) * 1000000000n,
      effectivePriorityFeePerGas: 0n,
      calls: [{ to: CONFIG.counterAddress, value: 0n, data: PING_DATA }],
      payerData: "0x",
    };
    var iface = new ethers.Interface(POLICY_ABI);
    var raw = await currentProvider.call({
      from: account,
      to: CONFIG.quotaPolicyAddress,
      data: iface.encodeFunctionData("preview", [ctx]),
    });
    return { result: iface.decodeFunctionResult("preview", raw), nonce: nonce };
  }

  document.getElementById("connect").addEventListener("click", async function () {
    if (typeof window.ethereum === "undefined") {
      setStatus("No wallet found. Install a wallet that supports Pharos Atlantic Testnet (chain ID 688689).");
      return;
    }
    try {
      var accounts = await window.ethereum.request({ method: "eth_requestAccounts" });
      var chainIdHex = await window.ethereum.request({ method: "eth_chainId" });
      if (parseInt(chainIdHex, 16) !== CONFIG.chainId) {
        setStatus("Wrong network: connected chain is " + parseInt(chainIdHex, 16) + ", expected 688689. Switch to Pharos Atlantic Testnet first.");
        return;
      }
      currentAccount = accounts[0];
      accountEl.textContent = currentAccount;
      currentProvider = new ethers.BrowserProvider(window.ethereum);
      var policy = policyContract();
      var paused = await policy.paused();
      var vault = await policy.vaultStatus();
      var rule = await policy.senderRules(currentAccount);
      var usage = await policy.usageOf(currentAccount);
      policyEl.textContent =
        (paused ? "PAUSED" : "active") + ", epoch " + usage[0].toString() +
        ", registry locked " + ethers.formatEther(vault[0]) +
        ", gas-price cap " + ethers.formatUnits(vault[1], "gwei") + " gwei";
      quotaEl.textContent = rule[0]
        ? ethers.formatEther(usage[2]) + " of " + ethers.formatEther(rule[1]) +
          " left, " + usage[3].toString() + "/" + rule[2].toString() + " transactions this epoch"
        : "this account is not on the sender allowlist";
      var decision = await guardDecision(currentAccount);
      if (decision.result[0]) {
        sendBtn.disabled = false;
        setStatus("Connected. Contract preview: ALLOW, worst-case reservation " + ethers.formatEther(decision.result[2]) + ". Press 'Preview sponsored ping' to see the exact 0x53 fields (the page never signs and never asks for a key).");
      } else {
        sendBtn.disabled = true;
        setStatus("Connected. Contract preview: DENY (" + ethers.decodeBytes32String(decision.result[1]) + "). " +
          (paused
            ? "This earlier QuotaPolicy stays paused with a locked balance of 0 by design; it is the predecessor and fallback, and the state above is read live from it. The funded entry is FairShare on fairshare.html: 45 PROS locked at a 2 gwei cap, 44.994981624 PROS remaining locked after sponsor fees in the recorded proof, unpaused, campaign 1 enrolled 6 of 100 in epoch 1, campaign 2 in epoch 2, 15 of 15 evidence steps verified, a forty-six-step campaign 1 draw by five disclosed team test wallets, and one independent outside tester, Maskur, on campaign 1 from a wallet of his own."
            : "No sponsored ping can be built for this account right now."));
      }
    } catch (err) {
      setStatus("Connection failed: " + err.message);
    }
  });

  sendBtn.addEventListener("click", async function () {
    if (!currentAccount || !currentProvider) {
      setStatus("Connect a wallet first.");
      return;
    }
    try {
      // Re-ask the contract immediately before building anything: the
      // decision is deterministic for a given state, but the state can
      // have moved since the page loaded.
      var decision = await guardDecision(currentAccount);
      if (!decision.result[0]) {
        setStatus("Contract preview re-check: DENY (" + ethers.decodeBytes32String(decision.result[1]) + "). Nothing was built or sent.");
        return;
      }
      var fields = {
        chainId: CONFIG.chainId,
        nonce: decision.nonce,
        maxPriorityFeePerGas: 0n,
        maxFeePerGas: BigInt(MAX_FEE_GWEI) * 1000000000n,
        gasLimit: GAS_LIMIT,
        to: CONFIG.counterAddress,
        value: 0n,
        data: PING_DATA,
        payer: CONFIG.quotaPolicyAddress,
        payerData: "0x",
      };
      txEl.innerHTML = "";
      var pre = document.createElement("pre");
      pre.textContent =
        "0x53 PREVIEW (not broadcast, see note below)\n" +
        "  chainId: " + fields.chainId + "\n" +
        "  nonce: " + fields.nonce + "\n" +
        "  to (Counter): " + fields.to + "\n" +
        "  data (ping): " + fields.data + "\n" +
        "  payer (QuotaPolicy): " + fields.payer + "\n" +
        "  gasLimit: " + fields.gasLimit + ", maxFeePerGas: " + MAX_FEE_GWEI + " gwei\n" +
        "  worst-case reservation: " + ethers.formatEther(decision.result[2]) + "\n" +
        "  sender digest: " + senderDigest(fields) + "\n" +
        "  explorer (Counter): " + CONFIG.explorer + "/address/" + fields.to;
      txEl.appendChild(pre);
      setStatus(
        "Preview ready. Contract: ALLOW, digest computed. NOT SENT: a browser wallet cannot sign a raw 0x53 digest through the standard provider API, " +
        "so the signed send runs through the lab CLI. This page never asks for a private key."
      );
    } catch (err) {
      setStatus("Preview failed: " + err.message);
    }
  });
})();
