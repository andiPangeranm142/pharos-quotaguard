# Deploy your own QuotaGuard, from a bare clone to ALLOW

This page is for a stranger with a fresh clone and no context. It has
two paths, in the order you should run them:

1. **Local, one command, nothing at stake.** A disposable Anvil chain
   (a local EVM, not Atlantic), your own policy deployed and configured
   through the real deploy script, every value read back and asserted,
   local test funds locked, the contract answering ALLOW and
   reason-coded DENYs, and the full exit cycle proven. CI runs this
   exact command, so the path cannot quietly rot.
2. **Atlantic Testnet, your wallets, your policy.** The same script and
   the same order, with the real SponsorRegistry and testnet funds,
   ending at the same preview() ALLOW against your own contract.

What neither path claims: a native type 0x53 sponsored receipt. Anvil
cannot produce one, and on Atlantic a sponsored transaction also needs
a registry lock large enough for the registry's own admission rules,
which are the registry's to state, not this contract's. preview()
ALLOW means the policy itself would approve that exact context; the
decision deliberately reads no balance, so the lock is a funding
requirement for real sponsored traffic, not an input to the answer.
The order below still locks first and unpauses last, because that is
the only safe order for a policy that will spend real funds.

**Which policy?** FairShare is the one this entry stands on, deployed on
Atlantic at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`, and its stranger
path is one command too:

```sh
bash scripts/deploy-fairshare-local.sh
```

That prices the registry cap from the water level (2 gwei and a 41 PROS ask
by default, `docs/CAP_AND_WATER_LEVEL.md`), sizes a campaign from users and
actions with the SDK planner, locks local test funds, unpauses, signs a real
backend voucher off chain, and gets ALLOW plus reason-coded DENYs from the
contract itself before the full exit cycle, 17 checks, CI on every push.
Your own numbers instead of the defaults, each stage timed on your
machine, 15 checks:

```sh
TEAM_USERS=40 TEAM_GUARANTEED=10 TEAM_CAP_GWEI=3 \
  bash scripts/second-team-local.sh
