#!/bin/sh
# FONAT Verify Helper – telepítő Linuxra (rendszergazdai jog nélkül, csak a saját felhasználódnak).
# Mit csinál: a segédprogramot a ~/.local/share/FONAT Verify Web/helper mappába másolja, rögzíti a Python útvonalát,
# és regisztrálja a böngészőkben (Native Messaging), csak a FONAT Verify bővítmény azonosító(i)nak (extension-ids.txt).
# Nem telepít csomagot, nem indít háttérszolgáltatást, nem küld adatot sehová.
# Installs the FONAT Verify helper for the current user only. No admin rights, no packages, no background service.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/FONAT Verify Web"
DEST="$APP/helper"
NAME="com.fonat.verify.web"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"

say() { printf '%s\n' "$*"; }
fail() { say ""; say "HIBA / ERROR: $*"; exit 1; }

[ "$(uname -s)" = "Linux" ] || fail "Ez a telepítő csak Linuxra való. / This installer is for Linux only."
[ -f "$HERE/helper/run_host.py" ] || fail "Hiányzik a helper mappa a csomagból. / The helper folder is missing from the package."

PY=""
for cand in "$(command -v python3 2>/dev/null || true)" /usr/bin/python3 /usr/local/bin/python3; do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  if "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then PY="$cand"; break; fi
done
[ -n "$PY" ] || fail "Nincs Python 3.9+ ezen a gépen (pl. sudo apt install python3). / Python 3.9+ not found (e.g. sudo apt install python3)."

IDS="$(grep -v '^[[:space:]]*#' "$HERE/extension-ids.txt" 2>/dev/null | tr -d ' \r' | grep -E '^[a-p]{32}$' || true)"
[ -n "$IDS" ] || fail "Nincs érvényes bővítmény-azonosító az extension-ids.txt fájlban. / No valid extension ID in extension-ids.txt."
ORIGINS="$(printf '%s\n' "$IDS" | sed 's|.*|"chrome-extension://&/"|' | paste -sd, -)"

mkdir -p "$APP"; chmod 700 "$APP"
rm -rf "$DEST.new"; cp -R "$HERE/helper" "$DEST.new"
cat > "$DEST.new/fonat-verify-web-host" <<EOF
#!/bin/sh
# FONAT Verify Native Messaging host (telepítve: $(date '+%Y-%m-%d %H:%M')). A böngésző minimális környezettel indítja.
DIR="\$(cd "\$(dirname "\$0")" && pwd)"
exec "$PY" -B "\$DIR/run_host.py" 2>>"\${TMPDIR:-/tmp}/fonat-verify-web-host-\$(id -u).log"
EOF
chmod 755 "$DEST.new/fonat-verify-web-host"; chmod -R go-w "$DEST.new"
rm -rf "$DEST"; mv "$DEST.new" "$DEST"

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
for BROWSER in google-chrome google-chrome-beta chromium microsoft-edge BraveSoftware/Brave-Browser; do
  BASE="$CFG/$BROWSER"
  if [ "$BROWSER" != google-chrome ] && [ ! -d "$BASE" ]; then continue; fi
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
if [ -d "$HOME/snap/chromium" ] || [ -d "$HOME/.var/app" ]; then
  say ""
  say "Figyelem: a Snap- vagy Flatpak-csomagos böngészők zárt környezetben futnak, és nem tudják elindítani a segédprogramot."
  say "Használd a Google Chrome, a Microsoft Edge vagy a Brave hivatalos .deb/.rpm-változatát."
  say "Note: Snap/Flatpak browsers are sandboxed and cannot start the helper. Use the official .deb/.rpm Google Chrome, Microsoft Edge or Brave."
fi
say ""
say "Most nyisd meg (vagy töltsd újra) a FONAT Verify oldalpanelt. / Now open (or reload) the FONAT Verify side panel."
say "Eltávolítás / Uninstall: sh uninstall.sh"
