"""Exercise native handoff selection and read-only hook delivery in a private home."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import time
import unittest

BIN = Path(__file__).resolve().with_name("inflight")


class Handoffs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.env = dict(
            PATH=os.environ["PATH"],
            HOME=str(self.home),
            INFLIGHT_HOME=str(self.home),
            HERMES_HOME=str(self.home),
            HERMES_ROOT=str(self.home),
            INFLIGHT_SESSION_ID="reader",
        )
        self.tracker = self.home / "inflight.md"
        self.project = self.home / "project"
        self.other = self.home / "other" / "project"
        self.tree = self.home / "linked"
        admin = self.project / ".git" / "worktrees" / "linked"
        admin.mkdir(parents=True)
        (self.tree / "src").mkdir(parents=True)
        (self.tree / ".git").write_text(f"gitdir: {admin}\n")
        (self.other / ".git").mkdir(parents=True)

    def cli(self, *args, mode="", cwd=None, data=b"", rc=0):
        result = subprocess.run(
            [BIN, *args],
            cwd=cwd or self.tree / "src",
            env=dict(self.env, INFLIGHT_MODE=mode),
            input=data,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, rc, (args, result.stdout, result.stderr))
        if not rc:
            self.assertEqual(result.stderr, b"")
        return result.stdout.decode("utf-8")

    def entry(self, key, owner, repo=None, tail="", next_step="check CI"):
        fields = dict(owner=owner, revision=3, updated="2026-10-02", summary="review ready", next_step=next_step)
        if repo:
            fields["repo"] = str(repo)
        return (
            f"**2026-10-01 [session writer #{key}] task {key}.** INLINE_PROSE\n"
            f"inflight: {json.dumps(fields, ensure_ascii=False)}\nBODY_PROSE\n{tail}"
        )

    def write(self, *rows):
        self.tracker.write_text("## Right now\n\n" + "\n\n".join(rows), encoding="utf-8")

    def rows(self, *args, **kwargs):
        result = json.loads(self.cli("brief", *args, "--json", **kwargs))
        self.assertEqual(result["omitted"], 0)
        return result["entries"]

    def test_selection_and_reason_precedence(self):
        sessions = self.home / "inflight-state" / "sessions"
        sessions.mkdir(parents=True)
        for sid, record in {
            "gone": {"ended_at": 10},
            "live": {"heartbeat_at": time.time()},
            "idle": {"heartbeat_at": 1},
            "broken": {"heartbeat_at": "bad"},
        }.items():
            (sessions / f"{sid}.json").write_text(json.dumps(record))
        self.write(
            self.entry("aaaaaa", None, self.project),
            self.entry("bbbbbb", "gone", self.tree),
            self.entry("cccccc", "live", self.project, "waiting on: approval"),
            self.entry("dddddd", "reader", self.other, "waiting on: review"),
            self.entry("eeeeee", None, self.project, "waiting on: release"),
            self.entry("ffffff", "gone", self.tree, "waiting on: backup"),
            self.entry("100000", None, self.other),
            self.entry("100001", "idle", self.project, "- [~] no explicit wait"),
            self.entry("100002", "broken", self.project),
            self.entry("100003", "missing", self.project),
            self.entry("100004", "live", self.project),
            self.entry("100005", "reader", self.project, "status: done 2026-10-02"),
            self.entry("100006", "reader", self.project, "status: paused 2026-02-31"),
            self.entry("100007", None),
            self.entry("100008", "reader").replace(" #100008", ""),
            "**2026-10-02 [session reader #100009] legacy**",
            "**2026-10-02 [session reader #100010] damaged**\ninflight: invalid",
            f"**2026-10-02 [session reader #100011] audit: pending**\nrepo: {self.tree}",
        )
        rows = self.rows("--handoffs")
        self.assertEqual(
            [(r["id"], r["handoff"], r["status"]) for r in rows],
            [
                ("dddddd", "owned", "UNKNOWN"),
                ("aaaaaa", "unowned", "UNOWNED"),
                ("bbbbbb", "ended", "ENDED"),
                ("cccccc", "blocked", "ACTIVE"),
                ("eeeeee", "blocked", "UNOWNED"),
                ("ffffff", "blocked", "ENDED"),
            ],
        )
        self.assertEqual([r["id"] for r in self.rows("--handoffs", cwd=self.home)], ["dddddd"])
        self.assertEqual(self.rows("--handoffs", "--session", "new", cwd=self.home), [])
        text = self.cli("brief", "--handoffs")
        self.assertEqual(re.findall(r"#([0-9a-f]{6})", text), [r["id"] for r in rows])
        for field in ("r3 owned", "task dddddd", "review ready", "check CI", "waiting on approval", "live"):
            self.assertIn(field, text)
        self.assertNotIn("PROSE", text)
        self.cli("brief", "--handoffs", "--all", rc=2)

    def test_only_unscoped_brief_defaults_to_handoffs(self):
        self.write(
            self.entry("aaaaaa", "reader"),
            self.entry("bbbbbb", "other", self.project),
            self.entry("cccccc", None, self.other),
            "**2026-10-01 [session reader #dddddd] legacy**",
        )
        self.assertEqual(self.rows(mode="handoff"), self.rows("--handoffs"))
        self.assertIn("BODY_PROSE", self.cli("brief"))
        for scope in (("--all",), ("--mine",), ("--repo", self.project), ("--orphaned",)):
            with self.subTest(scope=scope):
                expected = self.rows(*scope)
                self.assertTrue(expected)
                self.assertEqual(self.rows(*scope, mode="handoff"), expected)

    def test_compression_not_delegation(self):
        with closing(sqlite3.connect(self.home / "state.db")) as db:
            db.execute(
                "create table sessions(id, title, started_at, last_activity_at, ended_at, end_reason, parent_session_id)"
            )
            db.executemany(
                "insert into sessions values (?, '', ?, ?, ?, ?, ?)",
                [
                    ("parent", 1, 10, 10, "compression", None),
                    ("delegate", 2, 3, None, None, "parent"),
                    ("reader", 11, 12, None, None, "parent"),
                ],
            )
            db.commit()
        self.write(self.entry("aaaaaa", "parent", self.other))
        self.assertEqual([(r["id"], r["handoff"]) for r in self.rows("--handoffs")], [("aaaaaa", "owned")])
        self.assertEqual(self.rows("--handoffs", "--session", "delegate"), [])

    def test_utf8_budget_and_complete_json(self):
        for count in (80, 800):
            with self.subTest(count=count):
                ids = [f"{i:06x}" for i in range(count)]
                self.write(*(self.entry(key, "reader", next_step="界" * 140) for key in ids))
                text = self.cli("brief", "--handoffs")
                self.assertLessEqual(len(text.encode("utf-8")), 6000)
                self.assertIn("brief --handoffs --json", text)
                self.assertNotIn("--all", text)
                self.assertNotIn("PROSE", text)
                shown = re.findall(r"#([0-9a-f]{6})", text)
                self.assertEqual(shown, ids[: len(shown)])
                if count == 80:
                    self.assertIn("界", text)
                    self.assertEqual(shown, ids)
                else:
                    self.assertIn(f"{count - len(shown)} omitted for size", text)
                self.assertEqual([r["id"] for r in self.rows("--handoffs")], ids)

    def test_hooks_only_deliver_read_only_session_start(self):
        self.write(self.entry("aaaaaa", "recipient", self.other), self.entry("bbbbbb", None, self.project))
        before = self.tracker.read_bytes()
        args = ("hook", "session-start", "--harness", "claude-code")
        for source, reason in (("startup", "session start"), ("compact", "compaction"), ("resume", "resume")):
            payload = json.dumps(dict(session_id="recipient", cwd=str(self.tree), source=source)).encode()
            reply = json.loads(self.cli(*args, data=payload, mode="handoff"))["hookSpecificOutput"]
            self.assertEqual(reply["hookEventName"], "SessionStart")
            text = reply["additionalContext"]
            for field in (reason, "#aaaaaa", "#bbbbbb", "check CI"):
                self.assertIn(field, text)
            self.assertNotIn("PROSE", text)
        payload = json.dumps(dict(session_id="recipient", cwd=str(self.project))).encode()
        for event in ("pre-tool", "post-tool", "heartbeat", "cwd-changed", "session-end"):
            self.assertEqual(self.cli("hook", event, data=payload, mode="handoff"), "")
        self.assertEqual(self.cli(*args, data=b'{"session_id":"other"}', mode="handoff"), "")
        self.assertEqual(self.tracker.read_bytes(), before)
        self.assertFalse((self.home / "inflight-state").exists())

    def test_hook_errors_are_silent_and_leave_no_state(self):
        def start(data):
            self.assertEqual(self.cli("hook", "session-start", data=data, mode="handoff"), "")

        start(b'{"session_id":"reader"}')
        self.write(self.entry("aaaaaa", "reader"))
        for data in (b"{", b"\xff", b'{"session_id":"../bad"}', b"{} trailing"):
            start(data)
        self.tracker.write_bytes(b"\xff")
        start(b'{"session_id":"reader"}')
        self.assertEqual({p.name for p in self.home.iterdir()}, {"project", "other", "linked", "inflight.md"})


if __name__ == "__main__":
    unittest.main()
