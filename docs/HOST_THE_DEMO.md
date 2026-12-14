# Host the judge view, one command, no CDN

```sh
bash docs/host-demo.sh
```

That builds a self-contained `demo-dist/` and serves it at
`http://127.0.0.1:8000`. `bash docs/host-demo.sh --build-only` stops
after the build, and the folder can be handed to any static host exactly
as it stands: eight files, no build settings, no environment variables,
no server code, no key anywhere near it.

## What the page is

The first panel needs no wallet. It reads the whole policy from Atlantic
in one batched read-only request when the page loads: pause flag and
locked balance first, block, epoch, both policy caps, registry cap and
vault, target and selectors, Counter count, the rule and usage of
senders A, B, and C, and the deployed contract's own `preview()` answers
beside each sender, LIVE against real state and SIMULATION with the pause
slot cleared inside a single `eth_call`, labelled so the two can never be
confused. No rule is reimplemented in JavaScript, nothing is cached, and
if the RPC does not answer the panel says so and offers a retry instead
of showing numbers it does not have. Below it, a wallet half reads your
own rule and usage and previews a sponsored ping. The page never signs
and never asks for a key, because a browser wallet cannot sign a raw
0x53 digest; `signer/` is that half, on your own machine. The second
page, `fairshare.html`, is the contract this entry stands on: a live panel
reading the deployed FairSharePolicy
(`0xFB7f96866Fc73392a7F720Bb42783Cdb91ACDBaD`) in one batched read-only
request, pause flag, vault, both campaigns and commitments, the standing
of A, B, and C, and the contract's own preview() for a real standing
voucher, LIVE beside a labelled SIMULATION, a one-click bench under it
where each button sends one read-only `eth_call` to the deployed
`preview()` with one named change to that voucher or its context and
prints the ALLOW or decline reason the bytecode returns, and under that
a labelled slider simulation of the floor and surplus split. Both pages link to each
other, and the index page names the earlier QuotaPolicy as predecessor and
fallback rather than letting two contracts compete for the reader. The build fails
if either page names a local file the folder does not contain.

## The CDN question, checked rather than assumed

`app/index.html` as it sits in the repository loads one external asset:
the ethers UMD bundle from a public CDN, for the wallet half only.
`app/judge.js`, the whole judge view, imports nothing: plain `fetch`,
`BigInt`, and ABI encoding written out in the file, so the panel a
reviewer judges first cannot die with a CDN even in the repository copy.
There are no external styles, fonts, images, or analytics anywhere in
`app/`. The only other URLs in the code are the Atlantic RPC the page
reads and the explorer it links to, which are data, not assets.

`docs/host-demo.sh` removes even that one dependency for a hosted copy.
It copies `app/` untouched, vendors the same ethers UMD bundle from this
repository's own installed dependencies (`signer/`, `sdk/`, or `guard/`,
installing the signer dependencies once if the clone has none), rewrites
exactly one script tag to the local file, and then fails the build if
any loading tag in the result still points at an `http` or `https`
asset. `app/` itself is never modified by the script.

## Hosting notes that actually matter

- **Serve it, do not open the file.** Browser wallets often refuse
  `file:` origins, and the wallet half will look broken for a reason
  that has nothing to do with the policy.
- **HTTPS on a public host.** The page reads an HTTPS RPC; a plain HTTP
  page is fine locally, and an HTTPS page reading HTTPS is fine
  anywhere, but mixed content rules punish the reverse.
- **The public RPC is rate limited.** The judge view makes one batched
  request on load and one per manual re-read, on purpose. If a host or a
  reviewer network is throttled, the panel shows the error and a retry
  button; it never falls back to stale or invented numbers.
- **Nothing to configure per deployment in the judge view copy** beyond
  what `app/` already names. If a deployment ever changes, the addresses
  in `app/` change in the repository first and this script rebuilds the hosted
  copy from them, so the hosted page can never quietly point at a
  retired contract while the repository points at the real one.
- **`demo-dist/` is disposable.** It is a build output of `app/` plus a
  vendored library; regenerate it, do not edit it, and there is no
  reason to commit it.

## Verified locally

The build was run and checked: exactly one script tag rewritten, zero
external loading tags in either page, every local file either page
names present, all eight files served with HTTP 200 from a local static
server, and the vendored bundle loads and exposes
`Contract` and `BrowserProvider` with `ping()` hashing to `0x5c36b186`.
That exact folder is the public copy at
https://andipangeranm142.github.io/pharos-quotaguard/ with the
FairShare page at
https://andipangeranm142.github.io/pharos-quotaguard/fairshare.html,
served over HTTPS with every file answering HTTP 200. A reviewer's
browser on a reviewer's network is still the real test of RPC
reachability from outside, and the page is built to fail honestly in
that case rather than silently.
