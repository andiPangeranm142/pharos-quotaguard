# Choosing a registry cap: the water level, in numbers

The single most expensive decision a sponsor makes on Pharos Atlantic is
not a quota. It is the SponsorRegistry gas-price cap, because the lock a
payer must hold before the node admits even one sponsored transaction
scales linearly with that cap, and the numbers are large. This page
derives the level from the published rule, separates what is fact from
what is inference, and ends with a cap and a lock we can defend. Every
chain value in the snapshot table below was read read-only from Atlantic
(chain ID 688689) at block 34,431,682 on 12 Dec 2026, with the FairShare
row read at block 34,434,091 the same day; the commands to read them again
are at the end. Those rows are a labelled snapshot from before FairShare
was funded, not its standing state. FairShare was then funded with 45
PROS, unpaused, and finished its fifteen-step evidence run at epoch 2 with
44.999204033 PROS locked and Counter at 7. Campaign 1 carries its own
forty-six-step sponsored draw beside it, five disclosed team test
wallets, ending locked 44.995096516 PROS, campaign 1 enrolled 5 of 100
in epoch 1, Counter 49. One independent outside tester, Maskur, then drew on campaign 1 from a wallet of his own, Counter 50, enrolled 6 of 100, locked 44.994981624 PROS, sender delta exactly 0 (`evidence/outside-user.json`).

## The rule, as published

The challenge starter kit states the rule in two places, and they agree.
`SPONSOR_POLICY_NOTES.md`: the water level is the block maximum
transaction count times the per-transaction gas limit times the payer's
`maxGasPrice`, a payer below it cannot sponsor anything, at a 10 gwei cap
this is about 200 PROS, and the public sponsors use 20 gwei. The kit's
sponsored-transaction guide gives the same formula, adds that a 20 gwei
cap needs about 400 PROS, explains why (a payer must be able to cover a
full block of sponsored transactions at its own cap before any of its
transactions are admitted, which is what lets execution skip
per-transaction balance checks and keeps sponsored transactions
parallel), and says plainly: ask the chain team for the exact block
parameters. A transaction below the level is refused before inclusion
as `TX_SPONSOR_BELOW_WATER_LEVEL`, one above the cap as
`TX_SPONSOR_GASPRICE_TOO_HIGH`. Neither is a policy decision, and
neither leaves a receipt.

## Fact and inference, labelled

| Claim | Standing |
| --- | --- |
| Water level equals max transactions per block times max gas per transaction times the payer cap | Fact, published by the organizers in the starter kit |
| About 200 PROS at 10 gwei, about 400 PROS at 20 gwei | Fact as published approximations; the word about is theirs |
| The product of the two block parameters is 20,000,000,000 gas | Arithmetic on the published figures: 200 PROS is 2 times 10^20 wei, divided by a 10 gwei cap (10^10 wei) is 2 times 10^10 gas. Exact only if 200 is exact |
| The parameters are 1,000 transactions per block and 20,000,000 gas per transaction | Inference, well supported but not published as a pair. The kit does publish a per-frame gas limit of at most 20,000,000, and 1,000 times 20,000,000 is exactly the product above. Other pairs multiply to the same product, and for sizing a lock only the product matters |
| Block gas limit on Atlantic is 1,000,000,000 | Fact, read at blocks 34,431,682, 34,431,582, 34,430,682, and 34,421,682. It is not the water-level product, so do not size a lock from the block gas limit |
| SponsorRegistry exposes no water-level or chain-config getter | Fact for the names tried: `waterLevel`, `waterLevelOf`, `maxTxPerBlock`, `maxTransactionsPerBlock`, `perTxGasLimit`, `maxGasLimitPerTx`, `chainConfig`, `getChainConfig`, `blockTxLimit`, and `txGasLimit` all revert. The registry at `0x6971878d08a820dcd2ac83a879752788ade4f6c5` is 268 bytes of runtime, a thin front for node-side state, so admission is a node rule, not a contract read |
| The organizer ChallengeSponsor holds 409.995135846 PROS at a 20 gwei cap | Fact, read at block 34,431,682: locked 409995135846000000000 wei, cap 20000000000 wei. A 410 PROS lock against a 400 PROS level is the organizers' own sizing, and it corroborates the product above |
| Snapshot at block 34,431,682: the earlier QuotaPolicy holds 0 at a 20 gwei cap, paused, Counter count 1, withdraw delay 256 blocks | Fact, snapshot at that block. The predecessor still stands paused with 0 locked |
| Snapshot before funding, at block 34,434,091: FairSharePolicy at `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD` holds 0 at a 2 gwei cap, paused, two campaigns configured, withdraw delay 256 blocks | Fact, snapshot read at that block on 12 Dec 2026 (`deployments/atlantic-2026-12-12.json`). The cap was set before any lock, in its own receipt, which is the order this page recommends. This snapshot predates the 45 PROS lock and the unpause |
| Base fee is 1 gwei and `eth_gasPrice` says 10 gwei | Fact, same block, and base fee was 1,000,000,000 wei at all four sampled blocks spanning 10,000 blocks. Our kata receipts settled at an effective 1 gwei (`evidence/receipts.json`), so the 10 gwei figure is a suggestion, not the price |

