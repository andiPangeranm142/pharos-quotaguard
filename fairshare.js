// FairShare judge page logic. The same arithmetic as the contract and the
// SDK, in plain numbers a browser can show: budgets are counted in whole
// actions here because that is the unit a campaign is planned in, and the
// contract tests prove the wei-level arithmetic. This is a labelled
// simulation with sliders; the deployed contract itself is read live by
// fairshare-live.js in the panel above it, and the two never pretend to
// be each other.

"use strict";

const MAX_BUCKETS = 64;

/** 20 PROS per gwei of registry cap: 1,000 transactions per block times
 *  20,000,000 gas times the cap. */
function waterLevelPros(capGwei) {
  return 20 * capGwei;
}

function plan(users, guaranteed, surplusEach, surplusTotal) {
  let bucketCount = Math.min(MAX_BUCKETS, Math.ceil(users / 8));
  while (bucketCount > 1 && surplusTotal / bucketCount < surplusEach * 2) bucketCount--;
  const bucket = Math.ceil(surplusTotal / bucketCount);
  return {
    users, floor: guaranteed, surplusEach, bucket, bucketCount,
    guaranteedTotal: guaranteed * users,
    surplusTotal: bucket * bucketCount,
    total: guaranteed * users + bucket * bucketCount,
  };
}

/** One epoch, played in the order that breaks a shared pool: the quiet
 *  user enrolls with one action, every grinder then takes everything the
 *  rules allow, and the quiet user comes back. Returns what each side
 *  actually got, under FairShare rules and under a plain shared pool with
 *  the same total budget and the same per-user cap. */
function simulate(users, guaranteed, surplusEach, surplusTotal) {
  const p = plan(users, guaranteed, surplusEach, surplusTotal);
  const buckets = new Array(p.bucketCount).fill(p.bucket);
  const bucketOf = (i) => (i * 2654435761 >>> 8) % p.bucketCount;
  const spend = (i, floorLeft, surplusLeft) => {
    let got = 0;
    while (true) {
      if (floorLeft > 0) { floorLeft--; got++; }
      else if (surplusLeft > 0 && buckets[bucketOf(i)] > 0) {
        surplusLeft--; buckets[bucketOf(i)]--; got++;
      } else break;
    }
    return got;
  };
  let grinderActions = 0;
  let grindersServed = 0;
  for (let i = 1; i < users; i++) {
    const got = spend(i, p.floor, p.surplusEach);
    grinderActions += got;
    if (got > 0) grindersServed++;
  }
  // The quiet user's floor was never in the pool the grinders drew from.
  const quietFairShare = 1 + spend(0, p.floor - 1, p.surplusEach);

  // Same total, one shared pool, same per-user cap, first come first served.
  let pool = p.total - 1;
  const cap = p.floor + p.surplusEach;
  for (let i = 1; i < users && pool > 0; i++) pool -= Math.min(cap, pool);
  const quietSharedPool = 1 + Math.min(cap - 1, pool);

  return { plan: p, grinderActions, grindersServed, quietFairShare, quietSharedPool };
}

if (typeof module !== "undefined") module.exports = { waterLevelPros, plan, simulate, MAX_BUCKETS };

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const render = () => {
    const users = Number($("users").value);
    const guaranteed = Number($("guaranteed").value);
    const surplus = Number($("surplus").value);
    const cap = Number($("cap").value);
    $("users-out").textContent = users;
    $("guaranteed-out").textContent = guaranteed;
    $("surplus-out").textContent = surplus;
    $("cap-out").textContent = cap.toFixed(1) + " gwei";
    const r = simulate(users, guaranteed, 5, surplus);
    $("water").textContent = waterLevelPros(cap).toFixed(0) + " PROS";
    $("water-20").textContent = waterLevelPros(20).toFixed(0) + " PROS";
    $("commitment").textContent =
      `${r.plan.guaranteedTotal} guaranteed actions + ${r.plan.surplusTotal} shared = ${r.plan.total} at most, per epoch`;
    $("grinders").textContent =
      `${r.grindersServed} grinders took ${r.grinderActions} actions between them, everything the rules allow.`;
    $("quiet-fair").textContent = r.quietFairShare;
    $("quiet-pool").textContent = r.quietSharedPool;
    $("bar-fair").style.width = Math.min(100, r.quietFairShare / (guaranteed + 5) * 100) + "%";
    $("bar-pool").style.width = Math.min(100, r.quietSharedPool / (guaranteed + 5) * 100) + "%";
    $("verdict").textContent = r.quietFairShare >= guaranteed
      ? `The quiet user still gets every one of the ${guaranteed} actions she was promised. That is the whole product.`
      : "Something is wrong with this simulation; the contract tests are the authority.";
  };
  for (const id of ["users", "guaranteed", "surplus", "cap"]) $(id).addEventListener("input", render);
  render();
}
