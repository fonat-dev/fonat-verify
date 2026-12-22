"""0.3.0 kiadási javítások tesztjei (kiadási audit 2026-12-19): videóplatform-kizárás, DNS-rebinding elleni rögzítés,
hibakódok, futásnapló-megőrzés és -törlés, verzióegyezés. Hálózat nélkül (helyi szerver és mock)."""

import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

from fonat_verify import __version__, chatgpt_plan, engine, host, nm, prompts, validator

ROOT = Path(__file__).resolve().parents[2]


def run_host(*messages, env=None):
    stdin = io.BytesIO(b"".join(nm.encode_message(m) for m in messages))
    stdout = io.BytesIO()
    with mock.patch.dict(os.environ, env or {}):
        host.serve(stdin, stdout)
    stdout.seek(0)
    out = []
    while True:
        msg = nm.read_message(stdout)
        if msg is None:
            return out
        out.append(msg)


class VideoPlatforms(unittest.TestCase):
    def test_video_platform_sources_are_not_fetched(self):
        with mock.patch.object(validator, "fetch_text", side_effect=AssertionError("nem tölthet le")):
            for url in ("https://www.youtube.com/watch?v=jNQXAC9IVRw", "https://youtu.be/jNQXAC9IVRw", "https://m.youtube.com/shorts/x",
                        "https://www.tiktok.com/@a/video/1", "https://vimeo.com/123"):
                out = validator.validate_evidence({"url": url, "quote": "valami idézet a videóból"})
                self.assertEqual((out["fonat_access"], out["fonat_source_kind"]), ("unsupported", "video"), url)

    def test_lookalike_hosts_are_not_misclassified(self):
        for url in ("https://notyoutube.com/a", "https://youtube.com.evil.example/a", "https://example.org/youtube.com"):
            self.assertFalse(validator.is_video_platform(url), url)

    def test_prompt_asks_for_text_sources(self):
        self.assertIn("video platform", prompts.verify_system_prompt("en", "quick"))
        self.assertEqual(prompts.PROMPT_VERSION, "v0.6-2026-12-19")


class DnsRebinding(unittest.TestCase):
    def test_second_resolution_to_private_address_is_blocked(self):
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]
        answers = iter([public, private, private])
        with mock.patch.object(validator.socket, "getaddrinfo", side_effect=lambda *a, **k: next(answers)), \
             mock.patch.object(validator.socket.socket, "connect", side_effect=AssertionError("privát címre nem csatlakozhat")):
            out = validator.validate_evidence({"url": "http://rebind.example/page", "quote": "valami idézet"})
        self.assertEqual(out["fonat_access"], "blocked")

    def test_connects_only_to_the_vetted_address(self):
        seen = []

        class FakeSock:
            def __init__(self, *a):
                pass

            def settimeout(self, t):
                pass

            def connect(self, addr):
                seen.append(addr)
                raise ConnectionRefusedError("fixture")

            def close(self):
                pass

        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        with mock.patch.object(validator.socket, "getaddrinfo", return_value=public), \
             mock.patch.object(validator.socket, "socket", FakeSock):
            out = validator.validate_evidence({"url": "http://pinned.example/page", "quote": "valami idézet"})
        self.assertEqual(out["fonat_access"], "fetch_failed")
        self.assertEqual(seen, [("93.184.216.34", 80)])


class ErrorCodes(unittest.TestCase):
    def test_host_sends_stable_codes(self):
        with tempfile.TemporaryDirectory() as d:
            out = run_host({"id": 1, "type": "verify", "text": "  "}, {"id": 2, "type": "verify", "text": "x" * 9000},
                           {"id": 3, "type": "nincs_ilyen"}, env={"FONAT_VERIFY_RUNS": d, "FONAT_VERIFY_FAKE_PROVIDER": "1"})
        codes = {m["id"]: m.get("code") for m in out}
        self.assertEqual(codes, {1: "no_text", 2: "text_too_long", 3: "unknown_message"})

    def test_internal_error_does_not_leak_details(self):
        with mock.patch.object(engine, "verify", side_effect=RuntimeError("SECRET_DETAIL")):
            out = run_host({"id": 1, "type": "verify", "text": "valami"})
        self.assertEqual(out[0]["code"], "internal")
        self.assertNotIn("SECRET_DETAIL", json.dumps(out))

    def test_subscription_errors_map_to_codes(self):
        body = json.dumps({"error": {"code": "subscription_sharing_usage_limit_exceeded", "message": "limit"}})
        self.assertEqual(chatgpt_plan.error_code(body), "usage_limit")
        self.assertEqual(chatgpt_plan.error_code("nem json"), "openai_error")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FONAT_VERIFY_CHATGPT_DIR": d}):
            with self.assertRaises(chatgpt_plan.PlanError) as ctx:
                chatgpt_plan.access_token()
        self.assertEqual(ctx.exception.code, "not_signed_in")


class RunLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"FONAT_VERIFY_RUNS": self.tmp.name, "FONAT_VERIFY_FAKE_PROVIDER": "1",
                                               "FONAT_VERIFY_FAKE_RESPONSE": json.dumps({"claims": []})})
        patcher.start()
        self.addCleanup(patcher.stop)

    def verify(self, **extra):
        return run_host({"id": 1, "type": "verify", "text": "Rövid ellenőrizendő szöveg.", "task": "verify", **extra})

    def test_log_can_be_turned_off(self):
        self.verify(keep_log=False)
        self.assertEqual(engine.runlog_info()["entries"], 0)
        self.verify()
        self.assertEqual(engine.runlog_info()["entries"], 1)

    def test_old_files_are_pruned_and_clear_deletes_all(self):
        self.verify()
        old = Path(self.tmp.name) / "2026-10-01.jsonl"
        old.write_text("{}\n")
        stamp = time.time() - (engine.RETENTION_DAYS + 1) * 86400
        os.utime(old, (stamp, stamp))
        self.assertEqual(engine.prune_runs(), 1)
        self.assertFalse(old.exists())
        info = run_host({"id": 9, "type": "runlog_info"})[0]
        self.assertEqual(info["entries"], 1)
        cleared = run_host({"id": 10, "type": "runlog_clear"})[0]
        self.assertEqual((cleared["deleted_files"], cleared["entries"]), (1, 0))

    def test_host_start_prunes_old_logs(self):
        old = Path(self.tmp.name) / "2026-09-01.jsonl"
        old.write_text("{}\n")
        stamp = time.time() - (engine.RETENTION_DAYS + 1) * 86400
        os.utime(old, (stamp, stamp))
        run_host({"id": 1, "type": "ping"})
        self.assertFalse(old.exists())

    def test_log_files_are_private(self):
        self.verify()
        files = list(Path(self.tmp.name).glob("*.jsonl"))
        self.assertEqual(len(files), 1)
        if sys.platform != "win32":  # Windowson a %LOCALAPPDATA% felhasználói ACL-je véd, POSIX-jog nincs
            self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)


class Versions(unittest.TestCase):
    def test_versions_agree(self):
        manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
        versions = {manifest["version"], __version__}
        # a product.json csak a monorepóban van (belső katalógus), a nyilvános repóban nincs
        if (ROOT / "product.json").exists():
            versions.add(json.loads((ROOT / "product.json").read_text())["version"])
        self.assertEqual(versions, {"0.3.3"})


if __name__ == "__main__":
    unittest.main()
