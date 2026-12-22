"""„Sign in with ChatGPT” tesztjei – valódi OpenAI-hívás nélkül (a token-végpontot és az API-t helyettesítjük)."""

import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from fonat_verify import chatgpt_plan as cp  # noqa: E402
from fonat_verify import providers  # noqa: E402


def make_jwt(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FONAT_VERIFY_CHATGPT_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class HelperTest(Base):
    def test_pkce(self):
        verifier, challenge = cp.pkce_pair()
        self.assertTrue(43 <= len(verifier) <= 128)
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)

    def test_host_id_is_stable_uuid_urn(self):
        a, b = cp.host_id(), cp.host_id()
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("urn:uuid:"))

    def test_id_token_checks(self):
        now = time.time()
        good = {"iss": cp.ISSUER, "aud": "oaiapp_x", "exp": now + 600, "nonce": "n1", "sub": "u1", "email": "a@b.c"}
        self.assertEqual(cp.check_id_token(make_jwt(good), "oaiapp_x", "n1")["email"], "a@b.c")
        for bad in (dict(good, iss="https://evil"), dict(good, aud="other"), dict(good, exp=now - 3600), dict(good, nonce="x"),
                    {k: v for k, v in good.items() if k != "sub"}):
            with self.subTest(bad=bad), self.assertRaises(cp.PlanError):
                cp.check_id_token(make_jwt(bad), "oaiapp_x", "n1")

    def test_responses_body_follows_preview_rules(self):
        body = cp.responses_body("sys", "user", {"type": "object"}, "m", tools=True)
        self.assertIs(body["store"], False)
        self.assertIs(body["stream"], True)
        self.assertEqual(body["instructions"], "sys")
        self.assertEqual(body["tools"], [{"type": "web_search"}])
        self.assertEqual(body["text"]["format"]["type"], "json_schema")
        for banned in ("temperature", "max_output_tokens", "metadata", "user", "previous_response_id", "background"):
            self.assertNotIn(banned, body)
        self.assertNotIn("tools", cp.responses_body("s", "u", {}, "m", tools=False))
        self.assertFalse(any(i.get("role") == "system" for i in body["input"]))

    def test_parse_sse(self):
        ev = lambda d: [f"data: {json.dumps(d)}", ""]
        lines = (ev({"type": "response.output_text.delta", "delta": '{"a":'}) + ev({"type": "response.output_text.delta", "delta": "1}"})
                 + ev({"type": "response.completed", "response": {"model": "gpt-x", "usage": {"total_tokens": 9},
                                                                    "output": [{"type": "web_search_call"}, {"type": "message"}]}}))
        out = cp.parse_sse([line.encode() + b"\n" for line in lines])
        self.assertEqual((out["text"], out["model"], out["web_searches"]), ('{"a":1}', "gpt-x", 1))
        with self.assertRaises(cp.PlanError) as ctx:
            cp.parse_sse(ev({"type": "response.failed", "response": {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}}))
        self.assertIn("keretét", str(ctx.exception))
        with self.assertRaises(cp.PlanError):
            cp.parse_sse(ev({"type": "response.output_text.delta", "delta": "x"}))  # befejezés nélkül nem siker

    def test_describe_error_keeps_request_id(self):
        msg = cp.describe_error(403, json.dumps({"detail": "region"}), "req_1")
        self.assertIn("req_1", msg)
        self.assertIn("403", msg)


