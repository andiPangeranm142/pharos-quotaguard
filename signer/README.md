# signer: send a sponsored 0x53 transaction with your own account

A reviewer with a fresh Atlantic account should not need us, our keys, or
a hosted service to find out whether this policy sponsors a call. This
folder is that path. Browser wallets cannot sign a raw type 0x53 digest
through the standard provider API, and ethers, viem, and web3.js do not
know the type, so the envelope is encoded and signed here and handed to
the node as raw bytes.

```sh
npm --prefix signer install
npm --prefix signer test
```

The test needs Foundry (`anvil`, and `forge` if the contracts are not
built yet) and nothing else. It runs the real compiled QuotaPolicy,
Counter, and test mock registry on a disposable local chain with a dummy
key, and sends nothing to Atlantic.

## Dry first, always

```sh
PHAROS_SENDER_PRIVATE_KEY=0x... node signer/send-sponsored.mjs \
  --payer 0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD \
  --to 0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d \
  --data 0x5c36b186 --gas-limit 250000 --max-fee-gwei 1.2 \
  --payer-data 0x<the 384 voucher bytes your campaign backend issued you>
```

Without `--broadcast` the tool reads the chain, checks the payer's
registry cap, lock, and pending exit, asks the payer contract's own
`preview()` about the exact context, signs locally, decodes the envelope
back field for field with the sender recovered from the signature, prints
a JSON report, and sends nothing. Signed raw bytes appear only with
`--show-raw`, because a signed transaction is a bearer object.

That is FairSharePolicy, the contract this entry stands on. It was funded
with 45 PROS at a 2 gwei registry cap, is unpaused, and finished its
fifteen-step evidence run at epoch 2 with 44.999204033 PROS locked and
Counter at 7 at the end of that run, 8 after the TargetedSponsor proof
below, and 49 after the forty-six-step campaign 1 draw by five
disclosed team test wallets, and 50 after one independent outside tester, Maskur,
drew on campaign 1 from a wallet of his own through this signer path,
locked 44.994981624 PROS and campaign 1 enrolled 6 of 100 in epoch 1, so the answer depends on the voucher and the epoch exactly
as the fifteen evidence receipts show: inside its floor in the current
epoch it answers ALLOW with the split named, and a revoked or stale
voucher is refused by name rather than dressed up as a send. The earlier
QuotaPolicy at `0x8384f2dCf2FE98a589869c5216DF1AF660b9ac05` takes the same
command without `--payer-data`, 200,000 gas, and a rule for your account
instead of a voucher; that predecessor alone is paused with 0 locked, kept
as predecessor and fallback.
The tool reads which policy answered from the shape of the preview itself,
ten words or six, and refuses a shape it does not know.
`--allow-decline` records decline evidence on purpose and tells you that
an included decline charges its gas to you. The same command against a
funded, unpaused payer that has a rule for your account answers ALLOW
with the exact worst-case reservation, and `--broadcast` then sends it,
prints the node hash, and waits for the receipt.

## Your own policy, funded by you

You do not need our deployment to judge the whole path on a payer of your
own. Deploy your own policy with `docs/DEPLOY_YOUR_OWN.md`, read
`docs/CAP_AND_WATER_LEVEL.md` before choosing a cap (the short version: the registry water level is 20
PROS per gwei of cap, the live base fee is 1 gwei, so a 2 gwei cap and a
41 PROS lock is the credible team-funded shape, not the 20 gwei and 410
PROS the earlier policy's evidence plan uses, and FairShare itself is
deployed at that 2 gwei cap), create a campaign or give your fresh account
a sender rule, lock, unpause, and point `--payer` at your contract. The
sender account must already exist on chain, so fund it once from the
faucet even though the sponsor pays the gas; a declined transaction is
charged to the sender, which is another reason it needs a balance.

Three trust boundaries sit behind a FairShare voucher, stated plainly.
The campaign signer can advance its campaign epoch without the owner, so
a campaign commitment bounds reservations per epoch, not a lifetime total
across epochs, and a signer key deserves the same care as that power
implies. Locked funds are custodial with the owner: exit and sweep are
owner calls, and claim proceeds go to the owner even when another account
funded the payer through `lockFor`. The floor is accounting, not a
solvency proof: `willPay` does not read the locked balance, so the
operator must sum commitments across every campaign and every epoch that
may run and keep that total inside the lock.

## Arguments

