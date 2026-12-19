// QuotaGuard judge view: the whole policy on one screen, no wallet.
//
// Everything on this panel is read from Pharos Atlantic at page load
// with read-only JSON-RPC (one batched POST, because the public RPC is
// rate limited): the pause flag, epoch, caps, registry vault, target
// and selectors, the rule and usage of senders A, B, and C, and the
// deployed contract's own preview() answers. No wallet, no key, no
// signing, and no rule reimplemented in JavaScript: the verdicts are
// the contract's, decoded, never computed here.
//
// Two kinds of preview, labelled so they can never be confused:
//   LIVE        eth_call against real state. On this panel that is
//               PAUSED for everyone, because the contract read here is
//               the earlier QuotaPolicy, the predecessor and fallback,
//               paused with a locked balance of 0 by design. The entry
//               stands on FairShare instead: funded by the organizer
//               with 45 PROS locked at a 2 gwei cap, 44.994981624 PROS
//               remaining locked after sponsor fees in the recorded
//               proof, unpaused, campaign 1 enrolled 6 of 100 in epoch
//               1, campaign 2 in epoch 2, 15 of 15 evidence steps
//               verified, a forty-six-step campaign 1 draw by five
//               disclosed team test wallets, and one independent
//               outside tester, Maskur, on campaign 1. fairshare.html reads it live.
//   SIMULATION  the same eth_call with a state override that clears
//               the pause slot (slot 1, pending owner plus the packed
//               pause flag) inside that single call only. Chain state
//               never changes, no transaction exists, and no receipt
//               is claimed. It shows the rules behind the pause, judged
//               by the deployed bytecode at its real address. The full
//               26-check boundary set is scripts/preview-live.py.
(function () {
  "use strict";

  var RPC = "https://atlantic.dplabs-internal.com";
  var EXPLORER = "https://atlantic.pharosscan.xyz";
  var CHAIN_ID = 688689n;
  var POLICY = "0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05";
  var COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d";
  var REGISTRY = "0x6971878d08a820dcd2ac83a879752788ade4f6c5";
  var SENDERS = [
    { label: "A", address: "0xeC7C73F62887D5945E03Aa657f379897a43C22e7", note: "allowlisted" },
    { label: "B", address: "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa", note: "allowlisted" },
    { label: "C", address: "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d", note: "never allowlisted, on purpose" },
  ];
  var PING = "0x5c36b186"; // Counter.ping()
  var PING_OR_REVERT = "0x3f8977bf"; // Counter.pingOrRevert(bool)
  var GAS = 200000n;
  var MAX_FEE = 10n * 1000000000n; // 10 gwei

  // Function selectors, each the first four bytes of the keccak256 of
  // the signature in the comment. scripts/pharos_rpc.py derives the
  // same values from the signatures on every run.
  var SEL = {
    paused: "0x5c975abb", // paused()
    currentEpoch: "0x76671808", // currentEpoch()
    maxGasLimitPerTx: "0xac42f2d4", // maxGasLimitPerTx()
    maxUpfrontCostPerTx: "0xfc0f7574", // maxUpfrontCostPerTx()
    vaultStatus: "0x24a8166e", // vaultStatus()
    senderRules: "0x64c231f4", // senderRules(address)
    usageOf: "0x634dab75", // usageOf(address)
    allowedTarget: "0x5f39f892", // allowedTarget(address)
    allowedSelector: "0x658e4bd2", // allowedSelector(address,bytes4)
    count: "0x06661abd", // count()
    preview: "0xa48ae969", // preview((uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes))
  };

  var root = document.getElementById("judge");
  if (!root) return;

  // --- the ABI bits this panel needs, mirroring scripts/pharos_rpc.py ---
  function word(value) { return BigInt(value).toString(16).padStart(64, "0"); }
  function addrWord(address) { return address.slice(2).toLowerCase().padStart(64, "0"); }
  function wordsOf(hex) {
    var h = hex.startsWith("0x") ? hex.slice(2) : hex, out = [];
    for (var i = 0; i + 64 <= h.length; i += 64) out.push(h.slice(i, i + 64));
    return out;
  }
  function tail(hexBytes) {
    var h = hexBytes.slice(2);
    return word(h.length / 2) + (h ? h.padEnd(Math.ceil(h.length / 64) * 64, "0") : "");
  }
  // One call, zero value, empty payerData: the exact 8-field context the
  // node would build from a signed 0x53 ping.
  function previewData(sender, gasLimit) {
    var callElem = addrWord(COUNTER) + word(0) + word(0x60) + tail(PING);
    var calls = word(1) + word(0x20) + callElem;
    var payer = tail("0x");
    var head = 8 * 32;
    var ctx = word(CHAIN_ID) + addrWord(sender) + word(0) + word(gasLimit) +
      word(MAX_FEE) + word(0) + word(head) + word(head + calls.length / 2) + calls + payer;
    return SEL.preview + word(0x20) + ctx;
  }
  function decodePreview(hex) {
    var w = wordsOf(hex);
    var reason = "";
    for (var i = 0; i < 64; i += 2) {
      var b = parseInt(w[1].slice(i, i + 2), 16);
      if (b) reason += String.fromCharCode(b);
    }
    return {
      allowed: BigInt("0x" + w[0]) !== 0n, reason: reason,
      upfront: BigInt("0x" + w[2]), spent: BigInt("0x" + w[3]),
      remaining: BigInt("0x" + w[4]), txs: BigInt("0x" + w[5]),
    };
  }
  var ints = function (hex) { return wordsOf(hex).map(function (w) { return BigInt("0x" + w); }); };

  // Exact decimal formatting from wei. No floats anywhere near money.
  function units(wei, decimals) {
    var base = 10n ** BigInt(decimals);
    var whole = wei / base, frac = (wei % base).toString().padStart(decimals, "0").replace(/0+$/, "");
    return whole.toString() + (frac ? "." + frac : "");
  }
  var native = function (wei) { return units(wei, 18); };
  var gwei = function (wei) { return units(wei, 9) + " gwei"; };
  var num = function (v) { return Number(v).toLocaleString("en-US"); };

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function addrLink(address) {
    var a = el("a", "mono", address.slice(0, 8) + "..." + address.slice(-6));
    a.href = EXPLORER + "/address/" + address;
    a.target = "_blank"; a.rel = "noopener";
    a.title = address;
    return a;
  }
  function verdict(p) {
    var s = el("span", "verdict " + (p.allowed ? "allow" : "deny"),
      p.allowed ? "ALLOW" : "DENY " + p.reason);
    return s;
  }

  // Simulation override: slot 1 holds pendingOwner (zero on chain) with
  // paused packed at byte offset 20, so zeroing the slot clears the
  // pause inside one eth_call and touches nothing else.
  var UNPAUSED = {};
  UNPAUSED[POLICY] = { stateDiff: { ["0x" + word(1)]: "0x" + word(0) } };

  function requests() {
    var list = [], id = 0;
    function add(key, method, params) { list.push({ key: key, body: { jsonrpc: "2.0", id: ++id, method: method, params: params } }); }
    function view(key, to, data) { add(key, "eth_call", [{ to: to, data: data }, "latest"]); }
    add("chainId", "eth_chainId", []);
    add("block", "eth_blockNumber", []);
    view("paused", POLICY, SEL.paused);
    view("epoch", POLICY, SEL.currentEpoch);
    view("gasCap", POLICY, SEL.maxGasLimitPerTx);
    view("feeCap", POLICY, SEL.maxUpfrontCostPerTx);
    view("vault", POLICY, SEL.vaultStatus);
    view("target", POLICY, SEL.allowedTarget + addrWord(COUNTER));
    view("selPing", POLICY, SEL.allowedSelector + addrWord(COUNTER) + PING.slice(2).padEnd(64, "0"));
    view("selRevert", POLICY, SEL.allowedSelector + addrWord(COUNTER) + PING_OR_REVERT.slice(2).padEnd(64, "0"));
    view("count", COUNTER, SEL.count);
    SENDERS.forEach(function (s) {
      view("rule" + s.label, POLICY, SEL.senderRules + addrWord(s.address));
      view("usage" + s.label, POLICY, SEL.usageOf + addrWord(s.address));
      add("live" + s.label, "eth_call",
        [{ from: s.address, to: POLICY, data: previewData(s.address, GAS) }, "latest"]);
      add("sim" + s.label, "eth_call",
        [{ from: s.address, to: POLICY, data: previewData(s.address, GAS) }, "latest", UNPAUSED]);
    });
    // The boundary a judge can see without opening a terminal: B at the
    // gas cap exactly, and one gas above it. Simulation, same override.
    add("simCapExact", "eth_call",
      [{ from: SENDERS[1].address, to: POLICY, data: previewData(SENDERS[1].address, 300000n) }, "latest", UNPAUSED]);
    add("simCapPlus", "eth_call",
      [{ from: SENDERS[1].address, to: POLICY, data: previewData(SENDERS[1].address, 300001n) }, "latest", UNPAUSED]);
    return list;
  }

  async function load() {
    var list = requests();
    var resp = await fetch(RPC, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(list.map(function (r) { return r.body; })),
    });
    if (!resp.ok) throw new Error("RPC answered HTTP " + resp.status);
    var answers = await resp.json();
    if (!Array.isArray(answers)) throw new Error("RPC did not answer the batch");
    var byId = {};
    answers.forEach(function (a) { byId[a.id] = a; });
    var out = {};
    list.forEach(function (r) {
      var a = byId[r.body.id];
      if (!a || a.error) throw new Error(r.key + ": " + (a && a.error ? a.error.message : "no answer"));
      out[r.key] = a.result;
    });
    if (BigInt(out.chainId) !== CHAIN_ID) throw new Error("RPC chain is " + BigInt(out.chainId) + ", expected 688689");
    return out;
  }

  function fact(grid, label, valueNode) {
    var d = el("div", "fact");
    d.appendChild(el("span", "fact-label", label));
    var v = el("span", "fact-value");
    if (typeof valueNode === "string") v.textContent = valueNode; else v.appendChild(valueNode);
    d.appendChild(v);
    grid.appendChild(d);
  }

  function render(d) {
    root.innerHTML = "";
    var paused = ints(d.paused)[0] !== 0n;
    var vault = ints(d.vault);

    var head = el("div", "judge-head");
    var state = el("span", "verdict " + (paused ? "deny" : "allow"),
      paused ? "PAUSED, " + native(vault[0]) + " locked" : "ACTIVE, " + native(vault[0]) + " locked");
    head.appendChild(state);
    head.appendChild(el("span", "judge-block",
      "Atlantic block " + num(BigInt(d.block)) + ", read just now, no wallet involved"));
    var again = el("button", "judge-refresh", "Read the chain again");
    again.addEventListener("click", start);
    head.appendChild(again);
    root.appendChild(head);

    if (paused) {
      root.appendChild(el("p", "judge-honest",
        "Honest state first: this is the earlier QuotaPolicy, predecessor and fallback, wired " +
        "to SponsorRegistry with its cap set and paused with a locked balance of " +
        native(vault[0]) + " by design. The entry stands on FairShare, read live on " +
        "fairshare.html: funded by the organizer with 45 PROS locked at a 2 gwei cap, " +
        "44.994981624 PROS remaining locked after sponsor fees in the recorded proof, " +
        "unpaused, campaign 1 enrolled 6 of 100 in epoch 1, campaign 2 in epoch 2, " +
        "15 of 15 evidence steps verified, a forty-six-step campaign 1 draw by " +
        "five disclosed team test wallets, and one independent outside tester, Maskur, on " +
        "campaign 1 from a wallet of his own. " +
        "No sponsored transaction has run through this earlier policy. The LIVE column below " +
        "is the contract saying exactly that; the SIMULATION column clears the pause slot inside " +
        "a single eth_call so the rules behind it can be judged today. Chain state never changes."));
    }

    var grid = el("div", "fact-grid");
    fact(grid, "QuotaPolicy", addrLink(POLICY));
    fact(grid, "SponsorRegistry", addrLink(REGISTRY));
    fact(grid, "Counter target", addrLink(COUNTER));
    fact(grid, "Epoch", ints(d.epoch)[0].toString());
    fact(grid, "Gas cap per transaction", num(ints(d.gasCap)[0]));
    fact(grid, "Worst-case fee cap", native(ints(d.feeCap)[0]));
    fact(grid, "Registry gas-price cap", gwei(vault[1]));
    fact(grid, "Locked / pending exit", native(vault[0]) + " / " + native(vault[2]));
    fact(grid, "Withdraw delay", vault[4].toString() + " blocks");
    fact(grid, "Target allowed", ints(d.target)[0] ? "Counter, the only one" : "no");
    fact(grid, "Selectors allowed",
      (ints(d.selPing)[0] ? "ping() " : "") + (ints(d.selRevert)[0] ? "pingOrRevert(bool)" : ""));
    fact(grid, "Counter count", ints(d.count)[0].toString());
    root.appendChild(grid);

    var table = el("table", "judge-table");
    var thead = el("thead"), hrow = el("tr");
    ["Sender", "Rule and usage this epoch", "LIVE preview, ping()", "SIMULATION, pause cleared in eth_call only"]
      .forEach(function (t) { hrow.appendChild(el("th", null, t)); });
    thead.appendChild(hrow); table.appendChild(thead);
    var tbody = el("tbody");
    SENDERS.forEach(function (s) {
      var rule = ints(d["rule" + s.label]), usage = ints(d["usage" + s.label]);
      var live = decodePreview(d["live" + s.label]), sim = decodePreview(d["sim" + s.label]);
      var tr = el("tr");
      var who = el("td");
      who.appendChild(el("strong", null, s.label + " "));
      who.appendChild(addrLink(s.address));
      who.appendChild(el("div", "judge-note", s.note));
      tr.appendChild(who);
      tr.appendChild(el("td", null, rule[0]
        ? "budget " + native(rule[1]) + ", " + rule[2].toString() + " transactions; spent " +
          native(usage[1]) + ", " + native(usage[2]) + " left, " + usage[3].toString() + " used"
        : "no rule, no budget, nothing to spend"));
      var liveCell = el("td"); liveCell.appendChild(verdict(live)); tr.appendChild(liveCell);
      var simCell = el("td"); simCell.appendChild(verdict(sim));
      if (sim.allowed) {
        simCell.appendChild(el("div", "judge-note",
          "worst case " + native(sim.upfront) + " for 200,000 gas at 10 gwei"));
      }
      tr.appendChild(simCell);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    var wrap = el("div", "judge-table-wrap"); wrap.appendChild(table); root.appendChild(wrap);

    var exact = decodePreview(d.simCapExact), plus = decodePreview(d.simCapPlus);
    var bounds = el("p", "judge-bounds");
    bounds.appendChild(el("strong", null, "Boundary, simulation: "));
    bounds.appendChild(document.createTextNode("B at 300,000 gas "));
    bounds.appendChild(verdict(exact));
    bounds.appendChild(document.createTextNode("  B at 300,001 gas "));
    bounds.appendChild(verdict(plus));
    bounds.appendChild(document.createTextNode(
      ". Inclusive at equality, one unit more fails. The full set, exact budget against one " +
      "wei more included, is 26 asserted checks in scripts/preview-live.py."));
    root.appendChild(bounds);
    root.dataset.state = "ready";
    root.setAttribute("aria-busy", "false");
  }

  async function start() {
    root.dataset.state = "loading";
    root.setAttribute("aria-busy", "true");
    root.innerHTML = "";
    root.appendChild(el("p", "judge-note", "Reading the policy from Atlantic, one batched read-only request..."));
    try {
      render(await load());
    } catch (err) {
      // The public RPC is rate limited and occasionally slow. Say so,
      // keep the failure visible, and offer the retry instead of
      // showing stale or invented numbers.
      root.innerHTML = "";
      root.appendChild(el("p", "judge-error",
        "The chain could not be read just now (" + err.message + "). The public Atlantic RPC is " +
        "rate limited; nothing on this panel is cached or guessed, so there is nothing honest " +
        "to show until it answers."));
      var retry = el("button", "judge-refresh", "Try again");
      retry.addEventListener("click", start);
      root.appendChild(retry);
      root.dataset.state = "error";
      root.setAttribute("aria-busy", "false");
    }
  }

  start();
})();
