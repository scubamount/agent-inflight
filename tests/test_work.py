#!/usr/bin/env python3
"""Owner transitions through the public CLI, with independent sessions."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_derived import BIN, run, state_db
from agent_inflight import core, history


class Ownership(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.file = self.home / "inflight.md"
        self.file.write_text("## Right now\n\n**2026-09-01 [session A #aabbcc] — ship api.** notes\n")
        self.file.chmod(0o600)

    def cli(self, sid, *args, rc=0):
        code, text = run(self.home, *args, sid=sid)
        self.assertEqual(code, rc, text)
        return text

    def item(self):
        return json.loads(self.cli("A", "show", "aabbcc", "--json"))

    def test_claim_by_words_only_upgrades_work_missing_an_id(self):
        with self.file.open("a") as f:
            f.write("\n**2026-09-01 — restore release.** original details\n")
        self.cli("A", "claim", "ship api", rc=1)
        self.cli("B", "claim", "restore release")
        item = json.loads(self.cli("B", "show", "restore release", "--json"))
        self.assertEqual((item["creator"], item["owner"]), (None, "B"))
        self.assertIn("original details", item["entry"])
        self.cli("B", "update", item["id"], "--state", "restored")

    def test_continuation_not_delegation(self):
        now = time.time()
        state_db(self.home / "state.db", [
            ("A", "", now-900, now-300, "compression", now-300, None, "cli"),
            ("CHILD", "", now-600, None, None, now, "A", "subagent"),
            ("TIP", "", now-300, None, None, now, "A", "cli"),
        ])
        self.cli("CHILD", "claim", "aabbcc", "--from", "A", rc=1)
        self.cli("CHILD", "add", "wrong owner", "--supersedes", "aabbcc", rc=1)
        row = json.loads(self.cli("TIP", "sessions", "--json"))["entries"][0]
        self.assertTrue(row["this_session"])
        self.cli("TIP", "add", "replacement", "--supersedes", "aabbcc")
        saved = self.file.read_bytes()
        self.cli("TIP", "add", "duplicate", "--supersedes", "aabbcc", rc=1)
        self.assertEqual(self.file.read_bytes(), saved)
        self.assertEqual(self.item()["state"], "done")

    def test_legacy_handoff_and_revisions_survive_archive(self):
        self.cli("A", "handoff", "aabbcc", "--to", "B", "--if-revision", "0", "--dry-run")
        self.assertEqual(self.item()["revision"], 0)
        self.cli("A", "handoff", "aabbcc", "--to", "B")
        self.cli("B", "update", "aabbcc", "--state", "merged", "--next", "publish", "--evidence", "pr=7")
        saved = self.file.read_bytes()
        for cmd in [("done",), ("wait", "CI"), ("release",), ("handoff", "--to", "C"), ("update", "--state", "old")]:
            self.cli("A", cmd[0], "aabbcc", *cmd[1:], rc=1)
        self.cli("B", "update", "aabbcc", "--if-revision", "1", "--next", "wrong", rc=1)
        self.cli("B", "update", "aabbcc", "--state", "merged")
        self.assertEqual(self.file.read_bytes(), saved)
        self.cli("B", "wait", "aabbcc", "approval")
        self.cli("B", "done", "aabbcc", "--today", "2026-10-02")
        self.cli("B", "trim", "--apply", "--today", "2026-10-05")
        row = self.item()
        self.assertNotEqual(row["where"], "tracker")
        self.assertEqual((row["id"], row["creator"], row["owner"], row["revision"]), ("aabbcc", "A", "B", 4))
        self.assertEqual((row["next_step"], row["waiting"], row["evidence"]), ("publish", "approval", {"pr": "7"}))
        self.assertIn("notes", row["entry"])

    def test_claim_is_compare_and_set_even_without_backend(self):
        self.cli("B", "claim", "aabbcc", rc=1)
        self.cli("B", "claim", "aabbcc", "--from", "X", rc=1)
        self.cli("B", "claim", "aabbcc", "--from", "A")
        self.cli("B", "release", "aabbcc")
        self.assertIsNone(self.item()["owner"])
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "INFLIGHT_HOME": str(self.home)}
        contenders = [subprocess.Popen([sys.executable, str(BIN), "claim", "aabbcc"],
                      env={**env, "INFLIGHT_SESSION_ID": sid}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                      for sid in ("C", "D")]
        for p in contenders:
            p.communicate(timeout=10)
        self.assertCountEqual([p.returncode for p in contenders], [0, 1])
        self.assertEqual(self.item()["owner"], "C" if contenders[0].returncode == 0 else "D")

    def test_bad_record_is_local_and_does_not_break_add(self):
        self.file.write_text(self.file.read_text() + 'inflight: {"owner":1}\nstatus: done 2026-02-30\n')
        self.cli("A", "update", "aabbcc", "--next", "publish", rc=1)
        self.cli("A", "add", "unrelated")
        lint = self.cli("A", "check", rc=1)
        self.assertIn("invalid status date", lint)
        self.assertIn("invalid inflight:", lint)
        self.cli("A", "trim", "--apply", "--today", "2099-01-01")
        self.assertIn("2026-02-30", self.file.read_text())
        self.assertIn("unrelated", self.file.read_text())

    def test_invalid_identity_and_evidence_do_not_write(self):
        saved = self.file.read_bytes()
        self.cli("A", "add", "other", "--session", "bad id", rc=4)
        self.cli("A", "handoff", "aabbcc", "--to", "bad id", rc=1)
        self.cli("A", "add", "other", 'body\ninflight: {"owner":"B"}', rc=4)
        fake = "ghp_" + "A1" * 15
        self.assertNotIn(fake, self.cli("A", "update", "aabbcc", "--evidence", "url=" + fake, rc=5))
        self.assertEqual(self.file.read_bytes(), saved)

    def test_same_title_and_clock_do_not_collapse_work(self):
        for _ in range(10):
            self.cli("S", "add", "same")
        rn = core.right_now(core.parse(self.file.read_text()))
        self.assertEqual(len({e.id for e in rn.entries if e.id}), 11)

    def test_late_trim_does_not_make_history_disappear(self):
        from unittest.mock import patch
        original = history.archive_files

        def trim_between_reads(path):
            snapshot = original(path)
            self.cli("A", "trim", "--today", "2026-12-31", "--apply")
            return snapshot

        self.cli("A", "done", "aabbcc", "--today", "2026-10-01")
        with patch.object(history, "archive_files", trim_between_reads):
            self.assertEqual([x.entry.id for x in history.load(self.file)], ["aabbcc"])


if __name__ == "__main__":
    unittest.main()