One more observation, kept out of the table because we cannot re-verify
it from this repository: a participant sponsor was read on 11 Dec 2026
holding about 20.05 PROS at a 1 gwei cap and sponsoring real
transactions, which is exactly the 20 PROS level in the table below plus
a small buffer. Treat it as supporting colour, not as a citation. The
table stands on the published rule and the organizer lock alone.

## The table

Water level equals 20,000,000,000 gas times the cap, which is 20 PROS
per gwei of cap.

| Registry cap | Water level | Lock to ask for | What the cap buys and costs |
| --- | --- | --- | --- |
| 1 gwei | 20 PROS | 20.5 to 21 PROS | Cheapest possible, and fragile: the cap equals today's base fee, so any base-fee rise, or any priority fee at all, puts every honest envelope above the cap |
| 2 gwei | 40 PROS | 41 PROS | Twice the live base fee of headroom for a tenth of the 20 gwei lock. The credible self-funded choice |
| 5 gwei | 100 PROS | 102.5 to 105 PROS | Comfortable fee headroom, still fundable by a team rather than only by an organizer |
| 10 gwei | 200 PROS | 205 to 210 PROS | Matches the `eth_gasPrice` suggestion, which is ten times the price receipts actually settle at |
| 20 gwei | 400 PROS | 410 PROS | What the public sponsors and our earlier QuotaPolicy use. Maximum headroom, and in practice only the organizer can fund it |

The buffer above the level is not decoration. Approved transactions
settle `gasUsed` times the effective price out of the lock, so a lock
sized exactly at the level falls below it with the first sponsored
transaction. The fees themselves are tiny at a 1 gwei base fee, roughly
0.0002 PROS for a 200,000 gas call that uses it all, so even 1 PROS of
buffer covers thousands of calls. The larger buffers in the table are
insurance against the word about in the published parameters, not
against fees: about 2.5 percent, which is exactly the margin the
organizers themselves locked at 20 gwei (410 against a 400 level). A
team that wants more margin against parameter rounding can lock 45 PROS
at a 2 gwei cap for the price of 4 testnet PROS, but 41 is the defensible
ask, and an ask that matches the organizers' own sizing is easier to
grant than one padded without a reason.

## The fee you sign is a separate lever, and it is the quota lever

The registry cap bounds admission. The `maxFeePerGas` in your envelope
bounds what the policy reserves: `gasLimit` times `maxFeePerGas`, whole,
whether the gas is used or not. Signing at the `eth_gasPrice` suggestion
of 10 gwei when the base fee is 1 gwei reserves ten times the quota for
the same call and buys nothing, because settlement is at the effective
price either way. Our own kata receipts prove the settlement price:
34,266 gas, 34,266,000,000,000 wei, 1 gwei effective. Sign close to the
base fee with honest headroom, size `gasLimit` from an estimate, and a
0.01 budget covers an order of magnitude more real calls than the same
budget signed at the suggestion. `signer/send-sponsored.mjs` has no
default fee for exactly this reason: the fee is a decision, and it
refuses to make it silently.

