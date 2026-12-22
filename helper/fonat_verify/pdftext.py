"""PDF → szöveg, külső könyvtár nélkül (csak az idézetkereséshez; nem teljes PDF-értelmező).

Amit kezel: közvetlen és tömörített objektumok (ObjStm), FlateDecode-folyamok, oldalfa és öröklött erőforrások,
betűkészletenkénti ToUnicode-táblák (bfchar/bfrange), egyszerű betűkészletek cp1252-kódolással, Tj/TJ/'/" operátorok.
Amit nem: titkosított PDF, képként beolvasott (szkennelt) oldal, más tömörítések. Ilyenkor üres vagy hiányos a szöveg,
és a hívó „nem vizsgálható” állapotot ad – sosem állítunk egyezést olyan szövegre, amit nem tudtunk kinyerni.
"""

from __future__ import annotations

import re
import string
import unicodedata
import zlib

MAX_OBJECTS = 200000
MAX_TEXT = 5_000_000

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_REF = re.compile(rb"(\d+)\s+\d+\s+R\b")


class PdfError(ValueError):
    pass


def _inflate(data: bytes) -> bytes:
    try:
        return zlib.decompress(data)
    except zlib.error:
        d = zlib.decompressobj()
        try:
            return d.decompress(data)  # csonka vagy hibás folyam: ami kijön
        except zlib.error:
            return b""


def _stream(body: bytes):
    """(szótár, dekódolt adat | None) egy objektum törzséből."""
    m = re.search(rb"stream\r?\n", body)
    if not m or body[:m.start()].rstrip().endswith(b"end"):
        return body, None
    head = body[:m.start()]
    end = body.rfind(b"endstream")
    data = body[m.end():end if end > m.end() else len(body)]
    filters = re.findall(rb"/(\w+Decode)\b", head.split(b"/DecodeParms")[0])
    if any(f != b"FlateDecode" for f in filters):
        return head, None  # kép vagy más tömörítés: nem kell
    if filters:
        data = _inflate(data.rstrip(b"\r\n"))
    return head, data


class Pdf:
    def __init__(self, data: bytes):
        if not data.lstrip()[:5].startswith(b"%PDF"):
            raise PdfError("nem PDF")
        if re.search(rb"/Encrypt\b", data[-4096:]) or re.search(rb"trailer[^>]*?/Encrypt\b", data):
            raise PdfError("titkosított PDF")
        self.objs: dict[int, bytes] = {}
        self.streams: dict[int, bytes] = {}
        self._read(data)

    def _read(self, data: bytes) -> None:
        starts = [(int(m.group(1)), m.end()) for m in _OBJ.finditer(data)][:MAX_OBJECTS]
        for i, (num, start) in enumerate(starts):
            nxt = starts[i + 1][1] if i + 1 < len(starts) else len(data)
            end = data.find(b"endobj", start, nxt)
            body = data[start:end if end != -1 else nxt]
            head, stream = _stream(body)
            self.objs[num] = head
            if stream is not None:
                self.streams[num] = stream
        for num in list(self.streams):  # tömörített objektumok (ObjStm)
            head = self.objs.get(num, b"")
            if re.search(rb"/Type\s*/ObjStm\b", head):
                self._objstm(head, self.streams[num])

    def _objstm(self, head: bytes, data: bytes) -> None:
        n = re.search(rb"/N\s+(\d+)", head)
        first = re.search(rb"/First\s+(\d+)", head)
        if not n or not first:
            return
        nums = [int(x) for x in data[:int(first.group(1))].split()]
        pairs = list(zip(nums[0::2], nums[1::2]))[:int(n.group(1))]
        base = int(first.group(1))
        for k, (num, off) in enumerate(pairs):
            end = base + pairs[k + 1][1] if k + 1 < len(pairs) else len(data)
            self.objs.setdefault(num, data[base + off:end])

    def get(self, num: int) -> bytes:
        return self.objs.get(num, b"")

    def deref(self, value: bytes) -> bytes:
        m = re.fullmatch(rb"\s*(\d+)\s+\d+\s+R\s*", value)
        return self.get(int(m.group(1))) if m else value


def _entry(d: bytes, key: bytes) -> bytes | None:
    """Egy kulcs nyers értéke a szótárban (hivatkozás, név, tömb vagy beágyazott szótár)."""
    m = re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s*", d)
    if not m:
        return None
    rest = d[m.end():]
    if rest.startswith(b"<<"):
        depth, i = 0, 0
        while i < len(rest) - 1:
            if rest[i:i + 2] == b"<<":
                depth, i = depth + 1, i + 2
                continue
            if rest[i:i + 2] == b">>":
                depth, i = depth - 1, i + 2
                if depth == 0:
                    return rest[:i]
                continue
            i += 1
        return rest
    if rest.startswith(b"["):
        end = rest.find(b"]")
        return rest[:end + 1] if end != -1 else rest
    m2 = re.match(rb"\d+\s+\d+\s+R|/[^\s/<>\[\]()]+|[^\s/<>\[\]]+", rest)
    return m2.group(0) if m2 else None


