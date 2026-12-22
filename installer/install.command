#!/bin/sh
# FONAT Verify Helper – telepítő macOS-re (rendszergazdai jog nélkül, csak a saját felhasználódnak).
# Mit csinál: a segédprogramot a ~/Library/Application Support/FONAT Verify Web/helper mappába másolja,
# rögzíti a Python útvonalát, és regisztrálja a böngészőkben (Native Messaging), csak a FONAT Verify bővítmény
# azonosító(i)nak (extension-ids.txt). Nem telepít mást, nem indít háttérszolgáltatást, nem küld adatot sehová.
# Installs the FONAT Verify helper for the current user only. No admin rights, no background service, no data sent.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Library/Application Support/FONAT Verify Web"
DEST="$APP/helper"
NAME="com.fonat.verify.web"

say() { printf '%s\n' "$*"; }
fail() { say ""; say "HIBA / ERROR: $*"; say ""; say "Nyomj Entert a bezáráshoz / Press Enter to close."; read -r _ 2>/dev/null || true; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "Ez a telepítő csak macOS-re való. / This installer is for macOS only."
[ -f "$HERE/helper/run_host.py" ] || fail "Hiányzik a helper mappa a csomagból. / The helper folder is missing from the package."

# Python 3.9+ keresése; a /usr/bin/python3 csak akkor, ha a Command Line Tools telepítve van (különben telepítőablakot dob).
PY=""
for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /usr/bin/python3; do
  [ -x "$cand" ] || continue
  if [ "$cand" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  if "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then PY="$cand"; break; fi
done
[ -n "$PY" ] || fail "Nincs Python 3.9+ ezen a gépen. Telepítsd: xcode-select --install (Apple Command Line Tools), vagy python.org. / Python 3.9+ not found. Install Apple's Command Line Tools (xcode-select --install) or Python from python.org."

# Engedélyezett bővítmény-azonosítók (32 betű a–p); megjegyzés: # kezdetű sor.
IDS="$(grep -v '^[[:space:]]*#' "$HERE/extension-ids.txt" 2>/dev/null | tr -d ' \r' | grep -E '^[a-p]{32}$' || true)"
[ -n "$IDS" ] || fail "Nincs érvényes bővítmény-azonosító az extension-ids.txt fájlban. / No valid extension ID in extension-ids.txt."
ORIGINS="$(printf '%s\n' "$IDS" | sed 's|.*|"chrome-extension://&/"|' | paste -sd, -)"

# Másolás (a korábbi telepítés helyére), a Python útvonal rögzítése az indítóban.
mkdir -p "$APP"; chmod 700 "$APP"
rm -rf "$DEST.new"; cp -R "$HERE/helper" "$DEST.new"
cat > "$DEST.new/fonat-verify-web-host" <<EOF
#!/bin/sh
# FONAT Verify Native Messaging host (telepítve: $(date '+%Y-%m-%d %H:%M')). A Chrome minimális környezettel indítja.
DIR="\$(cd "\$(dirname "\$0")" && pwd)"
exec "$PY" -B "\$DIR/run_host.py" 2>>"\${TMPDIR:-/tmp}/fonat-verify-web-host.log"
EOF
chmod 755 "$DEST.new/fonat-verify-web-host"; chmod -R go-w "$DEST.new"
rm -rf "$DEST"; mv "$DEST.new" "$DEST"

# Gyors önteszt: a host válaszol-e egy ping-re (4 bájtos keretezés), mielőtt regisztráljuk.
PONG="$("$PY" - "$DEST" <<'PYEOF'
import json, struct, subprocess, sys
msg = json.dumps({"id": 1, "type": "ping"}).encode()
p = subprocess.run([sys.argv[1] + "/fonat-verify-web-host"], input=struct.pack("=I", len(msg)) + msg, capture_output=True, timeout=20)
out = p.stdout
print(json.loads(out[4:4 + struct.unpack("=I", out[:4])[0]]).get("version", "") if len(out) > 4 else "")
PYEOF
)" || PONG=""
[ -n "$PONG" ] || fail "A segédprogram nem indult el ($PY). / The helper did not start ($PY)."

registered=""
for BROWSER in "Google/Chrome" "Google/Chrome Beta" "Chromium" "Microsoft Edge" "BraveSoftware/Brave-Browser"; do
  BASE="$HOME/Library/Application Support/$BROWSER"
  if [ "$BROWSER" != "Google/Chrome" ] && [ ! -d "$BASE" ]; then continue; fi
  mkdir -p "$BASE/NativeMessagingHosts"
  cat > "$BASE/NativeMessagingHosts/$NAME.json" <<JSON
{
  "name": "$NAME",
  "description": "FONAT Verify local helper",
  "path": "$DEST/fonat-verify-web-host",
  "type": "stdio",
  "allowed_origins": [$ORIGINS]
}
JSON
  registered="$registered
  - $BROWSER"
done

say ""
say "Kész / Done: FONAT Verify Helper $PONG"
say "Python: $PY"
say "Hely / Location: $DEST"
say "Regisztrálva / Registered in:$registered"
say ""
say "Most nyisd meg (vagy töltsd újra) a FONAT Verify oldalpanelt a Chrome-ban. / Now open (or reload) the FONAT Verify side panel in Chrome."
say "Eltávolítás / Uninstall: Uninstall FONAT Verify Helper.command"
say ""
say "Nyomj Entert a bezáráshoz / Press Enter to close."
read -r _ 2>/dev/null || true
