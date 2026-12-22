#!/bin/sh
# FONAT Verify Helper – eltávolítás Linuxról (csak a saját felhasználódnál). Előbb a panelben jelentkezz ki a ChatGPT-ből,
# így az OpenAI-nál is visszavonódik a hozzáférés. Uninstalls the helper; sign out in the side panel first.
# Használat / usage: sh uninstall.sh [--delete-data | --keep-data]
set -eu
APP="${XDG_DATA_HOME:-$HOME/.local/share}/FONAT Verify Web"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
NAME="com.fonat.verify.web"
for BROWSER in google-chrome google-chrome-beta chromium microsoft-edge BraveSoftware/Brave-Browser; do
  rm -f "$CFG/$BROWSER/NativeMessagingHosts/$NAME.json"
done
rm -rf "$APP/helper"
echo "A segédprogram és a böngésző-regisztráció eltávolítva. / Helper and browser registration removed."
echo ""
echo "Adatok / Data: $APP (bejelentkezés + futásnapló / sign-in tokens + run log)"
case "${1:-}" in
  --delete-data) answer=y ;;
  --keep-data) answer=n ;;
  *) printf "Töröljem ezeket is? / Delete them too? [i/y = igen/yes]: "; read -r answer 2>/dev/null || answer="" ;;
esac
case "$answer" in
  i|I|y|Y|igen|yes) rm -rf "$APP"; echo "Törölve. / Deleted." ;;
  *) echo "Megtartva. Később törölheted ezt a mappát. / Kept. You can delete this folder later." ;;
esac
