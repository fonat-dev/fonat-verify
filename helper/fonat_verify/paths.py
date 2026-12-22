"""A segédprogram helyi adatkönyvtára platformonként (bejelentkezés, futásnapló, telepített segédprogram).

macOS:   ~/Library/Application Support/FONAT Verify Web
Windows: %LOCALAPPDATA%\\FONAT Verify Web (felhasználónkénti, más felhasználó nem olvassa)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "FONAT Verify Web"


def app_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP_NAME
