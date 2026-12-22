"""PDF-szövegkinyerő tesztjei kézzel összerakott PDF-ekkel (külső könyvtár és hálózat nélkül)."""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from fonat_verify import pdftext, validator  # noqa: E402


def make_pdf(content: bytes, font: bytes, compress: bool = False, extra: bytes = b"", objstm: bool = False) -> bytes:
    """Minimális PDF: katalógus → oldalfa → egy oldal, egy betűkészlet (F1), egy tartalomfolyam. Xref nem kell az olvasónak."""
    stream = zlib.compress(content) if compress else content
    filt = b" /Filter /FlateDecode" if compress else b""
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 /Resources << /Font << /F1 5 0 R >> >> >> endobj",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj",  # az erőforrást a szülőtől örökli
        b"4 0 obj << /Length %d%s >>\nstream\n" % (len(stream), filt) + stream + b"\nendstream endobj",
    ]
    if objstm:  # a betűkészlet-szótár tömörített objektumfolyamban
        inner = b"5 0 " + font
        header = b"5 0 "
        data = header + inner[len(header):]
        objs.append(b"9 0 obj << /Type /ObjStm /N 1 /First %d /Filter /FlateDecode >>\nstream\n" % len(header)
                    + zlib.compress(data) + b"\nendstream endobj")
    else:
        objs.append(b"5 0 obj " + font + b" endobj")
    return b"%PDF-1.7\n" + b"\n".join(objs) + extra + b"\ntrailer << /Root 1 0 R >>\n%%EOF\n"


SIMPLE = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"


class PdfTextTest(unittest.TestCase):
    def test_simple_font_tj_and_tj_array(self):
        content = b"BT /F1 12 Tf 72 720 Td (A L\\341nchidat 1849-ben adt\\341k \\341t.) Tj 0 -14 Td [(Linus)-300(Pauling) 20 (.)] TJ ET"
        text = pdftext.extract(make_pdf(content, SIMPLE))
        self.assertIn("A Lánchidat 1849-ben adták át.", text)
        self.assertIn("Linus Pauling.", text)

    def test_compressed_content_and_objstm_font(self):
        content = b"BT /F1 10 Tf (Compressed stream with escaped \\(parens\\) inside) Tj ET"
        text = pdftext.extract(make_pdf(content, SIMPLE, compress=True, objstm=True))
        self.assertIn("Compressed stream with escaped (parens) inside", text)

    def test_differences_hungarian_glyph_names(self):
        font = (b"<< /Type /Font /Subtype /Type1 /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding "
                b"/Differences [128 /ohungarumlaut /uhungarumlaut /Ohungarumlaut /uni0170] >> >>")
        text = pdftext.extract(make_pdf(b"BT /F1 12 Tf (t\\200r\\201 \\202 \\203) Tj ET", font))
        self.assertIn("tőrű Ő Ű", text)

    def test_type0_tounicode_bfrange_and_bfchar(self):
        cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange "
                b"1 beginbfrange <0001> <0003> <0041> endbfrange 1 beginbfchar <0004> <0151> endbfchar endcmap end end")
        font = b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H /ToUnicode 6 0 R >>"
        extra = b"\n6 0 obj << /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream endobj"
        text = pdftext.extract(make_pdf(b"BT /F1 12 Tf <0001000200030004> Tj ET", font, extra=extra))
        self.assertIn("ABCő", text)

    def test_type0_without_tounicode_gives_no_text(self):
        font = b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H >>"
        self.assertEqual(pdftext.extract(make_pdf(b"BT /F1 12 Tf <00010002> Tj ET", font)).strip(), "")

    def test_rejects_non_pdf_and_encrypted(self):
        with self.assertRaises(pdftext.PdfError):
            pdftext.extract(b"<html>nem pdf</html>")
        with self.assertRaises(pdftext.PdfError):
            pdftext.extract(make_pdf(b"BT (x) Tj ET", SIMPLE).replace(b"/Root 1 0 R", b"/Root 1 0 R /Encrypt 7 0 R"))

    @unittest.skipUnless(shutil.which("cupsfilter") or os.path.exists("/usr/sbin/cupsfilter"), "nincs cupsfilter")
    def test_macos_generated_pdf_with_hungarian_accents(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "hu.txt"
            src.write_text("Őrült időket élünk, ügyes űrhajósok repülnek.\n", encoding="utf-8")
            pdf = subprocess.run(["/usr/sbin/cupsfilter", "-m", "application/pdf", str(src)], capture_output=True, timeout=60).stdout
        if not pdf.startswith(b"%PDF"):
            self.skipTest("a cupsfilter nem adott PDF-et")
        self.assertEqual(validator.match_quote("Őrült időket élünk, ügyes űrhajósok repülnek.", pdftext.extract(pdf)), "found")


class ValidatorPdfTest(unittest.TestCase):
    def test_validator_reads_pdf_and_flags_scanned(self):
        import http.server
        import threading
        good = make_pdf(b"BT /F1 12 Tf (Linus Pauling is the only person to have been awarded two unshared Nobel Prizes.) Tj ET", SIMPLE)
        scanned = make_pdf(b"q 100 0 0 100 0 0 cm /Im1 Do Q", SIMPLE)  # csak kép, szöveg nincs

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = good if self.path.startswith("/good") else scanned
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")  # a tartalom alapján is felismeri
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            q = "Linus Pauling is the only person to have been awarded two unshared Nobel Prizes."
            ok = validator.validate_evidence({"url": base + "/good.pdf#page=25", "quote": q}, allow_private=True)
            bad = validator.validate_evidence({"url": base + "/scan.pdf", "quote": q}, allow_private=True)
        finally:
            srv.shutdown()
        self.assertEqual((ok["fonat_access"], ok.get("fonat_source_kind")), ("found", "pdf"))
        self.assertEqual(bad["fonat_access"], "unsupported")
        self.assertIn("szkennelt", bad["fonat_note"])


if __name__ == "__main__":
    unittest.main()
