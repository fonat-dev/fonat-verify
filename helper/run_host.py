"""Belépési pont a Chrome számára (a fonat-verify-host indítja)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fonat_verify.host import serve  # noqa: E402

serve()