# ── Betűkészlet-táblák ───────────────────────────────────────────────────────────────────────────────

def _hex_to_text(h: bytes) -> str:
    raw = bytes.fromhex(h.decode("ascii", "ignore") + ("0" if len(h) % 2 else ""))
    try:
        return raw.decode("utf-16-be")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def parse_cmap(data: bytes) -> tuple[dict, int]:
    """ToUnicode CMap → ({kód-bájtok: szöveg}, kódhossz bájtban)."""
    table: dict[bytes, str] = {}
    width = 0
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            table[bytes.fromhex(src.decode())] = _hex_to_text(dst)
            width = max(width, len(src) // 2)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block):
            n = len(lo) // 2
            width = max(width, n)
            a, b = int(lo, 16), int(hi, 16)
            if b - a > 65535:
                continue
            if dst.startswith(b"["):
                for k, item in enumerate(re.findall(rb"<([0-9A-Fa-f]*)>", dst)):
                    table[(a + k).to_bytes(n, "big")] = _hex_to_text(item)
            else:
                start = bytes.fromhex(dst[1:-1].decode())
                base = int.from_bytes(start, "big") if start else 0
                for k in range(b - a + 1):
                    try:
                        table[(a + k).to_bytes(n, "big")] = (base + k).to_bytes(len(start), "big").decode("utf-16-be")
                    except (UnicodeDecodeError, OverflowError):
                        pass
    return table, width or 1


_DIACRITIC = {"ACUTE": "acute", "GRAVE": "grave", "DIAERESIS": "dieresis", "CIRCUMFLEX": "circumflex", "TILDE": "tilde",
              "DOUBLE ACUTE": "hungarumlaut", "CARON": "caron", "CEDILLA": "cedilla", "OGONEK": "ogonek", "RING ABOVE": "ring",
              "BREVE": "breve", "MACRON": "macron", "DOT ABOVE": "dotaccent", "STROKE": "slash"}


def _glyph_table() -> dict:
    """Adobe-glifnevek → Unicode: ASCII, gyakori írásjelek, és a latin ékezetes betűk (pl. ohungarumlaut = ő)."""
    t = {c: c for c in string.ascii_letters}
    digits = "zero one two three four five six seven eight nine".split()
    t.update({name: str(i) for i, name in enumerate(digits)})
    t.update({"space": " ", "nbspace": "\u00a0", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$", "percent": "%",
              "ampersand": "&", "quotesingle": "'", "quoteright": "\u2019", "quoteleft": "\u2018", "parenleft": "(", "parenright": ")",
              "asterisk": "*", "plus": "+", "comma": ",", "hyphen": "-", "period": ".", "slash": "/", "colon": ":", "semicolon": ";",
              "less": "<", "equal": "=", "greater": ">", "question": "?", "at": "@", "bracketleft": "[", "backslash": "\\",
              "bracketright": "]", "asciicircum": "^", "underscore": "_", "grave": "`", "braceleft": "{", "bar": "|", "braceright": "}",
              "asciitilde": "~", "endash": "\u2013", "emdash": "\u2014", "quotedblleft": "\u201c", "quotedblright": "\u201d",
              "quotedblbase": "\u201e", "quotesinglbase": "\u201a", "bullet": "\u2022", "ellipsis": "\u2026", "fi": "fi", "fl": "fl",
              "ff": "ff", "ffi": "ffi", "ffl": "ffl", "minus": "\u2212", "degree": "\u00b0", "section": "\u00a7", "copyright": "\u00a9",
              "registered": "\u00ae", "germandbls": "\u00df", "ae": "\u00e6", "AE": "\u00c6", "oe": "\u0153", "OE": "\u0152",
              "dotlessi": "\u0131", "periodcentered": "\u00b7", "guillemotleft": "\u00ab", "guillemotright": "\u00bb",
              "paragraph": "\u00b6", "dagger": "\u2020", "trademark": "\u2122", "euro": "\u20ac"})
    for cp in range(0xC0, 0x180):
        name = unicodedata.name(chr(cp), "")
        m = re.fullmatch(r"LATIN (CAPITAL|SMALL) LETTER ([A-Z]) WITH (.+)", name)
        if m and m.group(3) in _DIACRITIC:
            base = m.group(2) if m.group(1) == "CAPITAL" else m.group(2).lower()
            t[base + _DIACRITIC[m.group(3)]] = chr(cp)
    return t


GLYPHS = _glyph_table()
_BASE = {b"WinAnsiEncoding": "cp1252", b"MacRomanEncoding": "mac_roman", b"StandardEncoding": "latin-1"}


def glyph_char(name: str) -> str:
    if name in GLYPHS:
        return GLYPHS[name]
    m = re.fullmatch(r"uni([0-9A-Fa-f]{4})+", name) or re.fullmatch(r"u([0-9A-Fa-f]{4,6})", name)
    if m:
        hexes = re.findall(r"[0-9A-Fa-f]{4}", name[3:]) if name.startswith("uni") else [name[1:]]
        try:
            return "".join(chr(int(h, 16)) for h in hexes)
        except ValueError:
            return ""
    return ""


class Font:
    def __init__(self, pdf: Pdf, ref: bytes):
        d = pdf.deref(ref)
        self.cmap, self.width = {}, 1
        self.codec, self.diff = "cp1252", {}
        self.two_byte = bool(re.search(rb"/Subtype\s*/Type0\b", d))
        enc = _entry(d, b"Encoding")
        if enc:
            if enc.startswith(b"/"):
                self.codec = _BASE.get(enc[1:], "cp1252")
            else:
                ed = pdf.deref(enc)
                base = _entry(ed, b"BaseEncoding")
                if base and base.startswith(b"/"):
                    self.codec = _BASE.get(base[1:], "cp1252")
                diffs = _entry(ed, b"Differences") or b""
                code = 0
                for tok in re.findall(rb"\d+|/[^\s/\[\]]+", diffs):
                    if tok.startswith(b"/"):
                        self.diff[code] = glyph_char(tok[1:].decode("latin-1"))
                        code += 1
                    else:
                        code = int(tok)
        tu = _entry(d, b"ToUnicode")
        if tu:
            m = _REF.match(tu)
            data = pdf.streams.get(int(m.group(1))) if m else None
            if data:
                self.cmap, self.width = parse_cmap(data)
        if self.two_byte and not self.cmap:
            self.width = 2

    def decode(self, raw: bytes) -> str:
        if not self.cmap:
            if self.two_byte:
                return ""
            if not self.diff:
                return raw.decode(self.codec, errors="replace")
            return "".join(self.diff[b] if b in self.diff else bytes([b]).decode(self.codec, errors="replace") for b in raw)
        out, i, w = [], 0, self.width
        while i < len(raw):
            for size in (w, 1) if w > 1 else (1,):
                chunk = raw[i:i + size]
                if chunk in self.cmap:
                    out.append(self.cmap[chunk])
                    i += size
                    break
            else:
                out.append("" if w > 1 else chr(raw[i]))
                i += w if w > 1 else 1
        return "".join(out)


# ── Tartalomfolyamok ─────────────────────────────────────────────────────────────────────────────────

_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}


