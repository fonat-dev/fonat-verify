"""FONAT forrásellenőrző: a modell által hivatkozott oldalakat a FONAT maga tölti le, és megnézi, benne van-e az idézet.

ARO-elv: egy forrás csak akkor számít igazoltnak, ha a FONAT ténylegesen letöltötte, és megtalálta benne az idézetet.

fonat_access értékek:
  found        – az idézet (normalizálva) szó szerint megvan az oldal szövegében
  partial      – az idézet nagyobb része megvan (pl. kis eltérés, rövidítés, átírás)
  not_found    – az oldal letöltve, de az idézet nincs benne (vagy az oldal szövege JavaScripttel töltődik)
  fetch_failed – az oldal nem érhető el (hiba, időtúllépés, HTTP-hiba)
  blocked      – nem http(s) cím, vagy helyi/privát hálózati cél (biztonsági tiltás)
  unsupported  – nem szöveges tartalom (kép, videó), olyan PDF, amelyből nem nyerhető ki szöveg (pl. szkennelt),
                 vagy videóplatform-oldal (YouTube, TikTok, Vimeo…): ezeket a FONAT nem tölti le automatikusan,
                 mert a platformok feltételei tiltják az automatizált hozzáférést (pl. YouTube ToS, 2023-12-15)

Biztonság: a letöltés csak nyilvános (is_global) IP-címre megy; a kapcsolat a MÁR ELLENŐRZÖTT címre épül fel
(DNS-rebinding ellen), a TLS-ellenőrzés és az SNI az eredeti gépnévvel történik.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import html
import http.client
import ipaddress
import re
import socket
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import pdftext

USER_AGENT = "Mozilla/5.0 (compatible; FONAT-Verify/0.1; source validation of user-requested fact check)"
MAX_BYTES = 3 * 1024 * 1024
MAX_PDF_BYTES = 20 * 1024 * 1024
TIMEOUT = 15
MAX_REDIRECTS = 5
TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml", "application/xml", "text/xml")
# Videóplatformok: automatikus letöltés nélkül „unsupported” (a feltételeik tiltják a robotos hozzáférést).
VIDEO_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com", "tiktok.com", "vimeo.com", "dailymotion.com", "twitch.tv")


def is_video_platform(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS)


class Blocked(Exception):
    pass


def iri_to_uri(url: str) -> str:
    """Ékezetes (IRI) cím → küldhető URI: domain IDNA-val, útvonal/lekérdezés százalékos kódolással (a meglévő %XX marad)."""
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.hostname or ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    netloc = host + (f":{parts.port}" if parts.port else "")
    if parts.username:
        netloc = "@" + netloc  # hitelesítési adatot nem küldünk tovább
    path = urllib.parse.quote(parts.path, safe="/%:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(parts.query, safe="=&%:@!$'()*+,;/?-._~")
    return urllib.parse.urlunsplit((parts.scheme, netloc.lstrip("@"), path, query, ""))


def _resolve_public(host: str, port: int, allow_private: bool) -> list:
    """A gépnév összes címe; ha bármelyik nem nyilvános (és nem teszt), tiltás."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise urllib.error.URLError(f"névfeloldási hiba: {exc}") from None
    if not allow_private:
        for info in infos:
            if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
                raise Blocked("helyi vagy privát hálózati cím")
    return infos


def check_url(url: str, allow_private: bool = False) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Blocked("csak http(s) cím tölthető le")
    if allow_private:
        return url
    _resolve_public(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), False)
    return url


def _pinned_connect(allow_private: bool):
    """socket.create_connection helyett: a csatlakozás előtt újra felold és ellenőriz, és a MÁR ellenőrzött címhez
    csatlakozik – így egy közbeni DNS-válaszcsere (rebinding) nem vihet privát címre."""
    def create(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *args, **kwargs):
        host, port = address
        last = None
        for family, socktype, proto, _canon, sockaddr in _resolve_public(host, port, allow_private):
            sock = socket.socket(family, socktype, proto)
            try:
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                return sock
            except OSError as exc:
                last = exc
                sock.close()
        raise last or OSError("nincs elérhető cím")
    return create


