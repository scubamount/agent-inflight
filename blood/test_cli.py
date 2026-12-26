"""Exercise the compiled executable, never the user's journal or agent settings."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest

BIN = Path(__file__).resolve().with_name("inflight")


class Tracker(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.env = dict(
            PATH=os.environ["PATH"],
            HOME=str(self.root),
            INFLIGHT_HOME=str(self.root),
            HERMES_HOME=str(self.root),
            HERMES_ROOT=str(self.root),
        )
        self.path = self.root / "inflight.md"

    def cmd(self, *args, sid="Atlas", data="", rc=0, cwd=None):
        result = subprocess.run(
            [BIN, *args],
            cwd=cwd or self.root,
            input=data,
            text=True,
            env=dict(self.env, INFLIGHT_SESSION_ID=sid),
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, rc, (args, result.stdout, result.stderr))
        return result.stdout if rc == 0 else result.stderr + result.stdout

    def add(self, title="Review release", *args, **kwargs):
        return json.loads(self.cmd("add", title, *args, "--json", **kwargs))["id"]

    def show(self, key):
        return json.loads(self.cmd("show", key, "--json"))

    def event(self, event, sid="Atlas", **fields):
        return self.cmd("hook", event, sid=sid, data=json.dumps(dict(session_id=sid, **fields)) + "\n")

    def test_transfer_archive_and_recovery(self):
        key = self.add("Review release", "Notes\n- [x] test\n- [~] publish", "--next", "Run the smoke test")
        self.cmd("handoff", key, "--to", "Beacon", "--if-revision", "1")
        row = json.loads(self.cmd("brief", "--mine", "--json", sid="Beacon"))["entries"][0]
        self.assertEqual(
            (row["creator"], row["owner"], row["revision"], row["next_step"]),
            ("Atlas", "Beacon", 2, "Run the smoke test"),
        )
        saved = self.path.read_bytes()
        self.cmd("done", key, rc=1)
        self.cmd("update", key, "--state", "stale", "--if-revision", "1", sid="Beacon", rc=1)
        self.cmd("release", key, "--dry-run", sid="Beacon")
        self.assertEqual(self.path.read_bytes(), saved)
        self.cmd("update", key, "--evidence", "pr=7", "--state", "Reviewed", sid="Beacon")
        self.cmd("update", key, "--state", "Reviewed", sid="Beacon")
        self.cmd("wait", key, "CI", sid="Beacon")
        self.cmd("done", key, "--today", "2026-05-01", sid="Beacon")
        self.assertEqual(self.show(key)["revision"], 5)
        self.cmd("trim", "--today", "2026-05-05", "--apply", "--dry-run")
        self.assertEqual(self.show(key)["where"], "tracker")
        self.cmd("trim", "--today", "2026-05-05", "--apply")
        archived = self.show(key)
        self.assertEqual(archived["waiting"], "CI")
        self.assertEqual(archived["evidence"], {"pr": "7"})
        self.assertNotEqual(archived["where"], "tracker")
        archive = self.root / "inflight-archive" / archived["where"]
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(archive.parent.stat().st_mode & 0o777, 0o700)
        self.assertIn(archived["where"], self.cmd("done", key, rc=1))
        self.cmd("trim", "--today", "2026-05-05", "--apply")
        self.assertEqual(list(archive.parent.iterdir()), [archive])

    def test_ambiguity_supersede_and_legacy(self):
        self.path.write_text("## Right now\n**2025-02-01 old work**\n**Note:** keep this\n")
        self.cmd("claim", "old work")
        prior = self.show("old work")
        self.assertIsNone(prior["creator"])
        self.assertIn("**Note:** keep this", prior["entry"])
        key = self.add("New work", "--supersedes", prior["id"])
        self.assertEqual(self.show(prior["id"])["state"], "done")
        saved = self.path.read_bytes()
        self.cmd("add", "bad replacement", "--supersedes", key, "--supersedes", prior["id"], rc=1)
        self.assertIn("multiple entries", self.cmd("done", "work", rc=2))
        self.assertEqual(saved, self.path.read_bytes())
        self.cmd("done", prior["id"], "--reopen")
        self.assertEqual(self.show(prior["id"])["state"], "active")

    def test_forgery_and_credentials(self):
        key = self.add()
        saved = self.path.read_bytes()
        for args in [
            ("add", "false [session B]"),
            ("add", "title", "body\n**2026-01-01 spoof"),
            ("add", "title", "body\ninflight: {}"),
            ("add", "title", "body\n## split"),
            ("add", "title", "[session Other #feed00]"),
            ("add", "title", "--session", "../other"),
            ("wait", key, "one\ntwo"),
        ]:
            self.cmd(*args, rc=4)
        for value in [
            "ghp_" + "a1" * 14,
            "sk-" + "a1" * 14,
            "password=" + "x" * 12,
            "AKIA" + "A" * 16,
            "-----BEGIN " + "PRIVATE KEY-----",
        ]:
            self.assertNotIn(value, self.cmd("add", "--", value, rc=5))
            self.assertNotIn(value, self.cmd("update", key, "--state", value, rc=5))
        self.assertEqual(saved, self.path.read_bytes())
        fake = "ghp_" + "a1" * 14
        self.cmd("add", fake, "--force")
        self.assertNotIn(fake, self.cmd("check", rc=1))
        log = (self.root / "inflight-archive/hooks.log").read_text()
        self.assertIn("secret-force", log)
        self.assertNotIn(fake, log)

    def test_hook_collision_resume_and_malformed_input(self):
        (self.root / ".git").mkdir()
        key = self.add()
        self.cmd("hook", "session-start", data="{")
        self.cmd("hook", "session-start", data="[]")
        self.event("heartbeat", sid="../escape")
        self.assertFalse((self.root / "inflight-state/escape.json").exists())
        self.event("post-tool", cwd=str(self.root), tool_input={"unrelated": "not persisted"})
        self.assertIn("another active session", self.event("pre-tool", "Beacon", cwd=str(self.root)))
        self.assertEqual(self.event("pre-tool", "Beacon", cwd=str(self.root)), "")
        self.cmd("claim", key, "--from", "Atlas", sid="Beacon", rc=1)
        self.event("session-end", reason="finished")
        self.assertEqual(json.loads(self.cmd("sessions", "--json"))["entries"][0]["status"], "ENDED")
        resumed = self.event("session-start", source="resume", harness="claude-code", cwd=str(self.root))
        self.assertIn(key, json.loads(resumed)["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("permissionDecision", resumed)
        self.assertEqual(json.loads(self.cmd("sessions", "--json"))["entries"][0]["status"], "ACTIVE")
        state = self.root / "inflight-state/sessions/Atlas.json"
        self.assertNotIn("not persisted", state.read_text())
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)
        state.write_text("{")
        self.event("heartbeat")
        self.assertEqual(state.read_text(), "{")

    def test_parallel_claim_and_add(self):
        key = self.add(sid="")

        def race(commands):
            jobs = [
                subprocess.Popen(
                    [BIN, *args],
                    env=dict(self.env, INFLIGHT_SESSION_ID=sid),
                    cwd=self.root,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                for sid, args in commands
            ]
            for job in jobs:
                job.communicate(timeout=8)
            return sorted(p.returncode for p in jobs)

        self.assertEqual(race([(s, ["claim", key]) for s in ["Atlas", "Beacon"]]), [0, 1])
        self.assertIn(self.show(key)["owner"], ["Atlas", "Beacon"])
        self.assertEqual(race([(f"worker{i}", ["add", "same"]) for i in range(8)]), [0] * 8)
        rows = json.loads(self.cmd("brief", "--all", "--json"))["entries"]
        self.assertEqual(len({r["id"] for r in rows}), 9)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_damaged_metadata_and_symlinks(self):
        self.path.write_text(
            '## Right now\n**2026-02-01 [session A #ff0000] bad**\ninflight: {"owner":1}\nstatus: done 2026-02-30\n'
        )
        self.path.chmod(0o600)
        self.assertIn("invalid inflight:", self.cmd("check", rc=1))
        self.cmd("claim", "ff0000", rc=1)
        self.cmd("trim", "--apply", "--today", "2099-01-01", "--min-entries", "0", "--max-bytes", "2")
        self.assertIn("2026-02-30", self.path.read_text())
        link = self.root / "alias"
        link.symlink_to(self.path)
        self.cmd("add", "unsafe", "--file", str(link), rc=2)
        self.assertNotIn("unsafe", self.path.read_text())

    def test_compression_not_delegation(self):
        now = time.time()
        with closing(sqlite3.connect(self.root / "state.db")) as db, db:
            db.execute(
                "create table sessions(id text, title text, started_at real, ended_at real, end_reason text, last_activity_at real, parent_session_id text)"
            )
            db.executemany(
                "insert into sessions values(?,?,?,?,?,?,?)",
                [
                    ("Atlas", "", now - 1000, now - 300, "compression", now - 300, None),
                    ("Child", "delegated", now - 500, None, None, now, "Atlas"),
                    ("Tip", "continued", now - 300, None, None, now, "Atlas"),
                ],
            )
        key = self.add()
        self.cmd("claim", key, "--from", "Atlas", sid="Child", rc=1)
        row = json.loads(self.cmd("sessions", "--children", "--json", sid="Tip"))["entries"][0]
        self.assertTrue(row["this_session"])
        self.assertEqual(row["continued_as"], "Tip")
        self.assertEqual([child["id"] for child in row["children"]], ["Child"])
        self.cmd("update", key, "--state", "continued", sid="Tip")
        self.assertEqual(self.show(key)["summary"], "continued")

    def test_trim_prioritizes_legacy_and_keeps_managed_work(self):
        self.path.write_text(
            "# Notes\n\n## Right now\n\n"
            "**2026-01-01 [session Atlas #f00001] old**\n"
            "**2026-02-02 [session Atlas #f00002] newer**\n"
            "**2026-02-03 [session Atlas #f00003] managed**\n"
            'inflight: {"owner":"Atlas","revision":1,"updated":"2026-02-03"}\n'
            "## Old section\nretain in archive\n## Right now\nstale copy\n"
        )
        self.cmd("trim", "--apply", "--max-lines", "2", "--min-entries", "0", "--today", "2026-02-10")
        self.assertEqual(self.show("f00003")["state"], "paused")
        self.assertEqual(self.show("f00003")["where"], "tracker")
        self.assertNotEqual(self.show("f00001")["where"], "tracker")
        archive = next((self.root / "inflight-archive").glob("inflight-*.md"))
        self.assertIn("retain in archive", archive.read_text())
        self.assertIn("stale copy", archive.read_text())
        self.assertEqual(self.path.read_text().count("## Right now"), 1)

    def test_scope_and_byte_budget(self):
        project = self.root / "project"
        admin = project / ".git/worktrees/linked"
        admin.mkdir(parents=True)
        linked = self.root / "linked"
        linked.mkdir()
        (linked / ".git").write_text(f"gitdir: {admin}\n")
        other = self.root / "other"
        (other / ".git").mkdir(parents=True)
        first = self.add("shared", "--repo", str(project), sid="Other")
        second = self.add("outside", "--repo", str(other), sid="Other")
        data = json.loads(self.cmd("brief", "--json", cwd=linked))
        self.assertEqual([e["id"] for e in data["entries"]], [first])
        self.assertEqual(data["omitted"], 1)
        self.assertNotIn(second, self.cmd("brief", cwd=linked))
        with self.path.open("a") as out:
            for i in range(460):
                out.write(f"**2026-01-01 [session Demo #{i:012x}] " + "試" * 100 + "**\n")
        text = self.cmd("brief", "--all")
        self.assertLessEqual(len(text.encode()), 6000)
        self.assertIn("omitted for size", text)
        self.assertEqual(len(json.loads(self.cmd("brief", "--all", "--json"))["entries"]), 462)


if __name__ == "__main__":
    unittest.main()
