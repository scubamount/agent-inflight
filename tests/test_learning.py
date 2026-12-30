#!/usr/bin/env python3
"""Exercise the opt-in handoff loop through the real CLI in a private home."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_inflight import core, work  # noqa: E402

LONG = "Compare the staged package against the recorded manifest and check each changed file before proceeding. Wait for review."


def entry(key, action=LONG, revision=1, owner="writer", repo=None):
    head = core.Entry(f"**2026-01-01 [session writer #{key}] — Sample {key}.**\nprivate body")
    item = work.Work(owner, repo=repo, revision=revision - 1, next_step=action, summary="private summary")
    return work.write(head, item, date(2026, 1, 1))


class Learning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.tracker = self.home / "inflight.md"
        self.store = self.home / "inflight-state" / "learning"
        self.env = {"HOME": str(self.home), "HERMES_ROOT": str(self.home), "INFLIGHT_FILE": str(self.tracker),
                    "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        self.seed(entry("aaaaaa"))

    def seed(self, *rows):
        self.tracker.write_text("## Right now\n\n" + "\n\n".join(rows) + "\n", encoding="utf-8")

    def cli(self, *args, sid="reader", on=True, rc=0, data=None, tracker=None):
        env = dict(self.env, INFLIGHT_SESSION_ID=sid)
        if on:
            env["INFLIGHT_LEARNING"] = "1"
        if tracker:
            env["INFLIGHT_FILE"] = str(tracker)
        proc = subprocess.run([sys.executable, str(ROOT / "bin" / "inflight"), *args], cwd=self.home,
                              env=env, input=json.dumps(data) if data is not None else "",
                              capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(proc.returncode, rc, (proc.stdout[:140], proc.stderr))
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def hook(self, sid="reader", on=True, source="resume", **kw):
        return self.cli("hook", "session-start", sid=sid, on=on,
                        data={"session_id": sid, "source": source, "cwd": str(self.home), **kw})

    def report(self, *args, **kw):
        return json.loads(self.cli(*args, "--json", **kw))

    def train(self):
        for key, sid in [("aaaaaa", "first"), ("bbbbbb", "second"), ("cccccc", "third")]:
            self.seed(entry(key))
            self.hook(sid)
        return self.report("dream")["proposal"]

    def test_default_unchanged_reads_and_repeats_are_not_evidence(self):
        baseline = self.hook(on=False)
        self.assertNotIn("Wait for review.", baseline)
        self.assertEqual(self.cli("brief", on=False), self.cli("brief"))
        self.assertIsNone(self.report("dream")["proposal"])
        self.assertFalse(self.store.exists())
        self.assertEqual(baseline, self.hook(tool_input={"args": "never stored"}))
        self.hook(source="compact")
        self.hook("other")
        self.seed(entry("aaaaaa", revision=2))
        self.hook("other")
        self.cli("brief")
        self.cli("brief", "--json")
        stats = self.report("reflect")
        self.assertEqual(stats["baseline"]["briefs"], 4)
        self.assertEqual(stats["baseline"]["receipts"], 3)
        self.assertEqual(stats["baseline"]["extra_bytes"], 0)
        self.assertEqual(stats["recoverable_items"], 1)
        self.assertIsNone(self.report("dream")["proposal"])
        self.assertEqual(stats, self.report("reflect"))
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o700)
        for path in self.store.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            raw = path.read_bytes()
            for private in (b"private body", b"private summary", b"never stored", b"reader", LONG.encode(),
                            os.fsencode(self.home)):
                self.assertNotIn(private, raw)

    def test_feedback_belongs_to_exact_exposure_not_current_task_or_heartbeat(self):
        self.hook()
        original = self.tracker.read_bytes()
        args = ("outcome", "aaaaaa", "continued", "--if-revision", "1", "--source", "check")
        self.cli(*args, sid="stranger", rc=1)
        self.cli("outcome", "aaaaaa", "missed", "--if-revision", "2", rc=1)
        self.cli(*args, "--tokens", "-1", rc=2)
        self.cli(*args, "--tokens", "123", "--review-seconds", "0")
        self.cli(*args, rc=1)
        self.assertEqual(self.tracker.read_bytes(), original)
        self.hook("second")
        payload = {"session_id": "second", "id": "aaaaaa", "revision": 1, "result": "redo", "source": "agent"}
        for broken in ({"revision": True}, {"tokens": -2}, {"result": "arbitrary"}, {"review_seconds": 1.5}):
            self.assertEqual(self.cli("hook", "handoff-outcome", data={**payload, **broken}), "")
        self.assertEqual(self.cli("hook", "handoff-outcome", on=False, data=payload), "")
        self.assertEqual(self.report("reflect")["baseline"]["unrated"], 1)
        self.assertEqual(self.cli("hook", "handoff-outcome", data=payload), "")
        self.assertEqual(self.cli("hook", "handoff-outcome", data=payload), "")
        self.cli("done", "aaaaaa", sid="writer")
        self.assertEqual(self.hook("new"), "")
        row = self.report("reflect")["baseline"]
        self.assertEqual(row["results"], {"check": {"continued": 1}, "agent": {"redo": 1}})
        self.assertEqual(row["tokens"], {"reported": 1, "total": 123})
        self.assertEqual(row["review_seconds"], {"reported": 1, "total": 0})
        self.assertEqual(row["unrated"], 0)

    def test_no_proposal_from_one_burst_and_no_cross_tracker_state(self):
        self.seed(*(entry(f"{i:06x}") for i in range(4)))
        self.hook()
        self.hook(source="compact")
        self.assertIsNone(self.report("dream")["proposal"])
        other = self.home / "other.md"
        other.write_bytes(self.tracker.read_bytes())
        self.assertEqual(self.report("reflect", tracker=other)["baseline"]["briefs"], 0)
        self.assertFalse(self.report("dream", tracker=other)["proposal"])

    def test_review_recheck_actual_hook_and_rollback(self):
        proposal = self.train()
        self.assertEqual(proposal["policy"], "complete-next")
        self.assertTrue(proposal["replay_passed"])
        token = proposal["id"]
        self.cli("adopt", token)
        self.assertNotIn(LONG, self.hook("preview"))
        self.seed(entry("dddddd") + "\nwaiting on: signoff")
        self.hook("fourth")
        self.cli("adopt", token, "--apply", rc=1)
        token = self.report("dream")["proposal"]["id"]
        self.cli("adopt", token, "--apply")
        self.assertIsNone(self.report("dream")["proposal"])
        normal = self.hook("before", on=False)
        after = self.hook("after")
        self.assertNotIn(LONG, normal)
        self.assertIn(LONG, after)
        self.assertIn("waiting on signoff", after)
        self.assertIn(LONG, self.cli("brief"))
        self.assertEqual(self.cli("brief", "--json"), self.cli("brief", "--json", on=False))
        self.assertLessEqual(len(after.encode()), 6000)
        row = self.report("reflect")["complete-next"]
        self.assertEqual(row["briefs"], 1)
        self.assertEqual(row["extra_bytes"], len(after.encode()) - len(normal.encode()))
        self.assertGreater(row["extra_bytes"], 0)
        self.cli("adopt", "baseline", "--apply")
        self.assertEqual(self.hook("rollback"), normal)
        self.cli("adopt", token, "--apply", rc=1)
        self.assertIsNone(self.report("dream")["proposal"])

    def test_parallel_outcomes_and_fail_open_on_broken_storage(self):
        for i in range(4):
            self.hook(f"p{i}")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: self.cli("outcome", "aaaaaa", "unknown", "--if-revision", "1", sid=f"p{i}"), range(4)))
        row = self.report("reflect")["baseline"]
        self.assertEqual(row["results"], {"agent": {"unknown": 4}})
        self.assertEqual(row["tokens"], {"reported": 0, "total": None})
        db, = self.store.glob("*.sqlite3")
        db.write_bytes(b"not a database")
        self.assertEqual(self.hook(), self.hook(on=False))
        self.cli("reflect", rc=1)
        self.assertEqual(db.read_bytes(), b"not a database")

    def test_trial_assignment_is_stable_and_not_pooled_with_prior_history(self):
        token = self.train()["id"]
        self.cli("adopt", token, "--trial", "--apply")
        self.seed(entry("111111"))
        groups = {False: 0, True: 0}
        for i in range(12):
            sid = f"trial{i}"
            expanded = LONG in self.hook(sid)
            self.assertEqual(expanded, LONG in self.hook(sid, source="compact"))
            self.assertEqual(expanded, LONG in self.cli("brief", sid=sid))
            groups[expanded] += 1
            self.cli("outcome", "111111", "continued", "--source", "check", "--if-revision", "1", sid=sid)
        self.assertTrue(all(groups.values()))
        report = self.report("reflect", "--days", "7")
        self.assertEqual(report["baseline"]["briefs"], 3)
        self.assertEqual(report["complete-next"]["briefs"], 0)
        for arm, expanded in [("baseline", False), ("complete-next", True)]:
            row = report["trial"][arm]
            self.assertEqual(row["briefs"], groups[expanded] * 2)
            self.assertEqual(row["recoverable_receipts"], groups[expanded])
            self.assertEqual(row["recoverable_results"], {"check": {"continued": groups[expanded]}})
            self.assertEqual(row["extra_bytes"] > 0, expanded)
        self.cli("adopt", "baseline", "--apply")
        self.assertNotIn(LONG, self.hook("trial0"))

    def test_mixed_policy_receipts_and_non_delivered_tasks_cannot_be_scored(self):
        token = self.train()["id"]
        self.cli("adopt", token, "--apply")
        self.hook("third")
        self.cli("outcome", "cccccc", "missed", "--if-revision", "1", sid="third", rc=1)
        self.assertEqual(self.report("reflect")["baseline"]["mixed"], 1)
        self.seed(entry("dddddd", repo=str(self.home / "elsewhere")))
        (self.home / ".git").mkdir()
        self.assertNotIn("#dddddd", self.hook())
        self.cli("outcome", "dddddd", "missed", "--if-revision", "1", rc=1)

    def test_rejected_replay_cannot_change_policy(self):
        from unittest.mock import patch
        from agent_inflight import learning
        token = self.train()["id"]
        with patch.dict(os.environ, self.env), patch("agent_inflight.replay.compare", return_value={"passed": False}):
            with self.assertRaises(ValueError):
                learning._adopt(token, True)
        self.assertEqual(self.report("reflect")["policy"], "baseline")

    def test_trial_review_needs_independent_outcomes_and_costs(self):
        self.cli("adopt", self.train()["id"], "--trial", "--apply")
        groups = {True: [], False: []}
        for i in range(24):
            key, sid = f"{i:06x}", f"trial{i}"
            self.seed(entry(key))
            arm = LONG in self.hook(sid)
            if len(groups[arm]) < 3:
                groups[arm].append((key, sid))
            if all(len(items) == 3 for items in groups.values()):
                break
        self.assertIsNone(self.report("dream")["proposal"])
        for expanded, rows in groups.items():
            for key, sid in rows:
                self.cli("outcome", key, "continued" if expanded else "redo", "--if-revision", "1",
                         "--source", "check", "--tokens", "40", "--review-seconds", "1", sid=sid)
        review = self.report("dream")
        self.assertEqual(review["trial"]["complete-next"]["continued"], 3)
        self.assertEqual(review["trial"]["baseline"]["continued"], 0)
        token = review["proposal"]["id"]
        self.cli("adopt", token, "--trial", "--apply", rc=1)
        self.seed(entry("112233"))
        self.hook("overhead")
        self.cli("outcome", "112233", "continued", "--if-revision", "1", "--source", "check", sid="overhead")
        self.assertIsNone(self.report("dream")["proposal"])
        self.cli("adopt", token, "--apply", rc=1)


if __name__ == "__main__":
    unittest.main()
