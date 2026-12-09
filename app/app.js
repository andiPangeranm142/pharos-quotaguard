// Minimal Gasless App — QuotaGuard on Pharos Atlantic Testnet.
// Flow: connect wallet -> read remaining quota from SponsorPool ->
// run the Preflight Guard decision (on-chain checkWillPay, read-only) ->
// preview the type 0x53 sponsored ping (fields + sender digest).
//
// HONEST LIMIT: the sponsored send itself is NOT one click from this
// page, and the page says so. Two protocol facts force that:
//   1. A browser wallet cannot sign a raw 0x53 digest through the
//      standard provider API (eth_sendTransaction only supports
//      standard tx types); the 0x53 envelope must be signed offline
//      with a key, which this page will never ask for.
//   2. The ping target (Counter) can only be sponsored by a REGISTERED
//      sponsor with a locked registry balance (~200 PROS at a 10 gwei
//      cap). QuotaPolicy is deployed and its decisions are live
//      on-chain, but it is not yet registered/funded as a sponsor —
//      that is the Track 1 funding request (see repo README).
//      ChallengeSponsor only allows ReferenceApp, not our Counter.
// Until the policy is registered, the verified sponsored flow runs
// against ChallengeSponsor through the lab CLI (see evidence/);
// this page proves the quota + guard half of the loop and shows the
// exact 0x53 preview that will be sent once registration lands.
(function () {
  "use strict";

  // Deployed on Atlantic Testnet 2026-12-09 (see deployments/atlantic-2026-12-09.json).
  var CONFIG = {
    chainId: 688689,
    rpcUrl: "https://atlantic.dplabs-internal.com",
    explorer: "https://atlantic.pharosscan.xyz",
    quotaPolicyAddress: "0x6a68c7d7441560a8873216a9ed8054ce73cdfa7c",
    sponsorPoolAddress: "0x4b3e4f39a2b24a7564e2fbede07ebcc99eeefbd8",
    counterAddress: "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d",
    challengeSponsor: "0xfa219F1493D5ee63cEbC266327E40F0A299D431B",
  };
  var ADAPTER_ALIGNED = true; // Verified 2026-12-09: 8-field PaymentContext, willPay 0x1e0cf379.
  var ZERO = "0x0000000000000000000000000000000000000000";
  var PING_DATA = "0x5c36b186"; // Counter.ping() selector (cast sig "ping()")
  var GAS_LIMIT = 100000;
  var MAX_FEE_GWEI = 10;

  var statusEl = document.getElementById("status");
  var accountEl = document.getElementById("account");
  var quotaEl = document.getElementById("quota");
  var txEl = document.getElementById("tx");
  var sendBtn = document.getElementById("send");
  var currentAccount = null;
  var currentProvider = null;

  function setStatus(msg) {
    statusEl.textContent = "Status: " + msg;
  }

  function deployed() {
    return (
      CONFIG.quotaPolicyAddress !== ZERO &&
      CONFIG.sponsorPoolAddress !== ZERO &&
      CONFIG.counterAddress !== ZERO
    );
  }

  // Minimal port of the starter kit's 0x53 sender-digest (read-only math,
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

  async function guardDecision(account) {
    var policy = new ethers.Contract(
      CONFIG.quotaPolicyAddress,
      ["function checkWillPay(address sender, address target, uint256 gasLimit, uint256 gasPrice) view returns (bool allowed, bytes32 reason)"],
      currentProvider
    );
    return policy.checkWillPay(account, CONFIG.counterAddress, GAS_LIMIT, BigInt(MAX_FEE_GWEI) * 1000000000n);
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
      if (!deployed()) {
        setStatus("Connected as " + currentAccount + ". Contracts are not deployed yet — quota cannot be read. Deploy first (see repo README).");
        return;
      }
      currentProvider = new ethers.BrowserProvider(window.ethereum);
      var pool = new ethers.Contract(
        CONFIG.sponsorPoolAddress,
        ["function remainingQuota(address sender) view returns (uint256)"],
        currentProvider
      );
      var remaining = await pool.remainingQuota(currentAccount);
      quotaEl.textContent = ethers.formatEther(remaining) + " PHRS (wei: " + remaining.toString() + ")";
      var decision = await guardDecision(currentAccount);
      if (decision[0]) {
        sendBtn.disabled = false;
        setStatus("Connected. Quota loaded. Guard: ALLOW. Press 'Send sponsored ping' to preview the 0x53 transaction (the page never signs and never asks for a key).");
      } else {
        setStatus("Connected as " + currentAccount + ". Quota loaded. Guard: DENY (" + ethers.decodeBytes32String(decision[1]) + "). No sponsored ping can be built for this account.");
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
      var decision = await guardDecision(currentAccount);
      if (!decision[0]) {
        setStatus("Guard re-check: DENY (" + ethers.decodeBytes32String(decision[1]) + "). Preview aborted — nothing was built or sent.");
        return;
      }
      var nonce = await currentProvider.getTransactionCount(currentAccount, "latest");
      var fields = {
        chainId: CONFIG.chainId,
        nonce: nonce,
        maxPriorityFeePerGas: 0n,
        maxFeePerGas: BigInt(MAX_FEE_GWEI) * 1000000000n,
        gasLimit: GAS_LIMIT,
        to: CONFIG.counterAddress,
        value: 0n,
        data: PING_DATA,
        payer: CONFIG.quotaPolicyAddress,
        payerData: "0x",
      };
      var digest = senderDigest(fields);
      txEl.innerHTML = "";
      var pre = document.createElement("pre");
      pre.textContent =
        "0x53 PREVIEW (not broadcast — see note below)\n" +
        "  chainId: " + fields.chainId + "\n" +
        "  nonce: " + nonce + "\n" +
        "  to (Counter): " + fields.to + "\n" +
        "  data (ping): " + fields.data + "\n" +
        "  payer (QuotaPolicy): " + fields.payer + "\n" +
        "  gasLimit: " + fields.gasLimit + ", maxFeePerGas: " + MAX_FEE_GWEI + " gwei\n" +
        "  sender digest: " + digest + "\n" +
        "  explorer (Counter): " + CONFIG.explorer + "/address/" + fields.to;
      txEl.appendChild(pre);
      setStatus(
        "Preview ready. Guard: ALLOW, digest computed. NOT SENT: a browser wallet cannot sign a raw 0x53 digest, and QuotaPolicy is not yet a registered sponsor (Track 1 funding, ~200 PROS lock, pending). " +
        "The verified sponsored flow against ChallengeSponsor runs through the lab CLI — see evidence/ in the repo. This page never asks for a private key."
      );
    } catch (err) {
      setStatus("Preview failed: " + err.message);
    }
  });
})();