| Argument | Meaning |
| --- | --- |
| `--payer`, `--to`, `--gas-limit` | Required. The sponsor contract, the target, the gas limit you sized from an estimate |
| `--max-fee-gwei` or `--max-fee-wei` | Required, no default on purpose: the fee you sign is the quota you reserve, `gasLimit` times `maxFeePerGas`. Wei form exists for exact boundaries |
| `--data`, `--payer-data`, `--value-wei` | Calldata, opaque payer data, call value. Defaults `0x`, `0x`, 0 |
| `--priority-gwei`, `--nonce` | Defaults 0 and the pending nonce read from the chain |
| `--rpc`, `--registry` | Default Atlantic and its SponsorRegistry. A chain other than 688689 refuses |
| `--expect-sender` | Refuse unless your key derives exactly this address |
| `--allow-decline`, `--allow-unfunded`, `--no-preview` | Each one is a deliberate, labelled step past a refusal, never a default |
| `--show-raw`, `--broadcast` | Print the signed bytes; actually send |

Your key comes only from `PHAROS_SENDER_PRIVATE_KEY` in your environment.
Never an argument, because arguments land in shell history and process
lists; never a file this tool chooses; never printed; redacted out of
errors. Testnet only, and use an account you can afford to have on a
testnet forever.

## What is vendored, and what is ours

`sponsored_tx.js` is the challenge organizers' starter kit encoder
(`lib/sponsored_tx.js`, Apache-2.0), code unmodified, with an attribution
header as the only change. The envelope is the one place where a
hand-rolled variant buys nothing and risks a node rejection, so it is
kept byte for byte and credited rather than rewritten and claimed.
`send-sponsored.mjs`, the refusals, the preview path, and the tests are
QuotaGuard's own.

## Proven, and not proven

Proven by `npm --prefix signer test`, 30 checks: the willPay selector
derived from the signature equals `0x1e0cf379`; the envelope round trips
every field including non-empty `payerData` and a 1 wei value, with the
sender recovered; missing key, key-as-argument, missing fee, wrong
expected sender, and wrong chain all refuse before signing; against the
real policy on a local chain, PAUSED declines by name, decline evidence
is labelled sender-pays, an unfunded dry run is allowed and labelled,
ALLOW carries the exact reservation, one gas above the cap declines as
GAS_CAP_EXCEEDED, a fee one wei above the registry cap refuses,
and broadcasting with 0 locked refuses. Against the real FairSharePolicy,
a backend voucher in `--payer-data` dry-runs to ALLOW with the floor and
surplus split named honestly: the two policies answer `preview()` with
six and ten words, the shape is read from the answer itself, and an
unknown shape refuses instead of being guessed at. The same envelope
without its voucher declines as VOUCHER_MALFORMED.

Proven on Atlantic by the evidence run, not by this tool alone: fifteen
steps through FairShare as payer, predictions first. Also proven on
Atlantic from this CLI itself, against the organizer's TargetedSponsor,
which has no QuotaGuard-shaped `preview()` and therefore takes
`--no-preview` on purpose, judged first from `sponsoredTarget(Counter)`,
`sponsoring()`, the registry lock and cap, and a `willPay` simulation:

```sh
PHAROS_SENDER_PRIVATE_KEY=0x... node signer/send-sponsored.mjs \
  --no-preview \
  --payer 0x78e4F60a08118F57b63f063bAC296cC38a4adA66 \
  --to 0x3744bbab9ca9c3aa6d365468f3b9e6e64901ba5d \
  --data 0x5c36b186 --gas-limit 67308 --max-fee-gwei 10
```

That dry run signed hash
`0x7114102613a0c8f17d4e1f00950f5aac78b269e9132cb90b8c41f31bf876cf11`,
and broadcasting the identical envelope landed status `0x1` at
block 34,602,638, 43,015 gas at the 1 gwei base fee, sender delta exactly
0 wei, Counter 7 to 8. The same envelope aimed at a target outside that
allowlist landed status `0x0` in
`0x10a87c8410720ea18a25bbb08fe25c1bd87a384bb9789fe457080d1199f44f15`,
the sender bearing the included decline fee. Predictions,
fetched receipts, and the honest scope of that contract, per-target
sponsorship only because selector, value, and `payerData` are ignored by
it, are in `evidence/targeted-sponsor.json`. Not proven here: an
admissible Atlantic broadcast from this CLI through FairShare itself,
whose fifteen evidence receipts came from the scripted evidence runner
and whose forty-six campaign 1 receipts came from
`signer/campaign1-draw.mjs` beside this CLI. That runner is kept as the
record of the draw: predictions fsynced before broadcast, hashes
recorded before sending, key files named by environment variables
outside the repository, and the five senders disclosed team test
wallets, not outside users; the one outside tester, Maskur, beside that draw is
`evidence/outside-user.json`. The TargetedSponsor audit beside the
allowlist proof, one predicted transaction paying for a guaranteed
revert at a sender-chosen tip, is
`evidence/targeted-sponsor-revert.json`. Anvil does not
implement the Pharos 0x53 type, so the broadcast test asserts the node
rejection is surfaced exactly and no receipt is claimed. Admission on
Atlantic also depends on the node-side water level, which no contract
read can promise; if the node refuses, this tool prints the exact
refusal once and retries nothing behind your back.
