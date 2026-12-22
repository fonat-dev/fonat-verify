FONAT Verify Helper – Linux
===========================

Magyar
------
A FONAT Verify Chrome-bővítmény ezzel a kis segédprogrammal dolgozik a gépeden:
- a „Sign in with ChatGPT” bejelentkezés és a tokenek itt maradnak (nem a böngészőben),
- itt töltődnek le a hivatkozott források, hogy a FONAT ellenőrizze az idézeteket.
Nincs FONAT-szerver, nincs analitika; semmi nem megy a FONAT-hoz.

Telepítés: csomagold ki, majd a mappában: sh install.sh
Rendszergazdai jog nem kell; csak a saját felhasználódnál települ.

Követelmény: Python 3.9+ (a legtöbb disztribúción megvan), a Google Chrome 116+, a Microsoft Edge vagy a Brave
hivatalos .deb/.rpm-változata, ChatGPT Plus vagy Pro előfizetés.
A Snap- és Flatpak-csomagos böngészők (pl. az Ubuntu alap Chromiuma) zárt környezetben futnak, és nem tudják
elindítani a segédprogramot.

Eltávolítás: sh uninstall.sh (előbb a panelben jelentkezz ki a ChatGPT-ből).
Adatok helye: ~/.local/share/FONAT Verify Web/ (bejelentkezés, 30 napos futásnapló).

English
-------
The FONAT Verify Chrome extension works with this small helper app on your computer:
- "Sign in with ChatGPT" and its tokens stay here (not in the browser),
- the cited sources are downloaded here so FONAT can check the quotes.
There is no FONAT server and no analytics; nothing is sent to FONAT.

Install: unzip, then in the folder run: sh install.sh
No admin rights needed; it installs for your user only.

Requirements: Python 3.9+ (preinstalled on most distributions), the official .deb/.rpm Google Chrome 116+,
Microsoft Edge or Brave, a ChatGPT Plus or Pro plan.
Snap and Flatpak browsers (such as Ubuntu's default Chromium) are sandboxed and cannot start the helper.

Uninstall: sh uninstall.sh (sign out of ChatGPT in the side panel first).
Data: ~/.local/share/FONAT Verify Web/ (sign-in, run log kept for 30 days).
