#!/bin/sh
# FONAT Verify Helper – eltávolítás (csak a saját felhasználódnál). Előbb a panelben jelentkezz ki a ChatGPT-ből,
# így az OpenAI-nál is visszavonódik a hozzáférés. Uninstalls the helper; sign out in the side panel first.
set -eu
APP="$HOME/Library/Application Support/FONAT Verify Web"
NAME="com.fonat.verify.web"
for BROWSER in "Google/Chrome" "Google/Chrome Beta" "Chromium" "Microsoft Edge" "BraveSoftware/Brave-Browser"; do
  rm -f "$HOME/Library/Application Support/$BROWSER/NativeMessagingHosts/$NAME.json"
done
rm -rf "$APP/helper"
echo "A segédprogram és a böngésző-regisztráció eltávolítva. / Helper and browser registration removed."
echo ""
echo "Adatok / Data: $APP (bejelentkezés + futásnapló / sign-in tokens + run log)"
printf "Töröljem ezeket is? / Delete them too? [i/y = igen/yes]: "
read -r answer 2>/dev/null || answer=""
case "$answer" in
  i|I|y|Y|igen|yes) rm -rf "$APP"; echo "Törölve. / Deleted." ;;
  *) echo "Megtartva. Később törölheted ezt a mappát. / Kept. You can delete this folder later." ;;
esac
echo ""
echo "A bővítményt a Chrome bővítménykezelőjében távolíthatod el. / Remove the extension in Chrome's extension manager."
printf "Nyomj Entert a bezáráshoz / Press Enter to close."
read -r _ 2>/dev/null || true
