"""Windows-belépési pont és platformfüggő adatkönyvtár (2026-12-22). A registry-s telepítés a wints gépen próbálva."""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win_main  # noqa: E402
from fonat_verify import __version__, paths  # noqa: E402


class Paths(unittest.TestCase):
    def test_windows_uses_localappdata(self):
        with mock.patch.object(paths.sys, "platform", "win32"), mock.patch.dict(os.environ, {"LOCALAPPDATA": "D:/profiles/x/AppData/Local"}):
            self.assertEqual(paths.app_dir(), Path("D:/profiles/x/AppData/Local") / "FONAT Verify Web")

    def test_macos_path_unchanged(self):
        with mock.patch.object(paths.sys, "platform", "darwin"):
            self.assertEqual(paths.app_dir(), Path.home() / "Library" / "Application Support" / "FONAT Verify Web")


class EntryPoint(unittest.TestCase):
    def test_read_ids_skips_comments_and_invalid_lines(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "extension-ids.txt").write_text("# megjegyzés\ndnhhgkjpffbnbbphfmlchlkpdncamdlo\n\nnot-an-id\r\n"
                                                    "abcdefghijklmnopabcdefghijklmnop \n", encoding="utf-8")
            self.assertEqual(win_main.read_ids(Path(d)), ["dnhhgkjpffbnbbphfmlchlkpdncamdlo", "abcdefghijklmnopabcdefghijklmnop"])
            self.assertEqual(win_main.read_ids(Path(d, "missing")), [])

    def test_manifest_allows_only_listed_extensions(self):
        m = win_main.manifest(Path("C:/x/fonat-verify-helper.exe"), ["dnhhgkjpffbnbbphfmlchlkpdncamdlo"])
        self.assertEqual(m["name"], "com.fonat.verify.web")
        self.assertEqual(m["type"], "stdio")
        self.assertEqual(m["allowed_origins"], ["chrome-extension://dnhhgkjpffbnbbphfmlchlkpdncamdlo/"])

    def test_browser_launch_serves_native_messaging(self):
        with mock.patch.object(win_main, "serve", return_value=0) as serve, mock.patch.object(win_main, "install") as install:
            self.assertEqual(win_main.main(["exe", "chrome-extension://dnhhgkjpffbnbbphfmlchlkpdncamdlo/", "--parent-window=0"]), 0)
            serve.assert_called_once()
            install.assert_not_called()

    def test_version_flag(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(win_main.main(["exe", "--version"]), 0)
        self.assertEqual(out.getvalue().strip(), __version__)

    def test_install_refuses_other_platforms(self):
        if sys.platform == "win32":
            self.skipTest("Windowson a valódi telepítést a wints-próba igazolja")
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(win_main.main(["exe", "--install"]), 1)
        self.assertIn("csak Windowsra", out.getvalue())


if __name__ == "__main__":
    unittest.main()