``` On
Atlantic the order is the one our own receipts show in
`deployments/atlantic-2026-12-12.json`: deploy paused with the registry,
chain, gas cap, and worst-case fee cap as constructor arguments, set the
registry cap before any lock, create the campaigns from the planner's
numbers rather than by hand, read every amount and commitment back, issue
vouchers with the SDK `issueVoucher` from a backend key separate from the
owner, lock second, unpause last. Three trust boundaries belong in that
setup, stated plainly. The campaign signer can advance a campaign epoch
without the owner, so a campaign commitment bounds reservations per epoch,
not a lifetime total across epochs. The owner is custodial over locked
funds: exit and sweep are owner calls, and claim proceeds go to the owner
even when another account funded the payer through `lockFor`. The floor is
accounting, not a solvency proof: `willPay` does not read the locked
balance, so the operator must sum commitments across every campaign and
every epoch that may run and keep that total inside the lock. FairShare on
Atlantic was funded with 45 PROS, is unpaused, and ended its fifteen-step
evidence run at epoch 2 with 44.999204033 PROS locked and Counter at 7.
Campaign 1 carries its own forty-six-step sponsored draw, five disclosed
team test wallets, ending locked 44.995096516 PROS, enrolled 5 of 100 in
epoch 1, Counter 49. One independent outside tester, Maskur, then drew on campaign 1 from a wallet of his own, Counter 50, enrolled 6 of 100, locked 44.994981624 PROS, sender delta exactly 0 (`evidence/outside-user.json`). A second team redeploying with its own numbers is
`scripts/second-team-local.sh`, timed stage by stage.
The rest of this page is the earlier QuotaPolicy in full, because its
allowlist shape is still the right tool for
a team that knows its senders, and because a fallback with no stranger path
is not a fallback.

## Path 1: local, one command (the earlier QuotaPolicy)

Prerequisites: Foundry (`forge`, `anvil`, `cast`), Python 3, git, and
curl. No Node packages, no account, no key of yours. The first run in a
clean clone needs network once, for the pinned forge-std submodule and
the pinned Solidity compiler; the script says so while it works.

```sh
bash scripts/deploy-your-own-local.sh
```

What happens, in order, with nothing taken on trust:

| Stage | What is deployed or asserted |
| --- | --- |
| Chain | Anvil on `127.0.0.1:18545` with chain ID 688689, so the policy's chain check sees the value it was configured for. Local and disposable, labelled that way in every line of output |
| Registry | The test mock SponsorRegistry, which enforces the full-exit and 256 block delay rules. Atlantic already has the real registry, so this step exists only locally |
| Policy | `script/Deploy.s.sol`, unmodified: QuotaPolicy plus a fresh Counter, sender rules for A and B, the Counter as the only target, `ping()` and `pingOrRevert(bool)` as its only selectors, the registry gas-price cap set, policy left paused |
| Read-back | Every configured value asserted from chain state: paused, epoch 1, both caps, registry cap 20 gwei with 0 locked, both rules to the wei, C unlisted, target and selectors allowed, a foreign selector refused, and preview() honestly answering PAUSED before funding |
| Funding | `fundAndLock()` with Anvil test funds, the lock read back exact, policy still paused, then and only then `setPaused(false)` |
| Judgement | The deployed contract's own preview(): B and A ALLOW with the exact worst-case reservation (`gasLimit * maxFeePerGas`), C denied as SENDER_NOT_ALLOWED, one gas above the cap denied as GAS_CAP_EXCEEDED, and usage still zero afterwards, because a preview writes nothing |
| Exit | `requestVaultExit()` takes the exact locked amount, 256 blocks are mined, `claimVaultExit()` returns everything to the owner, locked and pending both read back as zero |

The last line is exactly:

```text
DEPLOY YOUR OWN (LOCAL) PASSED
```

Make it yours without editing code. Every value the deploy script
accepts is read from the environment, and the assertions follow the
same values, so a changed budget is checked as your budget, not as the
default:

```sh
ACCOUNT_A_ADDRESS=0xYourSenderA \
ACCOUNT_B_ADDRESS=0xYourSenderB \
ACCOUNT_C_ADDRESS=0xAnyUnlistedAddress \
BUDGET_A_WEI=20000000000000000 \
BUDGET_B_WEI=5000000000000000 \
MAX_TRANSACTIONS_PER_EPOCH=10 \
MAX_GAS_LIMIT_PER_TX=300000 \
MAX_UPFRONT_COST_PER_TX_WEI=6000000000000000 \
VAULT_MAX_GAS_PRICE_WEI=20000000000 \
bash scripts/deploy-your-own-local.sh
```

preview() runs as `eth_call` from the sender address, so your A, B, and
C need no keys and no funds for this proof; only the deployer is fixed
to Anvil's well-known local test account, because it must hold Anvil
test funds. Two more knobs: `ANVIL_PORT=18546` if the default port is
taken, and `KEEP_ANVIL_RUNNING=true` to hold the chain open at the end
so you can call the printed addresses yourself with `cast` or the guard
(Ctrl-C stops it; add `PROVE_EXIT_CYCLE=false` if you want the lock
still in place while you poke at it).

If a stage fails, the script stops there and prints the expected and
actual values. The common causes are a taken port, caps and budgets
that leave no room for a ping at 10 gwei (the script names this), and a
clone without git, which cannot fetch the pinned submodule.

## Path 2: Atlantic Testnet, your own policy

Prerequisites: everything above, Node with npm for the guard, and
testnet wallets. The deployer needs Atlantic testnet funds for the
deployment, the configuration calls, and whatever you lock. A and B are
the senders you will sponsor; leave C unlisted on purpose so your deny
case stays provable. The deployer key is testnet-only and lives only in
your `.env`, which is never committed.

### Step 1: prove the path locally first

```sh
bash scripts/deploy-your-own-local.sh   # your A, B, C and your numbers
bash scripts/local-verify.sh            # the full suite, if you have not run it
```

Do not skip this. It is the same deploy script with the same values, so
a configuration mistake costs seconds here and real gas there.

### Step 2: your environment

```sh
cp .env.example .env
# Fill in, in .env:
#   PHAROS_RPC_URL=https://atlantic.dplabs-internal.com
#   DEPLOYER_PRIVATE_KEY=<your testnet-only deployer key>
#   ACCOUNT_A_ADDRESS, ACCOUNT_B_ADDRESS, ACCOUNT_C_ADDRESS
# Leave SPONSOR_REGISTRY_ADDRESS at the Atlantic registry
# (0x6971878d08a820dcd2ac83a879752788ade4f6c5) and COUNTER_ADDRESS
# empty for a fresh Counter, or set it to reuse a target you own.
# Uncomment any policy parameter you want away from the defaults.
set -a; source .env; set +a    # export, or forge never sees the values
forge test                     # expect: every test passing, 0 failed
```

The defaults are the live deployment's values and the reasoning for
each one is in the README and `docs/QUOTA_RULES.md`: 300,000 gas cap,
0.006 worst-case fee cap, budgets 0.02 and 0.01, 25 transactions per
epoch, 20 gwei registry cap. Size your budgets against what you will
actually lock; there is no aggregate cap, and that trust assumption is
stated rather than hidden.

### Step 3: deploy and configure, paused

```sh
forge script script/Deploy.s.sol --rpc-url $PHAROS_RPC_URL --broadcast --start-fresh
```

The script prints your QuotaPolicy and Counter addresses. It deploys
paused, sets both sender rules, the target, both selectors, and the
registry cap, and stops there. It never locks funds and never unpauses
unless you explicitly set `UNPAUSE=true`, which you should not do here.

One practical note from the live run: `forge script` can fail against
the public Atlantic RPC on a block query (`PARAM_VERIFY_ERROR`), and
that RPC is rate limited, so keep calls spaced and run things one at a
time. If that bites, the README's "Deploy your own" section carries the
same deployment as copyable `cast` commands with the same constructor
arguments and configuration calls; either path lands the same state,
and the local script above proves the script path end to end.

Record your addresses before going further:

```sh
export QUOTA_POLICY_ADDRESS=0xYourPolicy
export COUNTER_ADDRESS=0xYourCounter
```

### Step 4: read your configuration back

Never fund a policy you have only seen in a deploy log. These are
read-only calls; no key is involved:

```sh
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "paused()(bool)"
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "vaultStatus()(uint256,uint256,uint256,uint256,uint256)"
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "senderRules(address)(bool,uint256,uint256)" $ACCOUNT_B_ADDRESS
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "allowedTarget(address)(bool)" $COUNTER_ADDRESS
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "allowedSelector(address,bytes4)(bool)" $COUNTER_ADDRESS 0x5c36b186
```

Expect paused true, a vault of 0 locked with your registry cap and a
256 block withdraw delay, B's rule exactly as configured, and both
allowlist answers true. `0x5c36b186` is `ping()`; `0x3f8977bf` is
`pingOrRevert(bool)`.

### Step 5: the honest preview, before funding

```sh
npm ci --prefix guard   # once
node guard/src/preflight.mjs check \
  --from $ACCOUNT_B_ADDRESS --to $COUNTER_ADDRESS \
  --data 0x5c36b186 --gas-limit 200000 --max-fee-gwei 10
