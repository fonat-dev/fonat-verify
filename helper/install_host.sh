#!/bin/sh
# FONAT Verify (áruházi változat) helyi segédprogramjának regisztrálása a Chrome-ban, rendszergazdai jog nélkül.
# Csak a bővítmény ID-ja hívhatja. Fejlesztéskor a manifest kulcsából számoljuk; az áruházi ID-t FONAT_VERIFY_WEB_EXT_ID adja.
# Eltávolítás: helper/uninstall_host.sh
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$DIR/../extension/manifest.json"
chmod 755 "$DIR/fonat-verify-web-host"
EXT_ID="${FONAT_VERIFY_WEB_EXT_ID:-$(/usr/bin/python3 - "$MANIFEST" <<'PY'
import base64, hashlib, json, sys
der = base64.b64decode(json.load(open(sys.argv[1]))["key"])
print("".join(chr(ord("a") + int(c, 16)) for c in hashlib.sha256(der).hexdigest()[:32]))
PY
)}"
for BROWSER in "Google/Chrome" "Google/Chrome for Testing" "Chromium"; do
  TARGET="$HOME/Library/Application Support/$BROWSER/NativeMessagingHosts"
  mkdir -p "$TARGET"
  cat > "$TARGET/com.fonat.verify.web.json" <<JSON
{
  "name": "com.fonat.verify.web",
  "description": "FONAT Verify local helper",
  "path": "$DIR/fonat-verify-web-host",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://$EXT_ID/"]
}
JSON
  echo "regisztrálva: $TARGET/com.fonat.verify.web.json"
done
echo "bővítmény-ID: $EXT_ID"
