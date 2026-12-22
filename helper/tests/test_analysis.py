"""Tartalomelemzés („Elemzés” feladat) tesztjei: hálózat és AI nélkül."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from fonat_verify import engine, prompts, providers, schema  # noqa: E402
from tests.test_host import Server, fake_result  # noqa: E402

TEXT = "CSAK MA! Az orvosok eltitkolják előled: ez a tea 7 nap alatt 10 kilót olvaszt le. Rendeld meg most, mielőtt elfogy!"
ANALYSIS = {
    "summary": "Fogyasztószer-reklám.", "content_type": "advertising_marketing", "purpose": "eladás", "risk": "high",
    "assessment": "Sürgetés és összeesküvés-keretezés.",
    "techniques": [
        {"technique": "scarcity_or_deadline", "quote": "Rendeld meg most, mielőtt elfogy!", "timestamp_seconds": None,
         "explanation": "Mesterséges hiány.", "strength": "high"},
        {"technique": "conspiracy_framing", "quote": "Az orvosok eltitkolják előled", "timestamp_seconds": None,
         "explanation": "Szakértők elleni bizalmatlanság.", "strength": "medium"},
        {"technique": "other", "quote": "ezt a mondatot nem írta senki", "timestamp_seconds": None, "explanation": "x", "strength": "low"},
    ],
    "missing_context": ["Nincs forrás a fogyásra."], "interests": ["a tea forgalmazója"], "strengths": [],
    "to_check": ["7 nap alatt 10 kiló"], "limitations": [],
}


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FONAT_VERIFY_RUNS": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_schema_strict_and_check(self):
        s = schema.ANALYSIS_SCHEMA
        self.assertEqual(set(s["required"]), set(s["properties"]))
        item = s["properties"]["techniques"]["items"]
        self.assertEqual(set(item["required"]), set(item["properties"]))
        self.assertEqual(schema.check_analysis_result(json.loads(json.dumps(ANALYSIS)))["risk"], "high")
        for bad in ({"techniques": "x"}, dict(ANALYSIS, risk="extreme"), dict(ANALYSIS, techniques=[{"technique": "lying", "strength": "low"}])):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(ValueError):
                schema.check_analysis_result(bad)

    def test_prompt_rules(self):
        s = prompts.analysis_system_prompt("hu", "quick")
        self.assertIn("same standard regardless of political side", s)
        self.assertIn("verbatim", s)
        self.assertIn("Hungarian", s)
        self.assertNotIn("transcript", s)  # a nyilvános változatban nincs átirat-ág
        self.assertIn('"timestamp_seconds": null', prompts.analysis_system_prompt("hu", "deep"))
        u = prompts.analysis_user_prompt(f"x {prompts.END} y", {"url": "u"}, [{"claim": "c", "verdict": "supported", "fonat_confirmation": "confirmed"}])
        self.assertEqual(u.count(prompts.END), 1)
        self.assertIn("Fact-check result", u)

    def test_text_analyze_only_no_web_tools(self):
        fake = providers.FakeProvider(analysis=ANALYSIS)
        stages = []
        out = engine.verify({"fake": fake}, {"text": TEXT, "provider": "fake", "lang": "hu", "task": "analyze"}, lambda s, m: stages.append(s))
        self.assertEqual(stages, ["analyze"])
        self.assertEqual(len(fake.calls), 1)
        self.assertFalse(fake.calls[0]["tools"])
        self.assertEqual(out["claims"], [])
        matches = [t["fonat_quote_match"] for t in out["analysis"]["techniques"]]
        self.assertEqual(matches, ["found", "found", "not_found"])
        self.assertEqual(out["meta"]["task"], "analyze")
        entry = json.loads(next(Path(self.tmp.name).glob("*.jsonl")).read_text().splitlines()[-1])
        self.assertEqual(entry["task"], "analyze")
        self.assertIn("analysis_raw_output", entry)

    def test_text_both_passes_fact_check_to_analysis(self):
        with Server() as srv:
            fake = providers.FakeProvider(fake_result(srv.base), analysis=ANALYSIS)
            out = engine.verify({"fake": fake}, {"text": "A Lánchíd 1849-ben nyílt meg. " * 3, "provider": "fake", "task": "both"},
                                allow_private=True)
        self.assertEqual(len(fake.calls), 2)
        self.assertTrue(fake.calls[0]["tools"])
        self.assertFalse(fake.calls[1]["tools"])
        self.assertIn("Fact-check result", fake.calls[1]["user"])
        self.assertIn("confirmed", fake.calls[1]["user"])  # a FONAT-megerősítés is átmegy az elemzéshez
        self.assertTrue(out["claims"])
        self.assertEqual(out["analysis"]["risk"], "high")

    def test_default_task_is_verify(self):
        fake = providers.FakeProvider({"claims": []})
        out = engine.verify({"fake": fake}, {"text": TEXT, "provider": "fake", "task": "hack"})
        self.assertIsNone(out["analysis"])
        self.assertEqual(len(fake.calls), 1)


if __name__ == "__main__":
    unittest.main()