class LoginTest(Base):
    def run_login(self, token_response, callback_extra=None, claims_extra=None):
        seen = {}

        def fake_post(url, fields, timeout=30):
            seen.setdefault("posts", []).append((url, dict(fields)))
            if fields.get("grant_type") == "authorization_code":
                resp = dict(token_response)
                claims = {"iss": cp.ISSUER, "aud": "oaiapp_issued", "exp": time.time() + 600, "nonce": seen["nonce"],
                          "sub": "user-1", "email": "pal@example.com", **(claims_extra or {})}
                resp.setdefault("id_token", make_jwt(claims))
                return resp
            return {}

        def open_url(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            seen["auth"], seen["nonce"] = q, q["nonce"]
            params = {"code": "c123", "state": q["state"], "client_id": "oaiapp_issued", **(callback_extra or {})}
            urllib.request.urlopen(q["redirect_uri"] + "?" + urllib.parse.urlencode(params), timeout=5).read()

        with mock.patch.object(cp, "_post_form", fake_post):
            result = cp.login(open_url, timeout=10)
        return result, seen

    def test_full_login_saves_tokens_privately(self):
        result, seen = self.run_login({"access_token": "at", "refresh_token": "rt", "expires_in": 3600,
                                       "scope": "openid email chatgpt.tokens.use.direct"})
        self.assertEqual(result["email"], "pal@example.com")
        auth = seen["auth"]
        self.assertEqual(auth["client_id"], "dynamic_agent_client")
        self.assertEqual(auth["agent_name_hint"], "FONAT Verify")
        self.assertTrue(auth["redirect_uri"].startswith("http://127.0.0.1:") and auth["redirect_uri"].endswith("/auth/callback"))
        self.assertEqual(auth["code_challenge_method"], "S256")
        self.assertIn("chatgpt.tokens.use.direct", auth["scope"])
        exchange = seen["posts"][0][1]
        self.assertEqual((exchange["client_id"], exchange["code"], exchange["resource"]), ("oaiapp_issued", "c123", cp.API))
        self.assertEqual(exchange["redirect_uri"], auth["redirect_uri"])
        tok_file = Path(self.tmp.name) / "tokens.json"
        if sys.platform != "win32":  # Windowson a %LOCALAPPDATA% felhasználói ACL-je véd, POSIX-jog nincs
            self.assertEqual(stat.S_IMODE(tok_file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(tok_file.read_text())["access_token"], "at")
        self.assertTrue(cp.status()["logged_in"])
        # második belépés: a kiadott kliensazonosítóval, név-javaslat nélkül
        _, seen2 = self.run_login({"access_token": "at2", "refresh_token": "rt2", "scope": "chatgpt.tokens.use.direct"})
        self.assertEqual(seen2["auth"]["client_id"], "oaiapp_issued")
        self.assertNotIn("agent_name_hint", seen2["auth"])
        self.assertEqual(seen2["auth"]["ext_agent_host_id"], auth["ext_agent_host_id"])

    def test_login_without_plan_scope_is_refused(self):
        with self.assertRaises(cp.PlanError) as ctx:
            self.run_login({"access_token": "at", "refresh_token": "rt", "scope": "openid email"})
        self.assertIn("nem engedélyezted", str(ctx.exception))
        self.assertFalse(cp.status()["logged_in"])

    def test_wrong_state_and_denial(self):
        with self.assertRaises(cp.PlanError):
            self.run_login({"access_token": "a", "refresh_token": "r", "scope": cp.PLAN_SCOPE}, callback_extra={"state": "hamis"})
        with self.assertRaises(cp.PlanError) as ctx:
            self.run_login({}, callback_extra={"error": "access_denied", "code": ""})
        self.assertIn("elutasítottad", str(ctx.exception))

    def test_refresh_and_logout(self):
        cp._save_tokens({"access_token": "old", "refresh_token": "r1", "expires_in": 10}, "oaiapp_issued")
        calls = []

        def fake_post(url, fields, timeout=30):
            calls.append(dict(fields))
            return {"access_token": "new", "refresh_token": "r2", "expires_in": 3600}
        with mock.patch.object(cp, "_post_form", fake_post):
            self.assertEqual(cp.access_token(), "new")
            self.assertEqual(cp.access_token(), "new")  # nem frissít újra, amíg érvényes
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["grant_type"], calls[0]["refresh_token"], calls[0]["resource"]), ("refresh_token", "r1", cp.API))
        with mock.patch.object(cp, "_post_form", side_effect=cp.PlanError("x")), \
             mock.patch.object(cp.urllib.request, "urlopen", side_effect=OSError("offline")):
            out = cp.logout()
        self.assertFalse(out["logged_in"])
        self.assertFalse(cp.status()["logged_in"])
        with self.assertRaises(cp.PlanError):
            cp.access_token()


class ProviderTest(Base):
    def test_provider_parses_json_and_reports_usage(self):
        with mock.patch.object(cp, "run", return_value={"text": '{"claims": []}', "model": "gpt-y", "usage": {"t": 1}, "web_searches": 2}):
            res = providers.ChatGPTPlanProvider().run("s", "u", {}, "", True, 30)
        self.assertEqual(res.data, {"claims": []})
        self.assertEqual(res.model_used, "gpt-y")
        self.assertEqual(res.usage["web_searches"], 2)
        with mock.patch.object(cp, "run", side_effect=cp.PlanError("keret")):
            with self.assertRaises(providers.ProviderError):
                providers.ChatGPTPlanProvider().run("s", "u", {}, "", True, 30)
        self.assertFalse(providers.ChatGPTPlanProvider().available()["available"])
        self.assertEqual(list(providers.registry()), ["chatgpt"])  # az áruházi változatban csak ez


if __name__ == "__main__":
    unittest.main()
