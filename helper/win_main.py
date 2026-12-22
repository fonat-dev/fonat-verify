"""FONAT Verify Helper – Windows-belépési pont (a PyInstaller ebből készít `fonat-verify-helper.exe`-t).

- A Chrome/Edge így indítja: `fonat-verify-helper.exe chrome-extension://<id>/ [--parent-window=N]` → Native Messaging host.
- `--install`: telepítés csak a saját felhasználónak, rendszergazdai jog nélkül. A program a
  %LOCALAPPDATA%\\FONAT Verify Web\\helper mappába kerül, a böngészők a HKCU alatt kapják a regisztrációt,
  és csak az extension-ids.txt-ben felsorolt bővítmény hívhatja. Nem indít háttérszolgáltatást, nem küld adatot.
- `--uninstall [--delete-data | --keep-data]`: a regisztráció és a program eltávolítása.
- Paraméter nélkül, dupla kattintással: telepítés.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(HERE))

from fonat_verify import __version__  # noqa: E402
from fonat_verify.paths import app_dir  # noqa: E402

NAME = "com.fonat.verify.web"
EXE = "fonat-verify-helper.exe"
ID_RE = re.compile(r"^[a-p]{32}$")
# (felirat, HKCU alatti kulcs, mindig regisztráljuk-e; a többit csak ha a böngésző kulcsa már létezik)
BROWSERS = (
    ("Google Chrome", r"Software\Google\Chrome", True),
    ("Microsoft Edge", r"Software\Microsoft\Edge", True),
    ("Chromium", r"Software\Chromium", False),
    ("Brave", r"Software\BraveSoftware\Brave-Browser", False),
)


class InstallError(RuntimeError):
    pass


def say(*lines: str) -> None:
    for line in lines:
        print(line)


def read_ids(folder: Path) -> list:
    """Engedélyezett bővítmény-azonosítók (32 betű a–p), # kezdetű sor megjegyzés."""
    try:
        lines = (folder / "extension-ids.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [s for s in (line.strip() for line in lines) if ID_RE.match(s)]


def manifest(exe: Path, ids: list) -> dict:
    return {"name": NAME, "description": "FONAT Verify local helper", "path": str(exe), "type": "stdio",
            "allowed_origins": [f"chrome-extension://{i}/" for i in ids]}


def ping(exe: Path) -> str:
    """Önteszt: a telepített host válaszol-e egy keretezett ping-re. Visszaadja a verziót, vagy üres szöveget."""
    msg = json.dumps({"id": 1, "type": "ping"}).encode()
    try:
        p = subprocess.run([str(exe), "chrome-extension://selftest/"], input=struct.pack("=I", len(msg)) + msg,
                           capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return ""
    out = p.stdout
    if len(out) < 4:
        return ""
    (n,) = struct.unpack("=I", out[:4])
    try:
        return json.loads(out[4:4 + n]).get("version", "")
    except ValueError:
        return ""


def _hkcu_key_exists(path: str) -> bool:
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, path))
        return True
    except OSError:
        return False


