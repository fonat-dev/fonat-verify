"""Windows-os segédprogram-csomag építése (Windowson futtatandó; a PyInstaller nem fordít keresztbe).

    python -I tools/build_windows_helper.py <kimeneti mappa>

Kimenet: FONAT_Verify_Helper_<v>_Windows.zip
  FONAT Verify Helper <v> Windows/
    app/fonat-verify-helper.exe (+ _internal/, extension-ids.txt)  – Python nélkül fut
    Install FONAT Verify Helper.cmd, Uninstall FONAT Verify Helper.cmd, README.txt, VERSION.txt
A PyInstaller külön venvben (%LOCALAPPDATA%\\fonat-build\\verify-helper-venv), rögzített verzióval.
A végén füstpróba: --version és egy keretezett ping a csomagolt exe-n. Telepítést nem végez.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "fonat-verify-helper"
CMD = {
    "Install FONAT Verify Helper.cmd": '"%~dp0app\\fonat-verify-helper.exe" --install',
    "Uninstall FONAT Verify Helper.cmd": '"%~dp0app\\fonat-verify-helper.exe" --uninstall',
}


def version() -> str:
    text = (ROOT / "helper" / "fonat_verify" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def venv_python() -> Path:
    venv = Path(os.environ["LOCALAPPDATA"]) / "fonat-build" / "verify-helper-venv"
    py = venv / "Scripts" / "python.exe"
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                    str(ROOT / "tools" / "requirements-build-windows.txt")], check=True)
    return py


def ping(exe: Path) -> str:
    msg = json.dumps({"id": 1, "type": "ping"}).encode()
    p = subprocess.run([str(exe), "chrome-extension://selftest/"], input=struct.pack("=I", len(msg)) + msg,
                       capture_output=True, timeout=60)
    out = p.stdout
    return json.loads(out[4:4 + struct.unpack("=I", out[:4])[0]]).get("version", "") if len(out) > 4 else ""


def main(out_dir: str) -> None:
    if os.name != "nt":
        sys.exit("Windowson futtatandó.")
    v = version()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    py = venv_python()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        subprocess.run([str(py), "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--console", "--name", NAME,
                        "--distpath", str(work / "dist"), "--workpath", str(work / "build"), "--specpath", str(work),
                        "--paths", str(ROOT / "helper"), str(ROOT / "helper" / "win_main.py")], check=True)
        pkg = work / f"FONAT Verify Helper {v} Windows"
        app = pkg / "app"
        shutil.copytree(work / "dist" / NAME, app)
        shutil.copy2(ROOT / "installer" / "extension-ids.txt", app / "extension-ids.txt")
        shutil.copy2(ROOT / "installer" / "windows" / "README.txt", pkg / "README.txt")
        for name, line in CMD.items():
            (pkg / name).write_bytes(f"@echo off\r\nchcp 65001 >nul\r\n{line}\r\necho.\r\npause\r\n".encode("ascii"))
        commit = os.environ.get("FONAT_BUILD_COMMIT", "?")
        (pkg / "VERSION.txt").write_text(f"FONAT Verify Helper {v} Windows (commit {commit}, {time.strftime('%Y-%m-%d')})\n", encoding="utf-8")

        exe = app / f"{NAME}.exe"
        got = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
        assert got == v, f"--version: {got!r} != {v!r}"
        pong = ping(exe)
        assert pong == v, f"ping: {pong!r} != {v!r}"

        target = out / f"FONAT_Verify_Helper_{v}_Windows.zip"
        target.unlink(missing_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(pkg.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(work).as_posix())
    print(f"kész: {target} ({target.stat().st_size} bájt), --version és ping: {v}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "dist-windows"))