```

Expect DENY with reason PAUSED, and a non-zero exit code. That is your
contract telling the truth, not an error: the guard reimplements no
rule, it asks preview(), which shares one decision function with
willPay(). The guard reads `QUOTA_POLICY_ADDRESS` and `PHAROS_RPC_URL`
from the environment, which is why step 3 exported them; without them
it points at this repository's live deployment instead of yours.

### Step 6: lock funds, confirm, then unpause

Funding is a separate, explicit step, and the amount is your decision
against the registry's admission rules and the budgets you set. Either
the owner locks through the policy:

```sh
cast send --rpc-url $PHAROS_RPC_URL --private-key $DEPLOYER_PRIVATE_KEY \
  $QUOTA_POLICY_ADDRESS "fundAndLock()" --value <wei you choose to lock>
```

or whoever sponsors you locks for the policy directly in
SponsorRegistry with `lockFor(your policy address)`. Then read the lock
back and only unpause what you have seen funded:

```sh
cast call --rpc-url $PHAROS_RPC_URL $QUOTA_POLICY_ADDRESS "vaultStatus()(uint256,uint256,uint256,uint256,uint256)"
cast send --rpc-url $PHAROS_RPC_URL --private-key $DEPLOYER_PRIVATE_KEY \
  $QUOTA_POLICY_ADDRESS "setPaused(bool)" false
