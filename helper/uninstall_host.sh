#!/bin/sh
# A segédprogram regisztrációjának törlése. A ChatGPT-hozzáférést előbb a panel „Kijelentkezés” gombjával vond vissza.
for BROWSER in "Google/Chrome" "Google/Chrome for Testing" "Chromium"; do
  rm -f "$HOME/Library/Application Support/$BROWSER/NativeMessagingHosts/com.fonat.verify.web.json"
done
echo "eltávolítva"