class _PinnedHTTPConnection(http.client.HTTPConnection):
    allow_private = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _pinned_connect(self.allow_private)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    allow_private = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _pinned_connect(self.allow_private)


def _opener(allow_private: bool):
    http_cls = type("PinnedHTTP", (_PinnedHTTPConnection,), {"allow_private": allow_private})
    https_cls = type("PinnedHTTPS", (_PinnedHTTPSConnection,), {"allow_private": allow_private})

    class H(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(http_cls, req)

    class HS(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(https_cls, req, context=self._context)

    # Proxy nélkül: a környezeti proxy megkerülné a címellenőrzést.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), H(), HS(), _RedirectGuard(allow_private))


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private: bool):
        self.allow_private = allow_private
        self.count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        if self.count > MAX_REDIRECTS:
            raise urllib.error.URLError("túl sok átirányítás")
        check_url(newurl, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip_depth = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "td", "section", "article"):
            self.parts.append(" ")
        if tag == "meta":
            a = dict(attrs)
            if a.get("name", "").lower() in ("description", "og:description") or a.get("property", "").lower() in ("og:description", "og:title"):
                self.parts.append(" " + (a.get("content") or "") + " ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:  # hibás HTML: a lehető legtöbbet tartsuk meg
        pass
    return html.unescape(" ".join(parser.parts))


_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "‟": '"', "’": "'", "‘": "'", "‚": "'", "–": "-", "—": "-", " ": " "})


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").translate(_QUOTES).casefold()
    text = re.sub(r"[^\w]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def match_quote(quote: str, page_text: str) -> str:
    q, page = normalize(quote), normalize(page_text)
    if len(q) < 12:
        return "not_found" if q not in page or not q else "found"
    if q in page:
        return "found"
    words = q.split()
    if len(words) < 6:
        return "not_found"
    # Három nagyjából egyforma darab: ha legalább kettő szó szerint megvan, „részben” egyezik.
    size = max(3, len(words) // 3)
    chunks = [" ".join(words[i:i + size]) for i in range(0, len(words), size)][:3]
    hits = sum(1 for c in chunks if len(c) >= 15 and c in page)
    return "partial" if hits >= 2 else "not_found"


def fetch_text(url: str, allow_private: bool = False) -> dict:
    url = iri_to_uri(url)
    check_url(url, allow_private)
    opener = _opener(allow_private)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "text/html,text/plain;q=0.9,application/pdf;q=0.8,*/*;q=0.5",
                                               "Accept-Language": "hu,en;q=0.8,*;q=0.5"})
    with opener.open(req, timeout=TIMEOUT) as resp:
        ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        head = resp.read(1024)
        is_pdf = ctype == "application/pdf" or head.lstrip().startswith(b"%PDF")
        limit = MAX_PDF_BYTES if is_pdf else MAX_BYTES
        body = head + resp.read(limit + 1 - len(head))
        final_url = resp.geturl()
        status = resp.status
        charset = resp.headers.get_content_charset() or "utf-8"
    if is_pdf:
        if len(body) > MAX_PDF_BYTES:
            return {"status": status, "final_url": final_url, "content_type": "application/pdf", "text": None,
                    "note": f"a PDF túl nagy (több mint {MAX_PDF_BYTES // (1024 * 1024)} MB)"}
        try:
            text = pdftext.extract(body)
        except (pdftext.PdfError, ValueError, MemoryError, RecursionError) as exc:
            return {"status": status, "final_url": final_url, "content_type": "application/pdf", "text": None, "note": f"PDF: {exc}"}
        if len(normalize(text)) < 50:
            return {"status": status, "final_url": final_url, "content_type": "application/pdf", "text": None,
                    "note": "a PDF-ből nem nyerhető ki szöveg (valószínűleg szkennelt)"}
        return {"status": status, "final_url": final_url, "content_type": "application/pdf", "text": text, "kind": "pdf"}
    if ctype and not ctype.startswith(TEXT_TYPES):
        return {"status": status, "final_url": final_url, "content_type": ctype, "text": None}
    raw = body[:MAX_BYTES].decode(charset, errors="replace")
    text = html_to_text(raw) if "html" in ctype or raw.lstrip().startswith("<") else raw
    return {"status": status, "final_url": final_url, "content_type": ctype, "text": text, "truncated": len(body) > MAX_BYTES}