Two boundaries in the earlier policy's scripted evidence run sign high
fees on purpose, 10 gwei steps and one 18 gwei step that spends a budget
remainder to the exact wei under a 20 gwei cap. That is boundary evidence,
not a recommendation, and it is the honest reason that contract keeps its
20 gwei cap as the fallback: lowering it would not make the policy better,
it would make its exact-wei evidence plan un-runnable as written. FairShare
was designed the other way around. Its campaign amounts were sized from
250,000 gas envelopes signed at 1.2 gwei, with one 1.8 gwei straddle, so
every boundary is reachable exactly under a 2 gwei cap, and the voucher fee
ceiling stops a user quoting ten times the base fee in the first place.
Anyone adopting either policy should price the cap first and size the
amounts under it, which is what the SDK planner does.

## Recommendation, stated as numbers

- **Adopting QuotaGuard with your own funds: cap 2 gwei, lock 41 PROS.**
  40 PROS of level, 1 PROS of buffer at the same 2.5 percent margin the
  organizers used, twice the live base fee of envelope headroom, and
  sign at or below 2 gwei. That buffer covers thousands of calls of
  fees at a 1 gwei base fee; lock 45 only if you want extra margin
  against the published parameters being rounded.
- **Cap 1 gwei only if 20 PROS is a hard ceiling**, and accept that a
  base-fee move stops sponsorship until the cap and the lock both rise.
- **FairShare on Atlantic, the contract this entry stands on: 2 gwei cap
  set on chain before any lock, 41 PROS requested through `lockFor`, 45
  PROS locked by the organizer** for
  `0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`. 40 PROS of level, the ask
  carried 1 PROS of buffer at the organizers' own 2.5 percent margin, and
  the lock that landed carries 5. The fifteen-step evidence run then drew
  exactly 795,967,000,000,000 wei of sponsor fees, leaving 44.999204033
  PROS locked, and the campaign 1 draw drew 4,107,517,000,000,000 wei
  more, leaving 44.995096516 PROS locked, and the outside tester, Maskur, drew 114,892,000,000,000 wei more, leaving 44.994981624 PROS locked. The runner refuses to start below 40.2 PROS, so a lock
  between 40 and 40.2 would have needed the exact water level from the
  chain team first; 45 keeps that theoretical.
- **A lock is admission room, not a solvency proof for the floors.**
  `willPay` does not read the locked balance. Floor and surplus amounts
  are accounting inside the policy, so the operator must sum commitments
  across every campaign and every epoch that may run against the lock.
  That sum matters because a campaign signer can advance its campaign
  epoch without the owner: a commitment bounds one epoch, not a lifetime
  total. Custody is separate again: exit and sweep are owner calls, and
  claim proceeds go to the owner even when another account supplied the
  lock through `lockFor`, so whoever funds a payer is trusting the owner
  key with those funds.
- **The earlier QuotaPolicy: 20 gwei, about 410 PROS if the organizer
  would rather fund the contract already read**, the same sizing as
  ChallengeSponsor, because its scripted twelve-step evidence run signs up
  to 18 gwei to hit an exact budget remainder. It stays deployed and paused
  as the predecessor and fallback. Ten times the lock for the plainer
  policy is exactly the comparison this page exists to make visible.
- **Whatever the cap, set it before locking, lock second, unpause
  last**, and read `lockedBalanceOf`, `maxGasPriceOf`, and
  `withdrawalOf` back before the first sponsored transaction. Raising a
  cap after locking raises the level under a lock that may no longer
  cover it.

## Read it yourself

```sh
RPC=https://atlantic.dplabs-internal.com
REGISTRY=0x6971878d08a820dcd2ac83a879752788ade4f6c5
cast call $REGISTRY "lockedBalanceOf(address)(uint256)" \
  0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD --rpc-url $RPC
cast call $REGISTRY "maxGasPriceOf(address)(uint256)" \
  0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD --rpc-url $RPC
cast call $REGISTRY "maxGasPriceOf(address)(uint256)" \
  0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05 --rpc-url $RPC
cast call $REGISTRY "lockedBalanceOf(address)(uint256)" \
  0xfa219F1493D5ee63cEbC266327E40F0A299D431B --rpc-url $RPC
cast block latest --field baseFeePerGas --rpc-url $RPC
cast gas-price --rpc-url $RPC
```

No key, no account, nothing sent. If the base fee or the organizer lock
has moved since block 34,431,682, the table's arithmetic still holds and
the recommendation should be re-read against the new base fee, because
the cap is priced in headroom over that fee, not in gwei for their own
sake.