def install() -> int:
    if sys.platform != "win32":
        raise InstallError("Ez a telepítő csak Windowsra való. / This installer is for Windows only.")
    import winreg
    ids = read_ids(HERE)
    if not ids:
        raise InstallError("Nincs érvényes bővítmény-azonosító az extension-ids.txt fájlban. / No valid extension ID in extension-ids.txt.")
    app = app_dir()
    dest = app / "helper"
    app.mkdir(parents=True, exist_ok=True)
    if HERE != dest.resolve():
        new, old = app / "helper.new", app / "helper.old"
        shutil.rmtree(new, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        shutil.copytree(HERE, new)
        if dest.exists():
            try:
                dest.rename(old)
            except OSError:
                shutil.rmtree(new, ignore_errors=True)
                raise InstallError("A segédprogram most használatban van. Zárd be a Chrome-ot (és az Edge-et), majd futtasd újra. / "
                                   "The helper is in use. Close Chrome (and Edge), then run this again.") from None
        new.rename(dest)
        shutil.rmtree(old, ignore_errors=True)
    exe = dest / EXE
    version = ping(exe)
    if not version:
        raise InstallError(f"A segédprogram nem indult el ({exe}). / The helper did not start ({exe}).")
    mpath = app / f"{NAME}.json"
    mpath.write_text(json.dumps(manifest(exe, ids), indent=2), encoding="utf-8")
    registered = []
    for label, base, always in BROWSERS:
        if not always and not _hkcu_key_exists(base):
            continue
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\NativeMessagingHosts\{NAME}") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(mpath))
        registered.append(label)
    say("", f"Kész / Done: FONAT Verify Helper {version}", f"Hely / Location: {dest}",
        "Regisztrálva / Registered in: " + ", ".join(registered), "",
        "Most nyisd meg (vagy töltsd újra) a FONAT Verify oldalpanelt a Chrome-ban. / Now open (or reload) the FONAT Verify side panel in Chrome.",
        "Eltávolítás / Uninstall: Uninstall FONAT Verify Helper.cmd")
    return 0


def uninstall(delete_data: bool | None) -> int:
    if sys.platform != "win32":
        raise InstallError("Ez az eltávolító csak Windowsra való. / This uninstaller is for Windows only.")
    import winreg
    for _, base, _ in BROWSERS:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base}\NativeMessagingHosts\{NAME}")
        except OSError:
            pass
    app = app_dir()
    (app / f"{NAME}.json").unlink(missing_ok=True)
    dest = app / "helper"
    if HERE == dest.resolve():
        raise InstallError(f"A regisztráció törölve. A programmappát a csomagból futtatott eltávolító törli, vagy töröld kézzel: {dest} / "
                           f"Registration removed. Run the uninstaller from the package, or delete this folder: {dest}")
    try:
        shutil.rmtree(dest)
    except FileNotFoundError:
        pass
    except OSError:
        raise InstallError("A segédprogram most használatban van. Zárd be a Chrome-ot (és az Edge-et), majd futtasd újra. / "
                           "The helper is in use. Close Chrome (and Edge), then run this again.") from None
    say("A segédprogram és a böngésző-regisztráció eltávolítva. / Helper and browser registration removed.", "",
        f"Adatok / Data: {app} (bejelentkezés + futásnapló / sign-in tokens + run log)")
    if delete_data is None:
        try:
            answer = input("Töröljem ezeket is? / Delete them too? [i/y = igen/yes]: ").strip().lower()
        except EOFError:
            answer = ""
        delete_data = answer in ("i", "y", "igen", "yes")
    if delete_data:
        shutil.rmtree(app, ignore_errors=True)
        say("Törölve. / Deleted.")
    else:
        say("Megtartva. Később törölheted ezt a mappát. / Kept. You can delete this folder later.")
    say("", "A bővítményt a Chrome bővítménykezelőjében távolíthatod el. / Remove the extension in Chrome's extension manager.")
    return 0


def serve() -> int:
    # a stdout a protokollé; a hibák részlete csak a helyi naplófájlba megy (mint macOS-en a TMPDIR-be)
    log = Path(os.environ.get("TEMP") or os.environ.get("TMP") or app_dir()) / "fonat-verify-web-host.log"
    try:
        sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    except OSError:
        pass
    from fonat_verify.host import serve as serve_host
    serve_host()
    return 0


def main(argv: list) -> int:
    args = argv[1:]
    if args and args[0].startswith("chrome-extension://"):
        return serve()
    try:
        if "--version" in args:
            print(__version__)
            return 0
        if "--install" in args:
            return install()
        if "--uninstall" in args:
            return uninstall(True if "--delete-data" in args else False if "--keep-data" in args else None)
        if not args and sys.stdin is not None and sys.stdin.isatty():  # dupla kattintás
            rc = install()
            input("\nNyomj Entert a bezáráshoz / Press Enter to close.")
            return rc
    except InstallError as exc:
        say("", f"HIBA / ERROR: {exc}")
        if not args:
            input("\nNyomj Entert a bezáráshoz / Press Enter to close.")
        return 1
    return serve()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