```

### Step 7: ALLOW, and the denies that make it mean something

```sh
# Clean B ping: expect ALLOW, exit code 0, worst-case reservation
# 200000 * 10 gwei = 2000000000000000 wei at the default numbers.
node guard/src/preflight.mjs check \
  --from $ACCOUNT_B_ADDRESS --to $COUNTER_ADDRESS \
  --data 0x5c36b186 --gas-limit 200000 --max-fee-gwei 10

# Unlisted C: expect DENY, SENDER_NOT_ALLOWED.
node guard/src/preflight.mjs check \
  --from $ACCOUNT_C_ADDRESS --to $COUNTER_ADDRESS \
  --data 0x5c36b186 --gas-limit 200000 --max-fee-gwei 10

# One gas above the default cap: expect DENY, GAS_CAP_EXCEEDED.
node guard/src/preflight.mjs check \
  --from $ACCOUNT_B_ADDRESS --to $COUNTER_ADDRESS \
  --data 0x5c36b186 --gas-limit 300001 --max-fee-gwei 10

# The whole picture in one snapshot:
node guard/src/monitor.mjs --once --senders $ACCOUNT_A_ADDRESS,$ACCOUNT_B_ADDRESS,$ACCOUNT_C_ADDRESS
```

That is the end of the deploy-your-own path: your policy, your rules,
your lock, judged by your contract. A real sponsored transaction is a
native type 0x53 envelope signed by the sender, which a browser wallet
cannot sign through the standard provider API; `live-evidence/` shows
how this repository scripts that run, dry by default, with every receipt
checked before the next step.

### Running it afterwards

- **New allowance period:** `advanceEpoch()`, one owner call, O(1) for
  every sender. Quotas do not refill by themselves; schedule this
  off-chain at whatever cadence your budgets assume.
- **Change a sender, target, selector, or limit:** the same owner calls
  the deploy script used, all emitted as events. Configuration can
  never restore used quota, because spend lives in separate slots.
- **Emergency stop:** `setPaused(true)`. Every preview and willPay then
  answers PAUSED and writes nothing.
- **Leave:** `requestVaultExit()` always takes the exact locked amount,
  `claimVaultExit()` after the 256 block delay forwards everything to
  the owner, and `sweep()` recovers anything sent directly to the
  policy. Nothing can be trapped, which the local script proves on
  every run.
- **Ownership:** two-step, `transferOwnership()` then
  `acceptOwnership()` from the new owner, so a typo cannot hand the
  policy to an address nobody controls.

## What is proven where

| Claim | Local script | Atlantic |
| --- | --- | --- |
| Deploy script lands the exact configuration | Asserted from chain state, every CI run | Your step 4 read-back; this repository's records are `deployments/atlantic-2026-12-12.json` for FairShare and `deployments/atlantic-2026-12-11.json` for this policy |
| Registry cap set before any lock | Asserted against the mock | Asserted live by `scripts/verify-claims.py` for this deployment |
| preview() ALLOW and reason-coded DENYs | Your contract, unpaused, after a local lock | Yours after step 6; FairShare is live and funded with its boundaries on chain and in labelled simulation in `scripts/preview-fairshare-live.py`; the predecessor stays paused with 0 locked, its boundaries in `scripts/preview-live.py` |
| Full exit cycle | Executed: exit, 256 blocks, claim, zero read back | The cycle is proven locally against a mock that enforces the registry rules. It has not been executed against the live FairShare lock, because FairShare is funded with 45 PROS, unpaused, and still standing at 44.995096516 PROS locked after the evidence run and the campaign 1 draw; the predecessor QuotaPolicy remains paused with 0 locked |
| Native 0x53 sponsored receipt | Impossible on Anvil, stated in the output | Complete on Atlantic through FairShare: 15 of 15 evidence steps finished, ending at epoch 2 with Counter at 7, recorded in `live-evidence/`, and forty-six campaign 1 steps by five disclosed team test wallets ending enrolled 5 of 100 in epoch 1 with Counter 49, recorded in `evidence/campaign1-draw.json` |
