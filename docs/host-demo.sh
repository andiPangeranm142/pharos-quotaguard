#!/usr/bin/env bash
# Build a self-contained copy of the judge view and serve it, one command:
#
#   bash docs/host-demo.sh              build, then serve on 127.0.0.1:8000
#   bash docs/host-demo.sh --build-only build demo-dist/ and stop
#
# Why a build step at all for static files: app/index.html loads the
# ethers UMD bundle from a public CDN for the wallet half of the page.
# The judge view itself needs no library at all (app/judge.js is plain
# fetch and BigInt), but a hosted page whose wallet half dies with a CDN
# is a page that fails in front of a reviewer for somebody else's reason.
# So this script copies app/ untouched into demo-dist/, vendors the same
# ethers UMD bundle beside it from this repository's own installed
# dependencies, points the one script tag at the local file, and then
# proves the result references no external script, style, font, or image.
# The only network the finished page talks to is the Atlantic RPC it
# reads the policy from, which is the point of the page.
#
# app/ itself is never modified. demo-dist/ is disposable and safe to
# hand to any static host as it stands.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="$ROOT/demo-dist"
PORT="${PORT:-8000}"

BUNDLE=""
for candidate in \
  "$ROOT/signer/node_modules/ethers/dist/ethers.umd.min.js" \
  "$ROOT/sdk/node_modules/ethers/dist/ethers.umd.min.js" \
  "$ROOT/guard/node_modules/ethers/dist/ethers.umd.min.js"; do
  if [ -f "$candidate" ]; then BUNDLE="$candidate"; break; fi
done
if [ -z "$BUNDLE" ]; then
  echo "No installed ethers in this clone yet; installing the signer dependencies once."
  npm --prefix "$ROOT/signer" install
  BUNDLE="$ROOT/signer/node_modules/ethers/dist/ethers.umd.min.js"
fi
[ -f "$BUNDLE" ] || { echo "FAIL: ethers UMD bundle not found at $BUNDLE"; exit 1; }

rm -rf "$DIST"
mkdir -p "$DIST"
cp "$ROOT/app/index.html" "$ROOT/app/judge.js" "$ROOT/app/app.js" \
   "$ROOT/app/fairshare.html" "$ROOT/app/fairshare.js" \
   "$ROOT/app/fairshare-live.js" "$ROOT/app/fairshare-try.js" "$DIST/"
cp "$BUNDLE" "$DIST/ethers.umd.min.js"

python3 - "$DIST" <<'PY'
import re, sys
from pathlib import Path
dist = Path(sys.argv[1])
page = dist / "index.html"
html = page.read_text()
html, count = re.subn(
    r'<script src="https://[^"]*ethers\.umd\.min\.js"></script>',
    '<script src="./ethers.umd.min.js"></script>', html)
if count != 1:
    raise SystemExit(f"FAIL: expected exactly one CDN ethers tag, rewrote {count}")
page.write_text(html)

# The proof, not the hope: no external asset of any kind in the result.
# RPC and explorer URLs inside the JavaScript are data the page reads and
# links to, not assets it loads, so the check is on loading tags.
loading = []
for name in ("index.html", "fairshare.html"):
    loading += re.findall(r'<(?:script|link|img|iframe|source)[^>]+(?:src|href)="(https?:[^"]+)"',
                          (dist / name).read_text())
# Every local page and script either page names must be in the folder,
# so a hosted link can never point at a file the build forgot.
for name in ("index.html", "fairshare.html"):
    for target in re.findall(r'(?:src|href)="\./([^"#]+)"', (dist / name).read_text()):
        if not (dist / target).exists():
            raise SystemExit(f"FAIL: {name} names ./{target}, missing from demo-dist")
if loading:
    raise SystemExit(f"FAIL: external assets still loaded: {loading}")
for name in ("index.html", "judge.js", "app.js", "fairshare.html", "fairshare.js", "fairshare-live.js", "fairshare-try.js", "ethers.umd.min.js"):
    if not (dist / name).stat().st_size:
        raise SystemExit(f"FAIL: {name} is empty")
print("demo-dist is self-contained: index.html, fairshare.html, judge.js, "
      "app.js, fairshare.js, fairshare-live.js, fairshare-try.js, "
      "ethers.umd.min.js, zero external assets")
PY

if [ "${1:-}" = "--build-only" ]; then
  echo "Built $DIST. Hand that folder to any static host, or serve it with:"
  echo "  python3 -m http.server -d demo-dist $PORT"
  exit 0
fi
echo "Serving the judge view at http://127.0.0.1:$PORT (Ctrl-C stops it)."
echo "It reads Atlantic live on load; if the RPC does not answer, the page says so."
exec python3 -m http.server -d "$DIST" "$PORT"
