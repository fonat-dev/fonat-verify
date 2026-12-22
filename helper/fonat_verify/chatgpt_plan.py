"""„Sign in with ChatGPT” – a felhasználó saját ChatGPT-előfizetése, API-kulcs nélkül (OpenAI hivatalos folyamata).

Forrás: developers.openai.com/siwc (token-sharing-open-source), Sign in with ChatGPT Terms (2026-11-04).
- Bejelentkezés: OAuth + PKCE, dinamikus kliensregisztráció (`dynamic_agent_client`), visszahívás csak 127.0.0.1-re.
- A tokenek helyben, a felhasználó saját fájljában maradnak (0600); a böngészőbe, naplóba, URL-be nem kerülnek.
- Inferencia: `POST /v1/responses`, `store: false`, `stream: true`; csak a felhasználó saját kérésére.
- Az ID-tokent közvetlenül a token-végponttól kapjuk TLS-en; az aláírás helyett a kibocsátót, a címzettet, a lejáratot és
  a nonce-ot ellenőrizzük (OIDC Core 3.1.3.7 ezt közvetlen token-végponti válasznál megengedi).
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable, Optional

from .paths import app_dir

try:  # macOS/Linux
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = ISSUER + "/api/accounts/authorize"
TOKEN_URL = ISSUER + "/api/accounts/oauth/token"
OIDC_CONFIG_URL = ISSUER + "/.well-known/openid-configuration"
API = "https://api.openai.com/v1"
RESOURCE = API
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
AGENT_NAME = "FONAT Verify"
PORTS = (1455, *range(1456, 1466))
CALLBACK_PATH = "/auth/callback"
LOGIN_TIMEOUT = 300
USAGE_URL = "https://chatgpt.com/settings/usage"


class PlanError(RuntimeError):
    """A `code` állandó, nyelvfüggetlen hibakód (a panel ebből fordít); az üzenet magyar részlet."""

    def __init__(self, message: str, code: str = "openai_error"):
        super().__init__(message)
        self.code = code


SUBSCRIPTION_CODES = {"subscription_sharing_usage_limit_exceeded": "usage_limit",
                      "subscription_sharing_user_not_eligible": "not_eligible",
                      "subscription_sharing_unsupported_capability": "unsupported_capability"}


def error_code(body: str) -> str:
    try:
        err = json.loads(body).get("error")
        code = err.get("code") if isinstance(err, dict) else None
    except (ValueError, AttributeError):
        code = None
    return SUBSCRIPTION_CODES.get(code or "", "openai_error")


# ── Helyi tárolás ────────────────────────────────────────────────────────────────────────────────────

def _dir() -> Path:
    d = Path(os.environ.get("FONAT_VERIFY_CHATGPT_DIR", app_dir() / "chatgpt"))
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def _read(name: str) -> dict:
    p = _dir() / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(name: str, data: dict) -> None:
    p = _dir() / name
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, p)


@contextlib.contextmanager
def _lock():
    """A tokenfrissítés soros (a frissítő token egyszer használható, két folyamat ne versenyezzen)."""
    fd = os.open(_dir() / ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:  # Windows: az első bájt zárolása; a msvcrt blokkoló módja 10 s után feladná, ezért várunk magunk
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.1)
        yield
    finally:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_UN)
        else:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)


def host_id() -> str:
    """Stabil, nem azonosító jellegű gép-azonosító (urn:uuid), egyszer generálva."""
    reg = _read("registration.json")
    if not reg.get("host_id"):
        reg["host_id"] = f"urn:uuid:{uuid.uuid4()}"
        _write("registration.json", reg)
    return reg["host_id"]


# ── Segédek ──────────────────────────────────────────────────────────────────────────────────────────

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    return verifier, _b64url(hashlib.sha256(verifier.encode()).digest())


def jwt_claims(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        raise PlanError("Érvénytelen azonosító token.", code="login_failed") from None


def check_id_token(id_token: str, client_id: str, nonce: Optional[str], now: Optional[float] = None) -> dict:
    claims = jwt_claims(id_token)
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    now = time.time() if now is None else now
    if claims.get("iss") != ISSUER or client_id not in auds or not isinstance(claims.get("exp"), (int, float)) \
            or claims["exp"] < now - 60 or (nonce is not None and claims.get("nonce") != nonce) or not claims.get("sub"):
        raise PlanError("Az OpenAI azonosító tokenje nem érvényes ehhez a bejelentkezéshez.", code="login_failed")
    return claims


def _post_form(url: str, fields: dict, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:500]
        try:
            code = json.loads(body).get("error") or body
        except ValueError:
            code = body
        raise PlanError(f"OpenAI-hitelesítési hiba ({exc.code}): {code}", code="auth_error") from None
    except (urllib.error.URLError, OSError) as exc:
        raise PlanError(f"Az OpenAI hitelesítő szervere nem érhető el: {exc}", code="openai_unreachable") from None


def authorize_url(params: dict) -> str:
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


# ── Bejelentkezés ────────────────────────────────────────────────────────────────────────────────────

class _Callback(BaseHTTPRequestHandler):
    result: dict = {}
    done: threading.Event

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path != CALLBACK_PATH:
            self.send_response(404)
            self.end_headers()
            return
        type(self).result = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        ok = "code" in type(self).result
        body = ("<!doctype html><meta charset=utf-8><title>FONAT Verify</title><body style='font:16px system-ui;padding:40px'>"
                + ("<h2>Kész: a FONAT Verify a ChatGPT-előfizetésedet használja.</h2><p>Ezt a lapot bezárhatod.</p>" if ok
                   else "<h2>A bejelentkezés nem sikerült vagy megszakadt.</h2><p>Ezt a lapot bezárhatod.</p>") + "</body>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body.encode())
        type(self).done.set()

    def log_message(self, *args):  # a visszahívás URL-jében kód van: ne kerüljön naplóba
        pass


def _listen() -> tuple[HTTPServer, int, type]:
    handler = type("Callback", (_Callback,), {"result": {}, "done": threading.Event()})
    for port in PORTS:
        try:
            return HTTPServer(("127.0.0.1", port), handler), port, handler
        except OSError:
            continue
    raise PlanError("Nincs szabad helyi port a bejelentkezéshez (1455–1465).", code="port_busy")


def login(open_url: Callable[[str], None], timeout: int = LOGIN_TIMEOUT) -> dict:
    """Bejelentkezés és engedélyezés. `open_url` nyitja meg a böngészőt (a bővítmény egy új lapon)."""
    reg = _read("registration.json")
    hid = host_id()
    server, port, handler = _listen()
    redirect_uri = f"http://127.0.0.1:{port}{CALLBACK_PATH}"
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier, challenge = pkce_pair()
    client_id = reg.get("client_id") or "dynamic_agent_client"
    params = {"client_id": client_id, "ext_agent_host_id": hid, "response_type": "code", "redirect_uri": redirect_uri,
              "scope": SCOPES, "resource": RESOURCE, "state": state, "nonce": nonce,
              "code_challenge_method": "S256", "code_challenge": challenge}
    if client_id == "dynamic_agent_client":
        params["agent_name_hint"] = AGENT_NAME
    elif reg.get("email"):
        params["login_hint"] = reg["email"]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        open_url(authorize_url(params))
        if not handler.done.wait(timeout):
            raise PlanError("A bejelentkezés nem fejeződött be időben (5 perc).", code="login_timeout")
    finally:
        server.shutdown()
        server.server_close()
    res = handler.result
    if res.get("state") != state:
        raise PlanError("A bejelentkezés válasza nem ehhez a kéréshez tartozik (state).", code="login_failed")
    if res.get("error"):
        if res["error"] == "access_denied":
            raise PlanError("Az engedélyezést elutasítottad, így a ChatGPT-előfizetés nem használható.", code="login_denied")
        raise PlanError(f"OpenAI-bejelentkezési hiba: {res['error']}", code="login_failed")
    issued = res.get("client_id") or (client_id if client_id != "dynamic_agent_client" else None)
    if not issued or (client_id != "dynamic_agent_client" and issued != client_id):
        raise PlanError("A regisztráció nem adott vissza érvényes kliensazonosítót.", code="login_failed")
    tok = _post_form(TOKEN_URL, {"grant_type": "authorization_code", "client_id": issued, "code": res.get("code", ""),
                                 "code_verifier": verifier, "redirect_uri": redirect_uri, "resource": RESOURCE})
    claims = check_id_token(tok.get("id_token", ""), issued, nonce)
    scopes = set((tok.get("scope") or "").split())
    _write("registration.json", {"client_id": issued, "host_id": hid, "email": claims.get("email"), "sub": claims["sub"]})
    if PLAN_SCOPE not in scopes:
        raise PlanError("Bejelentkeztél, de a ChatGPT-előfizetés használatát nem engedélyezted. Próbáld újra, és engedélyezd.", code="plan_not_granted")
    _save_tokens(tok, issued)
    return {"email": claims.get("email"), "plan": True}


def _save_tokens(tok: dict, client_id: str) -> None:
    if not tok.get("access_token") or not tok.get("refresh_token"):
        raise PlanError("Az OpenAI nem adott vissza teljes tokenkészletet.", code="login_failed")
    _write("tokens.json", {"client_id": client_id, "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                           "id_token": tok.get("id_token", ""), "scope": tok.get("scope", ""),
                           "expires_at": time.time() + int(tok.get("expires_in") or 3600)})


def status() -> dict:
    tok, reg = _read("tokens.json"), _read("registration.json")
    return {"logged_in": bool(tok.get("refresh_token")), "email": reg.get("email"), "usage_url": USAGE_URL}


def access_token() -> str:
    with _lock():
        tok = _read("tokens.json")
        if not tok.get("refresh_token"):
            raise PlanError("Nem vagy bejelentkezve a ChatGPT-fiókoddal: ⚙ → „Continue with ChatGPT”.", code="not_signed_in")
        if tok.get("expires_at", 0) - time.time() > 120:
            return tok["access_token"]
        try:
            new = _post_form(TOKEN_URL, {"grant_type": "refresh_token", "client_id": tok["client_id"],
                                         "refresh_token": tok["refresh_token"], "resource": RESOURCE})
        except PlanError as exc:
            if any(c in str(exc) for c in ("invalid_grant", "refresh_token", "token_expired")):
                (_dir() / "tokens.json").unlink(missing_ok=True)
                raise PlanError("A ChatGPT-bejelentkezés lejárt: jelentkezz be újra (⚙ → „Continue with ChatGPT”).", code="signin_expired") from None
            raise
        new.setdefault("refresh_token", tok["refresh_token"])
        new.setdefault("id_token", tok.get("id_token", ""))
        new.setdefault("scope", tok.get("scope", ""))
        _save_tokens(new, tok["client_id"])
        return new["access_token"]


def logout() -> dict:
    tok = _read("tokens.json")
    revoked = False
    if tok.get("refresh_token"):
        try:
            with urllib.request.urlopen(OIDC_CONFIG_URL, timeout=15) as resp:
                endpoint = json.loads(resp.read().decode()).get("revocation_endpoint")
            if endpoint:
                _post_form(endpoint, {"token": tok["refresh_token"], "token_type_hint": "refresh_token", "client_id": tok["client_id"]})
                revoked = True
        except (PlanError, OSError, ValueError):
            revoked = False
    (_dir() / "tokens.json").unlink(missing_ok=True)
    return {"logged_in": False, "revoked": revoked}


# ── Modellek és inferencia ───────────────────────────────────────────────────────────────────────────

def _api(path: str, body: Optional[dict] = None, timeout: int = 30):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"Authorization": f"Bearer {access_token()}", "Content-Type": "application/json",
                                          "Accept": "text/event-stream" if body is not None else "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        raise PlanError(describe_error(exc.code, body, exc.headers.get("x-request-id")), code=error_code(body)) from None
    except (urllib.error.URLError, OSError) as exc:
        raise PlanError(f"Az OpenAI API nem érhető el: {exc}", code="openai_unreachable") from None


def describe_error(status_code: int, body: str, request_id: Optional[str] = None) -> str:
    code, msg = None, body[:300]
    try:
        data = json.loads(body)
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        code, msg = err.get("code"), err.get("message") or data.get("detail") or msg
    except ValueError:
        pass
    hint = {"subscription_sharing_usage_limit_exceeded": f"Elérted a ChatGPT-előfizetésed keretét. Kezelés: {USAGE_URL}",
            "subscription_sharing_user_not_eligible": "Ehhez a fiókhoz vagy munkaterülethez nem érhető el az előfizetés-használat.",
            "subscription_sharing_unsupported_capability": "A kért eszköz vagy modell nem támogatott az előfizetéses módban."}.get(code or "")
    rid = f" (kérésazonosító: {request_id})" if request_id else ""
    return f"{hint or 'OpenAI-hiba'} [{status_code}{', ' + code if code else ''}] {'' if hint else msg}{rid}".strip()


def list_models() -> list:
    with _api("/models") as resp:
        data = json.loads(resp.read().decode())
    items = data.get("models") or data.get("data") or []
    return [{"slug": m.get("slug") or m.get("id"), "name": m.get("display_name") or m.get("slug") or m.get("id")}
            for m in items if m.get("visibility", "list") == "list"]


def parse_sse(lines) -> dict:
    """A Responses-stream eseményeiből: szöveg, modell, használat. Csak `response.completed` jelent sikert."""
    text, event_data, final = [], [], None
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n") if isinstance(raw, bytes) else raw.rstrip("\r\n")
        if line.startswith("data:"):
            event_data.append(line[5:].strip())
            continue
        if line or not event_data:
            continue
        payload = "\n".join(event_data)
        event_data = []
        if payload == "[DONE]":
            break
        try:
            ev = json.loads(payload)
        except ValueError:
            continue
        kind = ev.get("type")
        if kind == "response.output_text.delta":
            text.append(ev.get("delta") or "")
        elif kind == "response.completed":
            final = ev.get("response") or {}
            break
        elif kind in ("response.failed", "response.incomplete", "error"):
            err = (ev.get("response") or {}).get("error") or ev.get("error") or {}
            code = err.get("code") or kind
            body = json.dumps({"error": {"code": code, "message": err.get("message")}})
            raise PlanError(describe_error(400, body), code=error_code(body))
    if final is None:
        raise PlanError("Az OpenAI válasza befejezés nélkül szakadt meg.", code="stream_incomplete")
    out = "".join(text)
    if not out:
        for item in final.get("output") or []:
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    out += part.get("text") or ""
    return {"text": out, "model": final.get("model"), "usage": final.get("usage") or {},
            "web_searches": sum(1 for i in final.get("output") or [] if i.get("type") == "web_search_call")}


def responses_body(system: str, user: str, schema: dict, model: str, tools: bool) -> dict:
    body = {"model": model, "instructions": system, "store": False, "stream": True,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": user}]}],
            "text": {"format": {"type": "json_schema", "name": "fonat_result", "schema": schema, "strict": True}}}
    if tools:
        body["tools"] = [{"type": "web_search"}]
    return body


def run(system: str, user: str, schema: dict, model: str, tools: bool, timeout: int) -> dict:
    if not model:
        models = list_models()
        if not models:
            raise PlanError("A ChatGPT-fiókodhoz nem érhető el modell az előfizetéses módban.", code="no_models")
        model = models[0]["slug"]
    with _api("/responses", responses_body(system, user, schema, model, tools), timeout=timeout) as resp:
        out = parse_sse(resp)
    out.setdefault("model", model)
    return out
