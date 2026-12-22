FONAT Verify Helper – Windows
=============================

Magyar
------
A FONAT Verify Chrome-bővítmény ezzel a kis segédprogrammal dolgozik a gépeden:
- a „Sign in with ChatGPT” bejelentkezés és a tokenek itt maradnak (nem a böngészőben),
- itt töltődnek le a hivatkozott források, hogy a FONAT ellenőrizze az idézeteket.
Nincs FONAT-szerver, nincs analitika; semmi nem megy a FONAT-hoz. Pythont nem kell telepíteni.

Telepítés:
1. Csomagold ki a zip-et (jobb gomb → Az összes kibontása).
2. Kattints duplán: „Install FONAT Verify Helper.cmd”.
   Ha a Windows figyelmeztet („A Windows megvédte a számítógépet”): További információ → Futtatás mindenképp.
   (A program még nincs digitálisan aláírva.)
   Rendszergazdai jog nem kell; csak a saját felhasználódnál települ.
3. Nyisd meg (vagy töltsd újra) a FONAT Verify oldalpanelt a Chrome-ban.

Követelmény: Windows 10 vagy 11 (64 bites), Google Chrome 116+ vagy Microsoft Edge, ChatGPT Plus vagy Pro előfizetés.

Eltávolítás: „Uninstall FONAT Verify Helper.cmd” (előbb a panelben jelentkezz ki a ChatGPT-ből).
Adatok helye: %LOCALAPPDATA%\FONAT Verify Web\ (bejelentkezés, 30 napos futásnapló).

English
-------
The FONAT Verify Chrome extension works with this small helper app on your PC:
- "Sign in with ChatGPT" and its tokens stay here (not in the browser),
- the cited sources are downloaded here so FONAT can check the quotes.
There is no FONAT server and no analytics; nothing is sent to FONAT. No Python installation is needed.

Install:
1. Unzip the package (right-click → Extract All).
2. Double-click "Install FONAT Verify Helper.cmd".
   If Windows shows "Windows protected your PC": More info → Run anyway.
   (The program is not digitally signed yet.)
   No admin rights needed; it installs for your user only.
3. Open (or reload) the FONAT Verify side panel in Chrome.

Requirements: Windows 10 or 11 (64-bit), Google Chrome 116+ or Microsoft Edge, a ChatGPT Plus or Pro plan.

Uninstall: "Uninstall FONAT Verify Helper.cmd" (sign out of ChatGPT in the side panel first).
Data: %LOCALAPPDATA%\FONAT Verify Web\ (sign-in, run log kept for 30 days).
