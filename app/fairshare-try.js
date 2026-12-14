// FairShare try-it bench: one click, one read-only eth_call, the deployed
// bytecode answers. No wallet, nothing signed, no transaction, and no rule
// reimplemented here: each button changes exactly one thing about B's real
// standing voucher or the context around it, sends preview() to the policy
// on Atlantic, and prints whatever the contract returns, ALLOW or the
// decline reason, with the amounts it computed. The labels name the change,
// never the expected answer, because the answer is live state: if the
// epoch advances or B spends floor, the same click honestly answers
// differently, and that is the point of asking the chain instead of
// printing a table. The full boundary set, exact remainder included, stays
// in scripts/preview-fairshare-live.py.
//
// This file is separate from fairshare-live.js on purpose: the panel that
// already works is not touched, and removing this bench is removing one
// script tag, one card, and this file.
(function () {
  "use strict";
  var RPC = "https://atlantic.dplabs-internal.com";
  var CHAIN_ID = 688689n;
  var POLICY = "0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD";
  var COUNTER = "0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d";
  var B = "0xF1C34f4df48bB3AB8042c82EB1Da99878790CeBa";
  var C = "0x25ABFC5767Fd6985460e1E627da3Afe282CFbE4d";
  // B's fresh-epoch standing voucher, the same 384 public sender-bound
  // bytes the live panel previews: campaign 2, epoch 2, Counter.ping(),
  // at most 300,000 gas and 2 gwei. A voucher is not a key.
  var VOUCHER_B = "0x0000000000000000000000000000000000000000000000000000000000000002000000000000000000000000f1c34f4df48bb3ab8042c82eb1da99878790ceba0000000000000000000000003744bbab9ca9c3aa6d365468f3b9e6e64901ba5d5c36b1860000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000020000000000000000000000000000000000000000000000000000000000000001000000000000000000000000000000000000000000000000000000000000000300000000000000000000000000000000000000000000000000000000000493e000000000000000000000000000000000000000000000000000000000773594000cc1632d0086c3384c525c00f9cb62b7b093e12965074b734703f5a7d86884c35fa2e8231abfeab3d52db9745de862159a19544a27d8faab36a4f183741e1bbf000000000000000000000000000000000000000000000000000000000000001b";
  var PREVIEW = "0xa48ae969";
  var PING = "0x5c36b186";

  var root = document.getElementById("fairshare-try");
  if (!root) return;
  var result = document.getElementById("try-result");
  var buttons = Array.prototype.slice.call(root.querySelectorAll("[data-try]"));
  if (!result || !buttons.length) return;

  function word(v) { return BigInt(v).toString(16).padStart(64, "0"); }
  function addrWord(a) { return a.slice(2).toLowerCase().padStart(64, "0"); }
  function tail(hexBytes) {
    var h = hexBytes.slice(2);
    return word(h.length / 2) + (h ? h.padEnd(Math.ceil(h.length / 64) * 64, "0") : "");
  }
  function wordsOf(hex) {
    var h = hex.startsWith("0x") ? hex.slice(2) : hex, out = [];
    for (var i = 0; i + 64 <= h.length; i += 64) out.push(h.slice(i, i + 64));
    return out;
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

  // One signature byte flipped: the last byte of r, inverted by one bit.
  function forgedVoucher() {
    var bytes = VOUCHER_B.slice(2).match(/../g);
    bytes[9 * 32 + 31] = (parseInt(bytes[9 * 32 + 31], 16) ^ 1)
      .toString(16).padStart(2, "0");
    return "0x" + bytes.join("");
  }

  // Every case is the standing voucher in the standing context, with the
  // one named change. Nothing else moves between clicks.
  var CASES = {
    standing: { sender: B, to: COUNTER, gas: 250000n, fee: 1200000000n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, unchanged" },
    ceilings: { sender: B, to: COUNTER, gas: 300000n, fee: 2000000000n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, unchanged" },
    fee: { sender: B, to: COUNTER, gas: 250000n, fee: 2000000001n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, unchanged" },
    gas: { sender: B, to: COUNTER, gas: 300001n, fee: 1200000000n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, unchanged" },
    borrowed: { sender: C, to: COUNTER, gas: 250000n, fee: 1200000000n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, presented by C" },
    target: { sender: B, to: POLICY, gas: 250000n, fee: 1200000000n,
      payer: VOUCHER_B, payerNote: "B's standing voucher, unchanged" },
    forged: { sender: B, to: COUNTER, gas: 250000n, fee: 1200000000n,
      payer: forgedVoucher(), payerNote: "B's voucher, one signature byte flipped" },
    empty: { sender: B, to: COUNTER, gas: 250000n, fee: 1200000000n,
      payer: "0x", payerNote: "empty payerData, no voucher at all" },
  };

  // The exact 8-field context the node would build from a signed 0x53
  // transaction carrying the voucher in payerData.
  function previewData(c) {
    var callElem = addrWord(c.to) + word(0) + word(0x60) + tail(PING);
    var calls = word(1) + word(0x20) + callElem;
    var payer = tail(c.payer);
    var head = 8 * 32;
    return PREVIEW + word(0x20) + word(CHAIN_ID) + addrWord(c.sender) +
      word(0) + word(c.gas) + word(c.fee) + word(0) + word(head) +
      word(head + calls.length / 2) + calls + payer;
  }

  function decode(hex) {
    var w = wordsOf(hex), reason = "";
    for (var i = 0; i < 64; i += 2) {
      var b = parseInt(w[1].slice(i, i + 2), 16);
      if (b) reason += String.fromCharCode(b);
    }
    var n = w.map(function (x) { return BigInt("0x" + x); });
    return { allowed: n[0] !== 0n, reason: reason, upfront: n[2],
      fromFloor: n[3], fromSurplus: n[4], floorLeft: n[5],
      surplusSenderLeft: n[6], bucketLeft: n[7], transactions: n[8],
      enrolled: n[9] !== 0n };
  }

  function who(address) {
    if (address === B) return "B";
    if (address === C) return "C";
    if (address === COUNTER) return "Counter";
    if (address === POLICY) return "the policy itself";
    return address;
  }

  function render(label, c, block, ms, p) {
    result.innerHTML = "";
    var head = el("p");
    head.appendChild(el("strong", null, label + ". "));
    head.appendChild(el("span", "fs-verdict " + (p.allowed ? "allow" : "deny"),
      p.allowed ? "ALLOW" : "DENY " + p.reason));
    head.appendChild(document.createTextNode(
      " Answered by the deployed bytecode at Atlantic block " +
      Number(block).toLocaleString("en-US") + ", " + ms +
      " ms round trip, one read-only eth_call. No wallet, no signature " +
      "from you, no transaction, and chain state cannot change."));
    result.appendChild(head);
    result.appendChild(el("p", "judge-note",
      "Asked: sender " + who(c.sender) + " calls ping() on " + who(c.to) +
      ", " + Number(c.gas).toLocaleString("en-US") + " gas at " +
      units(c.fee, 9) + " gwei, payerData is " + c.payerNote + "."));
    if (p.allowed) {
      result.appendChild(el("p", null,
        "Worst case reserved " + native(p.upfront) + ": " +
        native(p.fromFloor) + " from B's guaranteed floor and " +
        native(p.fromSurplus) + " from shared surplus. Before this call " +
        "the floor had " + native(p.floorLeft) + " left, B's surplus cap " +
        native(p.surplusSenderLeft) + ", B's bucket " +
        native(p.bucketLeft) + ", with " + p.transactions.toString() +
        " transaction" + (p.transactions === 1n ? "" : "s") +
        " already used this epoch and B " +
        (p.enrolled ? "enrolled" : "not enrolled yet") + "."));
    } else if (p.upfront === 0n && p.floorLeft === 0n) {
      result.appendChild(el("p", null,
        "Declined before budget accounting, so the amounts the contract " +
        "returns read zero. Nothing was reserved and nothing was written; " +
        "a decline in this contract writes nothing by construction."));
    } else {
      result.appendChild(el("p", null,
        "Declined with the budget in view: floor left " +
        native(p.floorLeft) + ", B's surplus cap left " +
        native(p.surplusSenderLeft) + ", B's bucket left " +
        native(p.bucketLeft) + ", " + p.transactions.toString() +
        " transactions already used this epoch. Nothing was reserved."));
    }
  }

  function renderError(label, err) {
    result.innerHTML = "";
    result.appendChild(el("p", "judge-error",
      label + ": Atlantic could not be read just now (" + err.message +
      "). The public RPC is rate limited; nothing here is cached or " +
      "guessed, so click the case again in a moment."));
  }

  var busy = false;
  async function run(button) {
    if (busy) return;
    var c = CASES[button.getAttribute("data-try")];
    if (!c) return;
    var label = button.getAttribute("data-label") || button.textContent.trim();
    busy = true;
    buttons.forEach(function (b) { b.disabled = true; });
    root.setAttribute("aria-busy", "true");
    result.innerHTML = "";
    result.appendChild(el("p", "judge-note",
      label + ": asking the deployed contract on Atlantic..."));
    var started = performance.now();
    try {
      var resp = await fetch(RPC, { method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify([
          { jsonrpc: "2.0", id: 1, method: "eth_blockNumber", params: [] },
          { jsonrpc: "2.0", id: 2, method: "eth_call",
            params: [{ from: c.sender, to: POLICY, data: previewData(c) }, "latest"] },
        ]) });
      if (!resp.ok) throw new Error("RPC answered HTTP " + resp.status);
      var answers = await resp.json();
      if (!Array.isArray(answers)) throw new Error("RPC did not answer the batch");
      var byId = {};
      answers.forEach(function (a) { byId[a.id] = a; });
      [1, 2].forEach(function (id) {
        var a = byId[id];
        if (!a || a.error) {
          throw new Error(a && a.error ? a.error.message : "no answer from the RPC");
        }
      });
      render(label, c, BigInt(byId[1].result),
        Math.round(performance.now() - started), decode(byId[2].result));
    } catch (err) {
      renderError(label, err);
    } finally {
      busy = false;
      buttons.forEach(function (b) { b.disabled = false; });
      root.setAttribute("aria-busy", "false");
    }
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function () { run(b); });
  });
})();
