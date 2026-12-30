#!/usr/bin/env python3
"""Public comparison contract: score the delivered brief, not the selector's claims."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def run_cli(self, *args, data="", rc=0):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "bin/inflight"), "replay", *args],
                           cwd=self.home, env={"HOME": str(self.home), "INFLIGHT_LEARNING": "1", "PYTHONUTF8": "1"},
                           text=True, input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, rc, p.stderr or p.stdout[:90])
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(list(self.home.iterdir()))
        return json.loads(p.stdout) if not rc else None

    def test_scoped_delivery_beats_control_without_dropping_other_fields(self):
        report = self.run_cli("--json")
        self.assertEqual(report, self.run_cli("--json"))
        self.assertTrue(report["passed"])
        self.assertGreaterEqual(len(report["cases"]), 7)
        before, after = report["baseline"], report["complete-next"]
        self.assertGreater(after["exact_next"], before["exact_next"])
        self.assertGreater(report["global"]["unexpected_ids"], 0)
        self.assertEqual(after["unexpected_ids"], 0)
        self.assertEqual(after["missing_ids"], 0)
        self.assertGreater(after["expected_next"], after["exact_next"])  # deliberately unfillable case
        for case in report["cases"]:
            base, candidate = case["baseline"], case["complete-next"]
            self.assertLessEqual(candidate["bytes"], min(base["bytes"] + 256, 6000))
            self.assertGreaterEqual(candidate["exact_next"], base["exact_next"])
            self.assertEqual(candidate["missing_guards"], 0)
            self.assertTrue(case["passed"])

    def test_export_and_strict_external_scoring(self):
        pack = self.run_cli("--export")
        self.assertNotIn("expected_next", json.dumps(pack))
        self.assertNotIn("/Users/", json.dumps(pack))
        outputs = {c["name"]: "" for c in pack["cases"]}
        score = self.run_cli("--score", data=json.dumps(outputs))
        self.assertFalse(score["passed"])
        self.assertEqual(score["external"]["exact_next"], 0)
        self.assertGreater(score["external"]["missing_ids"], 0)
        first = next(iter(outputs))
        outputs[first] = "#badbee " + "界" * 2100
        score = self.run_cli("--score", data=json.dumps(outputs))
        self.assertFalse(score["passed"])
        self.assertGreater(score["external"]["unexpected_ids"], 0)
        self.assertGreater(score["external"]["over_budget"], 0)
        for invalid in ["{}", "not-json", json.dumps({**outputs, "extra": ""}),
                        json.dumps(outputs)[:-1] + f',"{first}":""}}', json.dumps({**outputs, first: False})]:
            self.run_cli("--score", data=invalid, rc=2)

    def test_fixed_cap_control_and_rule_keep_the_same_input_and_budget(self):
        report = self.run_cli("--json")
        # A global byte sum conceals whole-body eviction in the tight case.
        wide = report["wide-256"]
        self.assertGreater(wide["exact_next"], report["complete-next"]["exact_next"])
        self.assertLess(wide["bytes"], report["complete-next"]["bytes"])
        self.assertGreater(wide["missing_guards"], 0)
        oversized = next(c for c in report["cases"] if c["name"] == "oversize")
        self.assertGreater(oversized["wide-256"]["bytes"], oversized["baseline"]["bytes"] + 256)
        self.assertEqual(report["wide-256"]["expected_next"], report["baseline"]["expected_next"])
        tight = next(c for c in report["cases"] if c["name"] == "tight")
        self.assertEqual(tight["baseline"], tight["complete-next"])
        self.assertGreater(tight["baseline"]["bytes"], 5970)
        self.assertEqual(tight["wide-256"]["missing_guards"], 1)
        self.assertEqual(tight["complete-next"]["missing_guards"], 0)

    def test_matched_external_output_and_cost_of_padding(self):
        from agent_inflight import replay
        outputs = {c["name"]: replay._arms(c)["complete-next"] for c in replay.cases()}
        self.assertEqual(self.run_cli("--outputs", "complete-next"), outputs)
        self.assertNotEqual(self.run_cli("--outputs", "baseline"), outputs)
        score = self.run_cli("--score", data=json.dumps(outputs))
        self.assertEqual(score["external"], score["complete-next"])
        self.assertTrue(score["passed"])
        outputs["short"] += "\n" * 6100
        self.assertFalse(self.run_cli("--score", data=json.dumps(outputs))["passed"])

    def test_unrelated_text_is_not_a_hit_and_cap_is_in_bytes(self):
        from agent_inflight import replay
        cases = replay.cases()
        case = next(c for c in cases if c["name"] == "scope")
        expected = case["expected"]
        text = "\n".join(f"- #{k} reader: next: wrong" for k in expected)
        text += "\n" + "\n".join(expected.values())
        self.assertEqual(replay.score(case, text)["exact_next"], 0)
        self.assertGreater(replay.score(case, "界" * 2001)["over_budget"], 0)


if __name__ == "__main__":
    unittest.main()
