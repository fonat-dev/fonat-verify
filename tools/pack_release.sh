#!/bin/sh
# FONAT Verify (áruházi változat) – teljes kiadási csomag a COMMITOLT állapotból, egy kimeneti mappába:
#   FONAT_Verify_store_<v>.zip             – Chrome Web Store-feltöltéshez (a fejlesztői "key" nélkül; NEM töltjük fel)
#   FONAT_Verify_extension_<v>_local.zip   – helyi telepítéshez (Load unpacked), a fejlesztői kulccsal → állandó ID
#   FONAT_Verify_Helper_<v>_macOS.zip      – a segédprogram telepítője (Install/Uninstall .command, README, ID-lista)
#   SHA256SUMS.txt
# A végén szivárgásvizsgálat: ha bármelyik csomagban privát funkcióra, belső végpontra, kulcsra utaló szöveg van, hibával áll le.
set -eu
cd "$(dirname "$0")/.."
OUT="${1:?Kimeneti mappa kell: tools/pack_release.sh <mappa>}"
if [ -n "$(git status --porcelain .)" ]; then echo "Nem commitolt változás van – előbb commitolj." >&2; exit 1; fi
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
V="$(python3 -c "import json;print(json.load(open('extension/manifest.json'))['version'])")"
COMMIT="$(git rev-parse --short HEAD)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git archive HEAD extension helper installer | tar -x -C "$TMP"

# 1) áruházi zip
sh tools/pack_store.sh "$OUT" >/dev/null

# 2) helyi bővítmény (a kulccsal)
rm -f "$OUT/FONAT_Verify_extension_${V}_local.zip"
(cd "$TMP/extension" && zip -qrX "$OUT/FONAT_Verify_extension_${V}_local.zip" .)

# 3) segédprogram-telepítő
PKG="$TMP/FONAT Verify Helper $V"
mkdir -p "$PKG/helper/fonat_verify"
cp "$TMP"/helper/fonat_verify/*.py "$PKG/helper/fonat_verify/"
cp "$TMP/helper/run_host.py" "$PKG/helper/"
cp "$TMP/installer/install.command" "$PKG/Install FONAT Verify Helper.command"
cp "$TMP/installer/uninstall.command" "$PKG/Uninstall FONAT Verify Helper.command"
cp "$TMP/installer/README.txt" "$TMP/installer/extension-ids.txt" "$PKG/"
printf 'FONAT Verify Helper %s (commit %s, %s)\n' "$V" "$COMMIT" "$(date '+%Y-%m-%d')" > "$PKG/VERSION.txt"
chmod 755 "$PKG"/*.command
rm -f "$OUT/FONAT_Verify_Helper_${V}_macOS.zip"
(cd "$TMP" && zip -qrX "$OUT/FONAT_Verify_Helper_${V}_macOS.zip" "FONAT Verify Helper $V")

# 4) Linux-telepítő (ugyanaz a Python-kód; a Windows-csomag Windowson készül: tools/build_windows_helper.py)
LPKG="$TMP/FONAT Verify Helper $V Linux"
mkdir -p "$LPKG/helper/fonat_verify"
cp "$TMP"/helper/fonat_verify/*.py "$LPKG/helper/fonat_verify/"
cp "$TMP/helper/run_host.py" "$LPKG/helper/"
cp "$TMP/installer/linux/install.sh" "$TMP/installer/linux/uninstall.sh" "$TMP/installer/linux/README.txt" "$TMP/installer/extension-ids.txt" "$LPKG/"
printf 'FONAT Verify Helper %s Linux (commit %s, %s)\n' "$V" "$COMMIT" "$(date '+%Y-%m-%d')" > "$LPKG/VERSION.txt"
chmod 755 "$LPKG"/*.sh
rm -f "$OUT/FONAT_Verify_Helper_${V}_Linux.zip"
(cd "$TMP" && zip -qrX "$OUT/FONAT_Verify_Helper_${V}_Linux.zip" "FONAT Verify Helper $V Linux")

# szivárgásvizsgálat mindhárom csomagon (a videóplatform-kizárólista szándékosan említi a YouTube-ot a validatorban)
CHECK="$TMP/check"; mkdir -p "$CHECK"
for Z in "$OUT"/FONAT_Verify_store_"$V".zip "$OUT"/FONAT_Verify_extension_"$V"_local.zip "$OUT"/FONAT_Verify_Helper_"$V"_macOS.zip "$OUT"/FONAT_Verify_Helper_"$V"_Linux.zip; do
  D="$CHECK/$(basename "$Z" .zip)"; mkdir -p "$D"; unzip -q "$Z" -d "$D"
done
BAD="groq|yt-dlp|ytdlp|transcri|gsk_|sk-[A-Za-z0-9]{10}|claude|codex"
# belső gép- és tartománynevek egy nem publikus fájlból (a monorepóban: ../../internal/leak_patterns.txt)
PRIV_FILE="${FONAT_PRIVATE_PATTERNS:-../../internal/leak_patterns.txt}"   # a szkript a termék mappájából fut (lásd fent: cd)
if [ -f "$PRIV_FILE" ]; then BAD="$BAD|$(tr -d '\n' < "$PRIV_FILE")"; fi
if grep -rIniE "$BAD" "$CHECK"; then echo "SZIVÁRGÁS: a fenti sorok miatt nincs kiadás." >&2; rm -f "$OUT"/FONAT_Verify_*"$V"*.zip; exit 2; fi
if grep -rIliE "youtube|facebook" "$CHECK" | grep -v "/fonat_verify/validator.py$" | grep -v "/fonat_verify/prompts.py$"; then
  echo "SZIVÁRGÁS: videós/YouTube-szöveg a kizárólistán kívül." >&2; exit 2; fi
unzip -p "$OUT/FONAT_Verify_store_$V.zip" manifest.json | python3 -c "import json,sys; m=json.load(sys.stdin); assert 'key' not in m, 'key az áruházi zipben'"

(cd "$OUT" && shasum -a 256 FONAT_Verify_store_"$V".zip FONAT_Verify_extension_"$V"_local.zip FONAT_Verify_Helper_"$V"_macOS.zip FONAT_Verify_Helper_"$V"_Linux.zip > SHA256SUMS.txt)
echo "kész: $OUT (verzió $V, commit $COMMIT)"
ls -la "$OUT" | sed 1d
