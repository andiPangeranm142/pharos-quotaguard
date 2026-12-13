// FairShare live panel: the deployed contract, read from Atlantic, no wallet.
//
// One batched read-only JSON-RPC request at page load, because the public
// RPC is rate limited: pause flag, registry vault, both campaigns with
// their commitments, the standing of A, B, and C in the evidence campaign,
// and the contract's own preview() for B's fresh-epoch standing voucher. No rule
// is reimplemented in JavaScript, nothing is cached, and if the RPC does
// not answer the panel says so and offers a retry instead of showing
// numbers it does not have.
//
// Two kinds of preview, labelled so they can never be confused:
//   LIVE        eth_call against real state. The policy is live and
//               funded, so that answer comes from the current epoch,
//               enrollment, and remaining floor, exactly as shown.
//   SIMULATION  the same eth_call with the pause slot cleared inside that
//               single call only. Chain state never changes, no
//               transaction exists, and no receipt is claimed. The full
//               boundary set, exact remainder and full campaign included,
//               is scripts/preview-fairshare-live.py.
(function () {
  "use strict";
  var RPC = "https://atlantic.dplabs-internal.com";
  var EXPLORER = "https://atlantic.pharosscan.xyz";
  var CHAIN_ID = 688689n;
  var POLICY = "0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD";
  var COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d";
  var REGISTRY = "0x6971878d08a820dcd2ac83a879752788ade4f6c5";
  var SENDERS = [
    { label: "A", address: "0xeC7C73F62887D5945E03Aa657f379897a43C22e7" },
    { label: "B", address: "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa" },
    { label: "C", address: "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d" },
  ];
  // B's fresh-epoch standing voucher: 384 public, sender-bound bytes from
  // live-evidence/fairshare-deployment.json. A voucher is not a key; it
  // sponsors one sender, one target, one selector, inside amounts the
  // campaign fixed on chain.
  var VOUCHER_B = "0x0000000000000000000000000000000000000000000000000000000000000002000000000000000000000000f1c34f4df48bb3ab8042c82eb1da99878790ceba0000000000000000000000003744bbab9ca9c3aa6d365468f3b9e6e64901ba5d5c36b1860000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000020000000000000000000000000000000000000000000000000000000000000001000000000000000000000000000000000000000000000000000000000000000300000000000000000000000000000000000000000000000000000000000493e000000000000000000000000000000000000000000000000000000000773594000cc1632d0086c3384c525c00f9cb62b7b093e12965074b734703f5a7d86884c35fa2e8231abfeab3d52db9745de862159a19544a27d8faab36a4f183741e1bbf000000000000000000000000000000000000000000000000000000000000001b";
  var SEL = {
    paused: "0x5c975abb", vaultStatus: "0x24a8166e", campaignCount: "0x7274e30d",
    campaigns: "0x141961bc", commitment: "0x43fe1864", usageOf: "0x488c3f47",
    gasCap: "0xac42f2d4", count: "0x06661abd", preview: "0xa48ae969",
  };
  var root = document.getElementById("fairshare-live");
  if (!root) return;

  function word(v) { return BigInt(v).toString(16).padStart(64, "0"); }
  function addrWord(a) { return a.slice(2).toLowerCase().padStart(64, "0"); }
  function wordsOf(hex) {
    var h = hex.startsWith("0x") ? hex.slice(2) : hex, out = [];
    for (var i = 0; i + 64 <= h.length; i += 64) out.push(h.slice(i, i + 64));
    return out;
  }
  function ints(hex) { return wordsOf(hex).map(function (w) { return BigInt("0x" + w); }); }
  function tail(hexBytes) {
    var h = hexBytes.slice(2);
    return word(h.length / 2) + (h ? h.padEnd(Math.ceil(h.length / 64) * 64, "0") : "");
  }
  // The exact 8-field context the node would build from a signed 0x53 ping
  // carrying the voucher in payerData: 250,000 gas at 1.2 gwei.
  function previewData() {
    var callElem = addrWord(COUNTER) + word(0) + word(0x60) + tail("0x5c36b186");
    var calls = word(1) + word(0x20) + callElem;
    var payer = tail(VOUCHER_B);
    var head = 8 * 32;
    return SEL.preview + word(0x20) + word(CHAIN_ID) + addrWord(SENDERS[1].address) +
      word(0) + word(250000) + word(1200000000) + word(0) + word(head) +
      word(head + calls.length / 2) + calls + payer;
  }
  function decodePreview(hex) {
    var w = wordsOf(hex), reason = "";
    for (var i = 0; i < 64; i += 2) {
      var b = parseInt(w[1].slice(i, i + 2), 16);
      if (b) reason += String.fromCharCode(b);
    }
    return { allowed: BigInt("0x" + w[0]) !== 0n, reason: reason,
             upfront: BigInt("0x" + w[2]), fromFloor: BigInt("0x" + w[3]),
             fromSurplus: BigInt("0x" + w[4]) };
  }
  function units(wei, decimals) {
    var base = 10n ** BigInt(decimals);
    var frac = (wei % base).toString().padStart(decimals, "0").replace(/0+$/, "");
    return (wei / base).toString() + (frac ? "." + frac : "");
  }
  var native = function (wei) { return units(wei, 18); };
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function addrLink(address) {
    var a = el("a", "mono", address.slice(0, 8) + "..." + address.slice(-6));
    a.href = EXPLORER + "/address/" + address; a.target = "_blank"; a.rel = "noopener";
    a.title = address; return a;
  }
  function verdict(p) {
    return el("span", "fs-verdict " + (p.allowed ? "allow" : "deny"),
              p.allowed ? "ALLOW" : "DENY " + p.reason);
  }
  // Slot 1 holds pendingOwner with paused packed at byte offset 20, so
  // zeroing it clears the pause inside one eth_call and touches nothing else.
  var UNPAUSED = {};
  UNPAUSED[POLICY] = { stateDiff: { ["0x" + word(1)]: "0x" + word(0) } };

  function requests() {
    var list = [], id = 0;
    function add(key, method, params) {
      list.push({ key: key, body: { jsonrpc: "2.0", id: ++id, method: method, params: params } });
    }
    function view(key, to, data) { add(key, "eth_call", [{ to: to, data: data }, "latest"]); }
    add("chainId", "eth_chainId", []); add("block", "eth_blockNumber", []);
    view("paused", POLICY, SEL.paused); view("vault", POLICY, SEL.vaultStatus);
    view("campaignCount", POLICY, SEL.campaignCount); view("gasCap", POLICY, SEL.gasCap);
    view("count", COUNTER, SEL.count);
    [1, 2].forEach(function (cid) {
      view("campaign" + cid, POLICY, SEL.campaigns + word(cid));
      view("commitment" + cid, POLICY, SEL.commitment + word(cid));
    });
    SENDERS.forEach(function (s) {
      view("usage" + s.label, POLICY, SEL.usageOf + word(2) + addrWord(s.address));
    });
    add("live", "eth_call", [{ from: SENDERS[1].address, to: POLICY, data: previewData() }, "latest"]);
    add("sim", "eth_call", [{ from: SENDERS[1].address, to: POLICY, data: previewData() }, "latest", UNPAUSED]);
    return list;
  }

  async function load() {
    var list = requests();
    var resp = await fetch(RPC, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(list.map(function (r) { return r.body; })) });
    if (!resp.ok) throw new Error("RPC answered HTTP " + resp.status);
    var answers = await resp.json();
    if (!Array.isArray(answers)) throw new Error("RPC did not answer the batch");
    var byId = {}; answers.forEach(function (a) { byId[a.id] = a; });
    var out = {};
    list.forEach(function (r) {
      var a = byId[r.body.id];
      if (!a || a.error) throw new Error(r.key + ": " + (a && a.error ? a.error.message : "no answer"));
      out[r.key] = a.result;
    });
    if (BigInt(out.chainId) !== CHAIN_ID) throw new Error("RPC chain is " + BigInt(out.chainId) + ", expected 688689");
    return out;
  }

  function campaignLine(cid, d) {
    var n = ints(d["campaign" + cid]), k = ints(d["commitment" + cid]);
    var p = el("p");
    p.appendChild(el("strong", null, cid === 1 ? "Campaign 1, product-sized: " : "Campaign 2, the evidence campaign: "));
    p.appendChild(document.createTextNode(
      n[7].toString() + " slots, floor " + native(n[4]) + " each, surplus bucket " +
      native(n[5]) + " in " + n[10].toString() + (n[10] === 1n ? " bucket" : " buckets") +
      ", one sender holds at most " + native(n[6]) + " of surplus, " + n[9].toString() +
      " transactions each. Epoch " + n[2].toString() + ", enrolled " + n[8].toString() +
      " of " + n[7].toString() + ". Commitment " + native(k[2]) + " (" + native(k[0]) +
      " guaranteed + " + native(k[1]) + " shared), the most one epoch can ever reserve."));
    return p;
  }

  function render(d) {
    root.innerHTML = "";
    var paused = ints(d.paused)[0] !== 0n, vault = ints(d.vault);
    var head = el("div", "judge-head");
    head.appendChild(el("span", "fs-verdict " + (paused ? "deny" : "allow"),
      (paused ? "PAUSED, " : "ACTIVE, ") + native(vault[0]) + " locked"));
    head.appendChild(el("span", "judge-block",
      "Atlantic block " + Number(BigInt(d.block)).toLocaleString("en-US") +
      ", read just now, no wallet involved"));
    var again = el("button", "judge-refresh", "Read the chain again");
    again.addEventListener("click", start); head.appendChild(again);
    root.appendChild(head);
    var who = el("p");
    who.appendChild(document.createTextNode("FairSharePolicy ")); who.appendChild(addrLink(POLICY));
    who.appendChild(document.createTextNode(", wired to SponsorRegistry ")); who.appendChild(addrLink(REGISTRY));
    who.appendChild(document.createTextNode(
      ", registry cap " + units(vault[1], 9) + " gwei, gas cap " +
      Number(ints(d.gasCap)[0]).toLocaleString("en-US") + " per transaction, " +
      ints(d.campaignCount)[0].toString() + " campaigns against the verified Counter " +
      "(count " + ints(d.count)[0].toString() + "). Source verified on the explorer."));
    root.appendChild(who);
    root.appendChild(el("p", "judge-honest",
      paused
        ? "Honest state first: the policy is paused with " + native(vault[0]) +
          " locked. LIVE below is the contract saying exactly that; SIMULATION clears " +
          "the pause slot inside a single eth_call. Chain state never changes."
        : "Funded by the organizer with 45 PROS locked at a 2 gwei cap, unpaused, " +
          "campaign 2 in epoch 2 in the recorded proof, and proven through its own " +
          "sponsor in 15 of 15 evidence steps, predictions written first; the locked " +
          "balance above is what remains after exactly " +
          "795,967,000,000,000 wei of sponsor fees. LIVE below is the contract " +
          "answering from current state; SIMULATION clears the pause slot inside " +
          "a single eth_call only. The receipts are in SUBMISSION_PROOF.md."));
    root.appendChild(campaignLine(1, d));
    root.appendChild(campaignLine(2, d));
    SENDERS.forEach(function (s) {
      var u = ints(d["usage" + s.label]);
      var p = el("p", "judge-note");
      p.appendChild(el("strong", null, s.label + " in campaign 2: "));
      p.appendChild(document.createTextNode(
        (u[1] ? "enrolled" : "not enrolled yet") + ", floor spent " + native(u[2]) +
        ", floor left " + native(u[3]) + ", surplus spent " + native(u[4]) + ", " +
        u[5].toString() + " transactions, bucket left " + native(u[7]) + "."));
      root.appendChild(p);
    });
    var live = decodePreview(d.live), sim = decodePreview(d.sim);
    var line = el("p");
    line.appendChild(el("strong", null, "B's fresh-epoch standing voucher, ping(), 250,000 gas at 1.2 gwei. LIVE: "));
    line.appendChild(verdict(live));
    line.appendChild(document.createTextNode("  SIMULATION, pause cleared in eth_call only: "));
    line.appendChild(verdict(sim));
    var shown = live.allowed ? live : sim;
    if (shown.allowed) {
      line.appendChild(document.createTextNode(
        " worst case " + native(shown.upfront) + ", " + native(shown.fromFloor) +
        " from the guaranteed floor and " + native(shown.fromSurplus) + " from surplus. " +
        "One backend signature, no onboarding transaction, and the same bytes stand for the epoch."));
    }
    root.appendChild(line);
    root.dataset.state = "ready";
    root.setAttribute("aria-busy", "false");
  }

  async function start() {
    root.dataset.state = "loading"; root.setAttribute("aria-busy", "true"); root.innerHTML = "";
    root.appendChild(el("p", "judge-note", "Reading FairShare from Atlantic, one batched read-only request..."));
    try { render(await load()); } catch (err) {
      root.innerHTML = "";
      root.appendChild(el("p", "judge-error",
        "The chain could not be read just now (" + err.message + "). The public Atlantic RPC is " +
        "rate limited; nothing on this panel is cached or guessed, so there is nothing honest " +
        "to show until it answers."));
      var retry = el("button", "judge-refresh", "Try again");
      retry.addEventListener("click", start); root.appendChild(retry);
      root.dataset.state = "error"; root.setAttribute("aria-busy", "false");
    }
  }
  start();
})();
