#!/bin/sh
# FONAT Verify (áruházi változat) tesztjei: segédprogram (Python) + böngészős próba (ha van Playwright).
set -eu
cd "$(dirname "$0")"
(cd helper && python3 -B -m unittest tests.test_host tests.test_analysis tests.test_chatgpt tests.test_pdftext tests.test_parity tests.test_release tests.test_windows)
for f in extension/*.js; do node --check "$f"; done
# belső minták a monorepóban (nyilvános repóban nincs ilyen fájl, ott csak az általános minták futnak)
PRIV="${FONAT_PRIVATE_PATTERNS:-../../internal/leak_patterns.txt}"
if [ -f "$PRIV" ]; then FONAT_PRIVATE_PATTERNS="$(cd "$(dirname "$PRIV")" && pwd)/$(basename "$PRIV")"; export FONAT_PRIVATE_PATTERNS; fi
node tests/static_check.cjs
PW="${FONAT_VERIFY_PLAYWRIGHT:-}"
CFT="${FONAT_VERIFY_CHROME:-$HOME/Library/Caches/ms-playwright/chromium-1217/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing}"
if [ -n "$PW" ] && [ -x "$CFT" ]; then
  node tests/e2e.cjs "$PW" "$CFT"
else
  echo "böngészős próba kihagyva (FONAT_VERIFY_PLAYWRIGHT nincs megadva)"
fi
