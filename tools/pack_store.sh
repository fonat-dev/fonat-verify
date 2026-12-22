#!/bin/sh
# Chrome Web Store-ba feltölthető zip az extension mappából, a commitolt állapotból.
# A fejlesztői "key" mezőt kivesszük (az áruház saját azonosítót ad). Kimenet: az első argumentum (könyvtár).
set -eu
cd "$(dirname "$0")/.."
OUT_DIR="${1:-$PWD}"
if [ -n "$(git status --porcelain .)" ]; then echo "Nem commitolt változás van – előbb commitolj." >&2; exit 1; fi
TMP="$(mktemp -d)"
git archive HEAD extension | tar -x -C "$TMP"
python3 - "$TMP/extension/manifest.json" <<'PY'
import json, sys
p = sys.argv[1]; m = json.load(open(p)); m.pop("key", None)
open(p, "w").write(json.dumps(m, indent=2) + "\n")
PY
VERSION="$(python3 -c "import json;print(json.load(open('$TMP/extension/manifest.json'))['version'])")"
ZIP="$OUT_DIR/FONAT_Verify_store_$VERSION.zip"
(cd "$TMP/extension" && zip -qr "$ZIP" .)
rm -rf "$TMP"
echo "$ZIP ($(du -h "$ZIP" | cut -f1))"
