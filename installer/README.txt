FONAT Verify Helper – macOS
===========================

Magyar
------
A FONAT Verify Chrome-bővítmény ezzel a kis segédprogrammal dolgozik a gépeden:
- a „Sign in with ChatGPT” bejelentkezés és a tokenek itt maradnak (nem a böngészőben),
- itt töltődnek le a hivatkozott források, hogy a FONAT ellenőrizze az idézeteket.
Nincs FONAT-szerver, nincs analitika; semmi nem megy a FONAT-hoz.

Telepítés:
1. Kattints duplán: „Install FONAT Verify Helper.command”.
   Ha a macOS nem engedi megnyitni (nem ellenőrzött fejlesztő): jobb gomb → Megnyitás → Megnyitás.
   (Az aláírt, hitelesített telepítő később érkezik.)
2. Nyisd meg (vagy töltsd újra) a FONAT Verify oldalpanelt a Chrome-ban.

Követelmény: macOS, Google Chrome 116+, Python 3.9+ (az Apple Command Line Tools-szal jön: xcode-select --install),
ChatGPT Plus vagy Pro előfizetés.

Eltávolítás: „Uninstall FONAT Verify Helper.command” (előbb a panelben jelentkezz ki a ChatGPT-ből).
Adatok helye: ~/Library/Application Support/FONAT Verify Web/ (bejelentkezés, 30 napos futásnapló).

English
-------
The FONAT Verify Chrome extension works with this small helper app on your Mac:
- "Sign in with ChatGPT" and its tokens stay here (not in the browser),
- the cited sources are downloaded here so FONAT can check the quotes.
There is no FONAT server and no analytics; nothing is sent to FONAT.

Install:
1. Double-click "Install FONAT Verify Helper.command".
   If macOS refuses to open it (unidentified developer): right-click → Open → Open.
   (A signed, notarized installer will follow.)
2. Open (or reload) the FONAT Verify side panel in Chrome.

Requirements: macOS, Google Chrome 116+, Python 3.9+ (comes with Apple's Command Line Tools: xcode-select --install),
a ChatGPT Plus or Pro plan.

Uninstall: "Uninstall FONAT Verify Helper.command" (sign out of ChatGPT in the side panel first).
Data: ~/Library/Application Support/FONAT Verify Web/ (sign-in, run log kept for 30 days).