def _tokens(data: bytes):
    i, n = 0, len(data)
    while i < n:
        c = data[i:i + 1]
        if c in b" \t\r\n\f\x00":
            i += 1
        elif c == b"%":
            j = data.find(b"\n", i)
            i = n if j == -1 else j + 1
        elif c == b"(":
            depth, buf, i = 1, bytearray(), i + 1
            while i < n and depth:
                ch = data[i:i + 1]
                if ch == b"\\":
                    nx = data[i + 1:i + 2]
                    if nx in _ESC:
                        buf += _ESC[nx]
                        i += 2
                    elif nx.isdigit():
                        m = re.match(rb"[0-7]{1,3}", data[i + 1:i + 4])
                        buf.append(int(m.group(0), 8) & 0xFF)
                        i += 1 + len(m.group(0))
                    else:
                        i += 2  # sortörés-folytatás vagy ismeretlen
                    continue
                if ch == b"(":
                    depth += 1
                elif ch == b")":
                    depth -= 1
                    if not depth:
                        i += 1
                        break
                buf += ch
                i += 1
            yield ("str", bytes(buf))
        elif c == b"<" and data[i + 1:i + 2] != b"<":
            j = data.find(b">", i)
            j = n if j == -1 else j
            h = re.sub(rb"[^0-9A-Fa-f]", b"", data[i + 1:j])
            yield ("str", bytes.fromhex((h + (b"0" if len(h) % 2 else b"")).decode()))
            i = j + 1
        elif c in b"[]":
            yield (c.decode(), None)
            i += 1
        elif c == b"/":
            m = re.match(rb"/[^\s/<>\[\]()%]*", data[i:])
            yield ("name", m.group(0)[1:])
            i += len(m.group(0))
        elif data[i:i + 2] in (b"<<", b">>"):
            i += 2
        else:
            m = re.match(rb"[^\s/<>\[\]()%]+", data[i:])
            tok = m.group(0) if m else data[i:i + 1]
            i += len(tok)
            if re.fullmatch(rb"[-+]?\d*\.?\d+", tok):
                yield ("num", float(tok))
            else:
                yield ("op", tok)


