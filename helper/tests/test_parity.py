"""A böngészős újraellenőrzés (extension/browsercheck.js) ugyanúgy dönt-e, mint a segédprogram (validator.py)."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from fonat_verify import validator  # noqa: E402

JS = HERE.parent / "extension" / "browsercheck.js"
PAGE = ("A Széchenyi Lánchidat 1849. november 20-án adták át a forgalomnak. „Idézőjeles” mondat – gondolatjellel. "
        "Straße und Maße. Linus Pauling is the only person to have been awarded two unshared Nobel Prizes. ŐRÜLT IDŐK.")
QUOTES = [
    "A Széchenyi Lánchidat 1849. november 20-án adták át a forgalomnak.",
    "a  széchenyi   lánchidat 1849 november 20-án adták át a forgalomnak",
    '"Idézőjeles" mondat - gondolatjellel.',
    "Strasse und Masse.",
    "őrült idők",
    "Linus Pauling is the only person to have been awarded three unshared Nobel Prizes in total.",
    "Linus Pauling was never awarded anything by anyone at all ever.",
    "rövid",
    "",
    "Lánchíd",
]
CLAIMS = [
    {"verdict": "supported", "evidence": [{"relationship": "supports", "fonat_access": "found"}]},
    {"verdict": "supported", "evidence": [{"relationship": "context", "fonat_access": "found"}, {"relationship": "supports", "fonat_access": "partial"}]},
    {"verdict": "contradicted", "evidence": [{"relationship": "supports", "fonat_access": "found"}]},
    {"verdict": "partially_supported", "evidence": [{"relationship": "contradicts", "fonat_access": "found"}]},
    {"verdict": "unverifiable", "evidence": []},
    {"verdict": "opinion_not_checkable", "evidence": []},
]


@unittest.skipUnless(shutil.which("node"), "nincs node")
class ParityTest(unittest.TestCase):
    def test_js_matches_python(self):
        script = (f"const b = require({json.dumps(str(JS))});"
                  f"const page = {json.dumps(PAGE)}, quotes = {json.dumps(QUOTES)}, claims = {json.dumps(CLAIMS)};"
                  "console.log(JSON.stringify({norm: b.bcNormalize(page), match: quotes.map((q) => b.bcMatchQuote(q, page)),"
                  " conf: claims.map(b.bcClaimConfirmation)}));")
        out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout)
        self.assertEqual(out["norm"], validator.normalize(PAGE))
        self.assertEqual(out["match"], [validator.match_quote(q, PAGE) for q in QUOTES])
        self.assertEqual(out["conf"], [validator.claim_confirmation(c) for c in CLAIMS])
        self.assertIn("partial", out["match"])  # a részleges ág is le van fedve

    def test_candidates_and_origins(self):
        result = {"claims": [{"evidence": [
            {"url": "https://ods.od.nih.gov/x?a=1", "fonat_access": "fetch_failed", "fonat_http_status": 403},
            {"url": "https://ex.org/missing", "fonat_access": "fetch_failed", "fonat_http_status": 404},
            {"url": "https://app.example.com/a", "fonat_access": "not_found", "fonat_note": "az oldal szövege valószínűleg JavaScripttel töltődik"},
            {"url": "http://127.0.0.1/x", "fonat_access": "fetch_failed"},
            {"url": "https://ods.od.nih.gov/y", "fonat_access": "found"},
        ]}]}
        script = (f"const b = require({json.dumps(str(JS))}); const r = {json.dumps(result)};"
                  "const c = b.bcCandidates(r); console.log(JSON.stringify({c: c.map((x) => x.url), o: b.bcOrigins(c)}));")
        out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout)
        self.assertEqual(out["c"], ["https://ods.od.nih.gov/x?a=1", "https://app.example.com/a"])
        self.assertEqual(out["o"], ["https://ods.od.nih.gov/*", "https://app.example.com/*"])


if __name__ == "__main__":
    unittest.main()