def validate_evidence(ev: dict, allow_private: bool = False, cache: dict | None = None) -> dict:
    url = (ev.get("url") or "").strip()
    out = {"fonat_access": None, "fonat_checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if is_video_platform(url):
        out.update(fonat_access="unsupported", fonat_source_kind="video",
                   fonat_note="videóplatform: a FONAT nem tölti le automatikusan (a platform feltételei)")
        return out
    try:
        page = (cache or {}).get(url)
        if page is None:
            page = fetch_text(url, allow_private)
            if cache is not None:
                cache[url] = page
        out["fonat_http_status"] = page["status"]
        out["fonat_final_url"] = page["final_url"]
        if page.get("kind"):
            out["fonat_source_kind"] = page["kind"]
        if page["text"] is None:
            out["fonat_access"] = "unsupported"
            out["fonat_note"] = page.get("note") or f"nem szöveges tartalom ({page['content_type']})"
        else:
            out["fonat_access"] = match_quote(ev.get("quote") or "", page["text"])
            if out["fonat_access"] == "not_found" and len(normalize(page["text"])) < 400 and page.get("kind") != "pdf":
                out["fonat_note"] = "az oldal szövege valószínűleg JavaScripttel töltődik"
    except Blocked as exc:
        out["fonat_access"], out["fonat_note"] = "blocked", str(exc)
    except urllib.error.HTTPError as exc:
        out["fonat_access"], out["fonat_http_status"], out["fonat_note"] = "fetch_failed", exc.code, f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        out["fonat_access"], out["fonat_note"] = "fetch_failed", str(getattr(exc, "reason", exc))[:200]
    return out


def claim_confirmation(claim: dict) -> str:
    """Az állítás FONAT-igazolása a modell minősítésétől függetlenül.
    confirmed: van a minősítést alátámasztó forrás, amelyben az idézet megvan; weak: csak részleges egyezés;
    unconfirmed: a minősítéshez nincs igazolt forrás; not_applicable: vélemény / nem ellenőrizhető."""
    verdict = claim.get("verdict")
    if verdict in ("unverifiable", "opinion_not_checkable"):
        return "not_applicable"
    wanted = {"supported": {"supports"}, "partially_supported": {"supports", "contradicts"},
              "contradicted": {"contradicts"}}.get(verdict, set())
    states = [ev.get("fonat_access") for ev in claim.get("evidence", []) if ev.get("relationship") in wanted]
    if "found" in states:
        return "confirmed"
    if "partial" in states:
        return "weak"
    return "unconfirmed"


def validate_result(result: dict, allow_private: bool = False, workers: int = 6) -> dict:
    cache: dict = {}
    for claim in result.get("claims", []):
        # ugyanaz a cím ugyanazzal az idézettel egy állításon belül csak egyszer szerepeljen
        seen, unique = set(), []
        for ev in claim.get("evidence", []):
            key = ((ev.get("url") or "").strip(), (ev.get("quote") or "").strip())
            if key not in seen:
                seen.add(key)
                unique.append(ev)
        claim["evidence"] = unique
    evidence = [ev for claim in result.get("claims", []) for ev in claim.get("evidence", [])]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        checks = list(pool.map(lambda ev: validate_evidence(ev, allow_private, cache), evidence))
    for ev, check in zip(evidence, checks):
        ev.update(check)
    for claim in result.get("claims", []):
        claim["fonat_confirmation"] = claim_confirmation(claim)
    return result