def content_text(data: bytes, fonts: dict) -> str:
    out, font, stack, arr = [], None, [], None
    default = Font.__new__(Font)
    default.cmap, default.width, default.two_byte, default.codec, default.diff = {}, 1, False, "cp1252", {}
    for kind, val in _tokens(data):
        if kind == "[":
            arr = []
            continue
        if kind == "]":
            stack.append(("arr", arr or []))
            arr = None
            continue
        if arr is not None:
            arr.append((kind, val))
            continue
        if kind != "op":
            stack.append((kind, val))
            continue
        f = font or default
        if val == b"Tf":
            names = [v for k, v in stack if k == "name"]
            font = fonts.get(names[-1]) if names else None
        elif val in (b"Tj", b"'", b'"'):
            strs = [v for k, v in stack if k == "str"]
            if val != b"Tj":
                out.append("\n")
            if strs:
                out.append(f.decode(strs[-1]))
        elif val == b"TJ":
            items = next((v for k, v in reversed(stack) if k == "arr"), [])
            for k, v in items:
                if k == "str":
                    out.append(f.decode(v))
                elif k == "num" and v < -200:
                    out.append(" ")
        elif val in (b"Td", b"TD", b"T*", b"Tm", b"BT", b"ET"):
            out.append(" " if val in (b"Td", b"TD", b"Tm") else "\n")
        stack = []
    return "".join(out)


def _font_map(pdf: Pdf, page: bytes, cache: dict) -> dict:
    res, node, seen = None, page, set()
    while node and res is None and len(seen) < 50:
        res = _entry(node, b"Resources")
        if res is None:
            parent = _entry(node, b"Parent")
            m = _REF.match(parent or b"")
            if not m or int(m.group(1)) in seen:
                break
            seen.add(int(m.group(1)))
            node = pdf.get(int(m.group(1)))
    fonts_d = _entry(pdf.deref(res), b"Font") if res else None
    out = {}
    if fonts_d:
        for name, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+\d+\s+R", pdf.deref(fonts_d)):
            key = int(num)
            if key not in cache:
                cache[key] = Font(pdf, num + b" 0 R")
            out[name] = cache[key]
    return out


def _pages(pdf: Pdf) -> list:
    root = None
    for num, d in pdf.objs.items():
        if re.search(rb"/Type\s*/Catalog\b", d):
            root = d
            break
    ordered, seen = [], set()

    def walk(num: int, depth: int = 0):
        if num in seen or depth > 50:
            return
        seen.add(num)
        d = pdf.get(num)
        if re.search(rb"/Type\s*/Pages\b", d):
            kids = _entry(d, b"Kids") or b""
            for m in _REF.finditer(pdf.deref(kids)):
                walk(int(m.group(1)), depth + 1)
        elif re.search(rb"/Type\s*/Page\b", d):
            ordered.append(num)

    pages_ref = _entry(root, b"Pages") if root else None
    m = _REF.match(pages_ref or b"")
    if m:
        walk(int(m.group(1)))
    if not ordered:  # sérült oldalfa: objektumsorrend
        ordered = [n for n, d in sorted(pdf.objs.items()) if re.search(rb"/Type\s*/Page\b", d)]
    return ordered


def _content_streams(pdf: Pdf, contents: bytes) -> list:
    """A /Contents lehet egy folyamra mutató hivatkozás, egy tömb, vagy egy tömbre mutató hivatkozás."""
    m = _REF.fullmatch(contents.strip())
    if m and int(m.group(1)) in pdf.streams:
        return [pdf.streams[int(m.group(1))]]
    arr = pdf.get(int(m.group(1))) if m else contents
    return [pdf.streams.get(int(r.group(1)), b"") for r in _REF.finditer(arr)]


def extract(data: bytes) -> str:
    pdf = Pdf(data)
    fonts_cache, parts, size = {}, [], 0
    for num in _pages(pdf):
        page = pdf.get(num)
        fonts = _font_map(pdf, page, fonts_cache)
        text = content_text(b"\n".join(_content_streams(pdf, _entry(page, b"Contents") or b"")), fonts)
        parts.append(text)
        size += len(text)
        if size > MAX_TEXT:
            break
    return "\n".join(parts)
