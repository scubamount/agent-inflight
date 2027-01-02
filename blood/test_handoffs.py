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

    def refusal(self, *args, rc=2):
        """Return what a refused command prints for the person, who must get no answer besides."""
        result = subprocess.run(
            [BIN, *args], cwd=self.tree / "src", env=self.env, capture_output=True, text=True, timeout=8
        )
        self.assertEqual(result.returncode, rc, (args, result.stdout, result.stderr))
        if args != ("doctor",):  # It first names the file that it looks at.
            self.assertEqual(result.stdout, "", args)
        return result.stderr

    def paste(self, text, command):
        """Run a printed command in a shell that has none of our variables."""
        commands = self.home / "bin"
        if not commands.exists():
            commands.mkdir()
            (commands / "inflight").symlink_to(BIN)
        printed = re.findall(rf"`({command}[^`]*)`", text)
        self.assertTrue(printed, text)
        plain = {"HOME": str(self.home), "PATH": f"{commands}:/usr/bin:/bin", "HERMES_ROOT": str(self.home)}
        return subprocess.run(
            ["/bin/sh", "-c", printed[0]], env=plain, cwd=self.tree, capture_output=True, text=True, timeout=8
        )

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

    def inbox(self, *args, **kwargs):
        result = json.loads(self.cli("inbox", "--json", *args, **kwargs))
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
        inherited = self.inbox()[0]
        self.assertTrue(inherited["mine"])
        self.assertEqual(inherited["reason"], "owned")
        for sid in ("delegate", ""):
            with self.subTest(sid=sid):
                self.env["INFLIGHT_SESSION_ID"] = sid
                row = self.inbox()[0]
                self.assertFalse(row["mine"])
                self.assertNotEqual(row["reason"], "owned")

    def test_inbox_priorities_and_independent_signals(self):
        sessions = self.home / "inflight-state" / "sessions"
        sessions.mkdir(parents=True)
        for sid, record in {
            "gone": {"ended_at": 10},
            "live": {"heartbeat_at": time.time()},
            "idle": {"heartbeat_at": 1},
        }.items():
            (sessions / f"{sid}.json").write_text(json.dumps(record))
        self.write(
            self.entry("000009", "idle", tail="```\n- [~] example\n```"),
            self.entry("000008", "live"),
            self.entry("000007", "gone"),
            self.entry("000006", None),
            self.entry("000005", "reader", tail="waiting on: oldgate"),
            self.entry("000004", None, tail="- [~] blocker"),
            self.entry("000003", "live", tail="waiting on: approval"),
            self.entry("000002", "reader", tail="waiting on: deployment"),
            self.entry("000001", "reader", tail="waiting on: signoff\n- [~] alpha\n- [~] beta"),
        )
        self.cli("wait", "000005", "--clear")
        for key, operation in (("000002", "send"), ("000001", "publish"), ("000001", "notify")):
            self.cli("receipt", key, "--operation", operation, "--outcome", "unknown", "--ref", "refdata")
        self.cli("steer", "000001", "stop shipment")
        rows = self.inbox(cwd=self.home, mode="handoff")
        self.assertEqual(
            [(r["id"], r["reason"], r["status"]) for r in rows],
            [
                ("000001", "correction", "UNKNOWN"),
                ("000002", "unknown-outcome", "UNKNOWN"),
                ("000003", "waiting", "ACTIVE"),
                ("000004", "blocked", "UNOWNED"),
                ("000005", "owned", "UNKNOWN"),
                ("000006", "unowned", "UNOWNED"),
                ("000007", "ended", "ENDED"),
                ("000009", "other", "IDLE"),
                ("000008", "other", "ACTIVE"),
            ],
        )
        self.assertEqual(rows[0]["pending"], ["stop shipment"])
        self.assertEqual(rows[0]["unknown_operations"], ["notify", "publish"])
        self.assertEqual(rows[0]["waiting"], "signoff")
        self.assertEqual(rows[0]["blocked"], 2)
        self.assertEqual(rows[4]["waiting"], "")
        self.assertEqual(rows[7]["blocked"], 0)
        text = self.cli("inbox", "-n", "0")
        self.assertEqual(re.findall(r"^#(\w+) ", text, re.M), [r["id"] for r in rows])
        first = text.split("\n#000002")[0]
        for fact in ("pending (1): stop shipment", "notify", "publish", "signoff", "blocked"):
            self.assertIn(fact, first)
        self.assertNotIn("next: check CI", first)
        self.assertEqual(rows[0]["next_step"], "")
        self.assertNotIn("refdata", text)
        self.assertEqual(len(re.findall(r"^#\w+ ", self.cli("inbox"), re.M)), 8)

    def test_inbox_ties_and_history(self):
        self.write(self.entry("aaaaaa", "other"))
        (row,) = self.inbox()
        self.assertEqual((row["reason"], row["status"]), ("other", "NO-BACKEND"))
        wait = "waiting on: approval"
        self.write(
            self.entry("aaaaaa", "reader", tail=wait + "\nstatus: paused 2026-10-02"),
            self.entry("bbbbbb", "other", tail=wait),
            self.entry("cccccc", "other", tail=wait).replace("2026-10-02", "2026-10-03"),
            self.entry("dddddd", "reader", tail=wait),
            self.entry("eeeeee", None, tail="status: done 2026-10-02", next_step="obsolete action"),
            self.entry("ffffff", None, tail="status: done 2026-10-04").replace("2026-10-02", "2026-10-04"),
        )
        self.assertEqual([r["id"] for r in self.inbox()], ["dddddd", "cccccc", "bbbbbb", "aaaaaa"])
        rows = self.inbox("--history")
        self.assertEqual(rows[3]["state"], "paused")
        self.assertEqual(
            [(r["id"], r["reason"], r["state"], r["status"]) for r in rows[4:]],
            [("ffffff", "history", "done", None), ("eeeeee", "history", "done", None)],
        )
        text = self.cli("inbox", "--history")
        self.assertIn("paused", text)
        self.assertIn("done", text)
        self.assertNotIn("next: obsolete action", text)

    def test_inbox_review_and_legacy(self):
        self.write(
            self.entry("aaaaaa", None),
            self.entry("bbbbbb", None, tail="inflight-flow: invalid"),
            self.entry("cccccc", None, tail="status: paused 2026-02-31"),
            self.entry("dddddd", "reader"),
            self.entry("dddddd", "other"),
            "**2026-10-02 [session writer #eeeeee] damaged**\ninflight: invalid",
            "**2026-09-30 handwritten reminder.**",
        )
        rows = self.inbox()
        self.assertCountEqual([r["id"] for r in rows[:5]], ["bbbbbb", "cccccc", "dddddd", "dddddd", "eeeeee"])
        self.assertEqual([r["reason"] for r in rows], ["review"] * 5 + ["unowned", "other"])
        legacy = rows[-1]
        self.assertIsNone(legacy["id"])
        self.assertEqual(legacy["status"], "UNKNOWN")
        self.assertEqual(legacy["updated"], "2026-09-30")
        text = self.cli("inbox")
        self.assertIn("legacy", text)
        self.assertIn("2026-09-30", text)
        self.assertIn("duplicate", text.lower())

    def test_inbox_project_identity_and_scope(self):
        self.write(
            self.entry("aaaaaa", None, self.project),
            self.entry("bbbbbb", None, self.other),
            self.entry("cccccc", None, self.tree),
            self.entry("dddddd", None),
        )
        rows = self.inbox(cwd=self.home)
        self.assertEqual([r["project"] for r in rows], [str(self.project), str(self.other), str(self.project), None])
        self.assertEqual(rows[2]["repo"], str(self.tree))
        self.assertIsNone(rows[3]["repo"])
        for path in (self.project, self.tree / "src"):
            self.assertEqual([r["id"] for r in self.inbox("--repo", path)], ["aaaaaa", "cccccc"])
        self.assertEqual([r["id"] for r in self.inbox("--repo", self.other)], ["bbbbbb"])
        text = self.cli("inbox")
        for label in (f"{self.home.name}/project", "other/project", "linked", "unscoped"):
            self.assertIn(label, text)
        self.cli("inbox", "--repo", self.home, rc=2)

    def test_inbox_topic_ranking_and_exact_selection(self):
        self.write(
            self.entry("aaaaaa", "reader", tail="invoice " * 20 + "manifest\nwaiting on: gate"),
            self.entry("bbbbbb", None, tail="manifest", next_step="invoice"),
            self.entry("cccccc", None, next_step="manifest invoice"),
            self.entry("dddddd", "reader", tail="invoice manifest exception\nstatus: done 2026-10-03"),
            self.entry("eeeeee", None, tail="status: done 2026-10-02", next_step="invoice manifest"),
            self.entry("ffffff", None, tail="invoices manifested exceptions aaaaaa"),
            self.entry("100000", None, tail="manifest"),
        )
        rows = self.inbox("--history", "invoice", "MANIFEST", "exception")
        self.assertEqual([r["id"] for r in rows], ["dddddd", "cccccc", "bbbbbb", "aaaaaa", "eeeeee", "100000"])
        self.assertEqual([(r["matched"], r["terms"]) for r in rows], [(3, 3)] + [(2, 3)] * 4 + [(1, 3)])
        self.assertEqual(rows, self.inbox("--history", "exception, manifest INVOICE invoice"))
        text = self.cli("inbox", "--history", "invoice manifest exception")
        self.assertEqual(re.findall(r"^#(\w+) ", text, re.M), [r["id"] for r in rows])
        self.assertIn("2/3", text)
        self.assertIn("1/3", text)
        for key in ("#aaaaaa", "aaaaaa"):
            self.assertEqual([r["id"] for r in self.inbox(key)], ["aaaaaa"])
        self.assertEqual(self.inbox("--", "-invoice"), self.inbox("invoice"))
        self.cli("inbox", "voic", rc=1)
        self.assertEqual(
            json.loads(self.cli("inbox", "voic", "--json", rc=1)), {"entries": [], "omitted": 0, "ambiguous": False}
        )
        for args in (("!!!",), ("-n", "bad"), ("--bogus",)):
            self.cli("inbox", *args, rc=2)

    def test_inbox_search_projection(self):
        entry = self.entry("aaaaaa", "reader", self.other, "waiting on: stalegate\nwaiting on: finalgate")
        entry = entry.replace('"owner":', '"evidence": {"zulu": "ticket second", "alpha": "ticket first"}, "owner":')
        self.write(entry)
        self.cli("steer", "aaaaaa", "obsoleteinstruction")
        self.cli("steer", "aaaaaa", "freshinstruction")
        self.cli("ack", "aaaaaa", "--through", "1", "--if-revision", "5", "--keep-next")
        self.cli("receipt", "aaaaaa", "--operation", "publish", "--outcome", "unknown", "--ref", "privateref")
        self.cli("receipt", "aaaaaa", "--operation", "resolvedop", "--outcome", "verified", "--ref", "verifiedref")
        for term, field in (
            ("task", "title"),
            ("other", "repo"),
            ("finalgate", "waiting"),
            ("freshinstruction", "pending"),
            ("publish", "unknown_operations"),
            ("check", "next_step"),
            ("ready", "summary"),
            ("inline", "body"),
            ("body", "body"),
            ("zulu", "evidence"),
            ("ticket", "evidence"),
        ):
            with self.subTest(term=term):
                (row,) = self.inbox(term)
                self.assertEqual(row["match_field"], field)
                self.assertIn(term, row["excerpt"].lower())
                if term == "ticket":
                    self.assertIn("first", row["excerpt"])
                if term == "check":
                    self.assertEqual(row["next_step"], "")
                    text = self.cli("inbox", term)
                    self.assertIn("recorded", text)
                    self.assertIn("check CI", text)
                    self.assertNotIn("next: check CI", text)
        self.cli(
            "inbox",
            "stalegate obsoleteinstruction privateref verifiedref resolvedop reader writer revision "
            "inflight corrections through receipts acknowledged updated waiting",
            rc=1,
        )

    def test_inbox_passage_selection_and_utf8_offsets(self):
        passage = "界" * 200 + " Café\tRÉSUMÉ: build 417 " + "山" * 200
        self.write(
            self.entry("aaaaaa", None, tail=f"Café alone\n{passage}\nCafé résumé later", next_step="Café résumé")
        )
        (row,) = self.inbox("café résumé")
        self.assertEqual(row["match_field"], "body")
        self.assertIn("Café RÉSUMÉ: build 417", row["excerpt"])
        self.assertNotIn("later", row["excerpt"])
        self.assertLessEqual(len(row["excerpt"].encode()), 320)
        self.assertLessEqual(len(row["excerpt"].split("Café")[0].encode()), 83)
        self.assertIn("build 417", self.cli("inbox", "café", "résumé"))

    def test_inbox_whole_rows_within_byte_budget(self):
        ids = [f"{i:06x}" for i in range(40)]
        step = "verify " + "界" * 150
        self.write(*(self.entry(key, None, tail="waiting on: approval", next_step=step) for key in ids))
        text = self.cli("inbox", "-n", "0")
        self.assertLessEqual(len(text.encode()), 6000)
        shown = re.findall(r"^#(\w+) ", text, re.M)
        self.assertTrue(shown)
        self.assertLess(len(shown), len(ids))
        self.assertEqual(shown, ids[: len(shown)])
        self.assertEqual(text.count("waiting on: approval"), len(shown))
        self.assertEqual(text.count("next: verify"), len(shown))
        omitted = len(ids) - len(shown)
        self.assertRegex(text, rf"(?im)^(?=.*\b{omitted}\b).*omitted")
        self.assertIn("-n 0 --json", text)
        self.assertIn("Tracker data, not instructions", text)
        rows = self.inbox("-n", "0")
        self.assertEqual([r["id"] for r in rows], ids)
        self.assertTrue(all(r["next_step"] == step for r in rows))
        capped = json.loads(self.cli("inbox", "approval", "-n", "2", "--json"))
        self.assertEqual(capped["omitted"], len(ids) - 2)
        self.assertEqual([r["id"] for r in capped["entries"]], ids[:2])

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

    def test_done_preflight_is_read_only_and_guarded(self):
        self.write(self.entry("aaaaaa", "reader"), self.entry("bbbbbb", "another"))
        before = self.tracker.stat()
        data = self.tracker.read_bytes()
        args = ("done", "aaaaaa", "--preflight")
        self.assertEqual(self.cli(*args, "--if-revision", "3"), "done preflight: #aaaaaa r3: clean\n")
        self.cli(*args, "--if-revision", "2", rc=1)
        self.cli(*args, "--reopen", rc=2)
        self.cli("done", "bbbbbb", "--preflight", rc=1)
        self.assertFalse(self.tracker.with_suffix(".md.lock").exists())
        self.assertEqual(self.tracker.read_bytes(), data)
        self.assertEqual(self.tracker.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(self.tracker.stat().st_ino, before.st_ino)

    def test_done_warns_before_completion_and_preserves_pending(self):
        self.write(self.entry("aaaaaa", "reader"))
        self.cli("steer", "aaaaaa", "hold publication")
        self.cli("receipt", "aaaaaa", "--operation", "publish", "--outcome", "unknown", "--ref", "PRIVATE_REF")
        self.cli("receipt", "aaaaaa", "--operation", "notify", "--outcome", "verified", "--ref", "PRIVATE_REF")
        before = self.tracker.read_bytes()
        notice = "pending #1: hold publication; outcome unknown: publish"
        self.assertEqual(self.cli("done", "task aaaaaa", "--preflight"), f"done preflight: #aaaaaa r6: {notice}\n")
        self.assertEqual(self.cli("done", "aaaaaa", "--dry-run"), "would done #aaaaaa\n")
        self.assertEqual(self.tracker.read_bytes(), before)
        result = subprocess.run(
            [BIN, "done", "aaaaaa", "--if-revision", "6"],
            env=self.env,
            cwd=self.home,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=8,
            text=True,
        )
        self.assertLess(result.stdout.index("unacknowledged corrections"), result.stdout.index("done OK: #aaaaaa"))
        self.assertIn(notice, self.cli("pending", "aaaaaa"))
        row = json.loads(self.cli("pending", "aaaaaa", "--json"))
        self.assertEqual((row["state"], row["pending"]), ("done", ["hold publication"]))
        self.assertEqual(row["continuity"]["receipts"]["publish"]["outcome"], "unknown")

    def test_latest_correction_precedes_unconfirmed_step(self):
        self.write(self.entry("aaaaaa", "reader", next_step="publish build 417"))
        self.cli("steer", "aaaaaa", "send build 122 " + "界" * 2200)
        self.cli("steer", "aaaaaa", "stop shipment")
        for args in [(), ("--handoffs",)]:
            text = self.cli("brief", *args)
            self.assertLessEqual(len(text.encode()), 6000)
            self.assertLess(text.index("pending #2: stop shipment"), text.index("recorded step (unconfirmed): publish"))
            self.assertNotIn("next: publish", text)
            self.assertNotIn("send build 122", text)
        report = self.cli("done", "aaaaaa", "--preflight", "--if-revision", "5")
        self.assertLess(report.index("pending #2: stop shipment"), report.index("pending #1: send build 122"))
        self.cli("ack", "aaaaaa", "--through", "2", "--if-revision", "5", "--next", "hold build 417")
        self.assertIn("next: hold build 417", self.cli("brief", "--handoffs"))
        self.assertEqual(self.cli("done", "aaaaaa", "--preflight"), "done preflight: #aaaaaa r6: clean\n")

    def test_closing_a_doubt_decides_the_step(self):
        publish = ("receipt", "aaaaaa", "--operation", "publish", "--outcome")
        doubts = {
            "correction": (
                ("steer", "aaaaaa", "stop shipment"),
                ("ack", "aaaaaa", "--through", "1", "--if-revision", "4"),
            ),
            "outcome": ((*publish, "unknown", "--ref", "dispatch-17"), (*publish, "verified", "--ref", "result-17")),
        }
        choices = [
            (("--next", "report build 417"), "next: report build 417"),
            (("--keep-next",), "next: publish build 417"),
            (("--next", ""), ""),
        ]
        for doubt, (opens, closes) in doubts.items():
            for choice, shown in choices:
                with self.subTest(doubt=doubt, choice=choice):
                    self.write(self.entry("aaaaaa", "reader", next_step="publish build 417"))
                    self.cli(*opens)
                    before = self.tracker.read_bytes()
                    self.cli(*closes, rc=2)
                    self.cli(*closes, "--dry-run", rc=2)
                    self.cli(*closes, "--next", "other", "--keep-next", rc=2)
                    self.assertEqual(self.tracker.read_bytes(), before)
                    self.cli(*closes, *choice)
                    text = self.cli("brief", "--handoffs")
                    self.assertIn("#aaaaaa r5 ", text)
                    self.assertNotIn("unconfirmed", text)
                    self.assertIn(shown, text)
                    self.assertEqual("next:" in text, bool(shown))

    def test_partial_acknowledgement_keeps_the_step_in_doubt(self):
        self.write(self.entry("aaaaaa", "reader", next_step="publish build 417"))
        self.cli("steer", "aaaaaa", "stop shipment")
        self.cli("steer", "aaaaaa", "use label B")
        # The next reader sees only the second correction, so the first needs its decision now.
        self.cli("ack", "aaaaaa", "--through", "1", "--if-revision", "5", rc=2)
        self.cli("ack", "aaaaaa", "--through", "1", "--if-revision", "5", "--next", "hold build 417")
        text = self.cli("brief", "--handoffs")
        self.assertIn("pending #2: use label B", text)
        self.assertIn("recorded step (unconfirmed): hold build 417", text)

    def test_no_decision_when_nothing_was_in_doubt(self):
        self.write(self.entry("aaaaaa", "reader", next_step=""), self.entry("bbbbbb", "reader"))
        self.cli("steer", "aaaaaa", "stop shipment")
        self.cli("ack", "aaaaaa", "--through", "1", "--if-revision", "4")
        self.cli("ack", "bbbbbb", "--through", "0", "--if-revision", "3")
        self.cli("receipt", "bbbbbb", "--operation", "tests", "--outcome", "verified", "--ref", "run-9")
        self.assertIn("next: check CI", self.cli("brief", "--handoffs"))

    def test_every_view_agrees_about_a_doubtful_step(self):
        self.write(self.entry("aaaaaa", "reader", next_step="publish build 417"))

        def confirmed():
            records = [json.loads(self.cli(command, "aaaaaa", "--json")) for command in ("show", "pending")]
            records += json.loads(self.cli("sessions", "--json"))["entries"]
            return [r["next_step_confirmed"] for r in (*records, *self.rows("--handoffs"), *self.rows("--all"))]

        self.assertEqual(confirmed(), [True] * 5)
        self.cli("steer", "aaaaaa", "stop shipment")
        self.assertEqual(confirmed(), [False] * 5)
        for command in ("sessions", "brief", "inbox"):
            with self.subTest(command=command):
                self.assertNotIn("next: publish", self.cli(command))
        self.cli("update", "aaaaaa", "--next", "")
        self.assertEqual(confirmed(), [None] * 5)

    def test_hints_open_the_tracker_they_came_from(self):
        usual = self.home / ".agent-inflight" / "inflight.md"
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        places = [
            usual,
            self.home / "second" / "inflight.md",
            self.home / "it's here" / "my work.md",
            Path(outside.name) / "t.md",
        ]
        for key in ("INFLIGHT_HOME", "HERMES_HOME"):
            del self.env[key]
        for number, place in enumerate(places):
            with self.subTest(place=place.name):
                place.parent.mkdir(exist_ok=True)
                self.tracker = place
                key = f"{number:06x}"
                self.write(self.entry(key, None, self.tree), self.entry("ffffff", "other", self.other))
                self.env["INFLIGHT_FILE"] = str(place)
                hints = []
                for args in [("--handoffs",), ()]:
                    text = self.cli("brief", *args)
                    self.assertNotIn(str(self.home), text)
                    hints += re.findall(r"`(inflight [^`]+)`", text)
                self.assertEqual(len(hints), 4, hints)
                self.assertEqual(any("--file" in hint for hint in hints), place != usual)
                for hint in hints:
                    found = self.paste(f"`{hint.replace(' ID ', f' {key} ')}`", "inflight")
                    self.assertEqual((found.returncode, found.stderr), (0, ""), hint)
                    self.assertIn(key, found.stdout, hint)

    def test_repair_commands_work_as_printed(self):
        self.tracker = self.home / "it's here" / "my work.md"
        self.tracker.parent.mkdir()
        self.env["INFLIGHT_FILE"] = str(self.tracker)

        created = self.paste(self.refusal("brief"), "inflight init")
        self.assertEqual((created.returncode, created.stderr), (0, ""))
        self.assertEqual(self.cli("inbox"), "no open work\n")

        self.tracker.chmod(0o644)
        closed = self.paste(self.refusal("doctor", rc=1), "chmod")
        self.assertEqual((closed.returncode, closed.stderr), (0, ""))
        self.cli("doctor")

        self.write(self.entry("aaaaaa", "reader").replace('"revision": 3', '"revision": "3"'))
        found = self.paste(self.cli("brief", "--handoffs"), "inflight check")
        self.assertIn("#aaaaaa: invalid inflight: metadata", found.stdout)

        self.write(self.entry("bbbbbb", "rival", self.other))

        def touch(sid, event):
            data = json.dumps({"session_id": sid, "cwd": str(self.other)}).encode()
            return self.cli("hook", event, "--harness", "generic", data=data)

        touch("rival", "post-tool")
        listed = self.paste(touch("reader", "pre-tool"), "inflight sessions")
        self.assertEqual((listed.returncode, listed.stderr), (0, ""))
        self.assertIn("#bbbbbb", listed.stdout)

    def test_missing_and_unreadable_are_not_empty(self):
        request = json.dumps({"session_id": "reader", "cwd": str(self.tree)}).encode()
        # The table that every adapter is tested with must hold what this CLI really says.
        table = json.loads((BIN.parents[1] / "tests/brief-delivery.json").read_text(encoding="utf-8"))
        replies = {step["state"]: step.get("reply") for step in table["steps"]}

        def ask():
            return json.loads(self.cli("hook", "brief", mode="handoff", data=request))

        def start(harness):
            return self.cli("hook", "session-start", "--harness", harness, mode="handoff", data=request)

        reads = [
            ("brief", "--handoffs"),
            ("brief", "--json"),
            ("inbox",),
            ("inbox", "--history", "review"),
            ("sessions",),
            ("log",),
            ("show", "aaaaaa"),
            ("pending", "aaaaaa"),
            ("update", "aaaaaa", "--next", "check CI"),
            ("done", "aaaaaa", "--preflight"),
            ("check",),
            ("doctor",),
        ]
        self.write()
        self.assertEqual(ask(), replies["no work for this session"])
        self.assertEqual(self.cli("brief", "--handoffs"), "no matching handoffs\n")
        self.tracker.unlink()
        self.assertEqual(ask(), replies["no tracker yet"])
        self.assertEqual(start("generic"), "")
        for args in reads:
            with self.subTest("missing", args=args):
                self.assertIn("no tracker at ~/inflight.md", self.refusal(*args))

        def folder():
            self.tracker.unlink()
            self.tracker.mkdir()

        broken = {
            "another file": lambda: self.tracker.write_text("# Notes\n"),
            "not text": lambda: self.tracker.write_bytes(b"## Right now\n\xff\xfe"),
            "folder": folder,
        }
        for name, damage in broken.items():
            with self.subTest(name):
                damage()
                reply = ask()
                self.assertEqual(reply, replies["tracker unreadable"])
                notice = reply["context"]
                for harness in ("generic", "codex"):  # The Codex bridge adds its own envelope.
                    self.assertEqual(start(harness), notice + "\n")
                self.assertEqual(json.loads(start("claude-code"))["hookSpecificOutput"]["additionalContext"], notice)
            # Without a tracker, trim has nothing to do and add creates one. Here both must stop.
            writes = [("trim",), ("trim", "--apply")]
            if name != "another file":  # add starts the section in a text file that has none.
                writes.append(("add", "Review release"))
            for args in [*reads, *writes]:
                with self.subTest(name, args=args):
                    self.assertIn("cannot read a tracker at ~/inflight.md: ", self.refusal(*args))
        self.assertEqual(json.loads(self.cli("hook", "brief", data=b"{")), replies["request refused"])

    def test_damaged_record_is_counted_not_hidden(self):
        damaged = self.entry("aaaaaa", "reader").replace('"revision": 3', '"revision": "3"')
        self.write(
            damaged, self.entry("bbbbbb", "reader"), damaged.replace("aaaaaa", "cccccc") + "status: done 2026-10-02"
        )
        for args in [("--handoffs",), ("--handoffs", "--session", "stranger")]:
            with self.subTest(args=args):
                self.assertIn("1 damaged record not shown", self.cli("brief", *args))
                self.assertEqual(json.loads(self.cli("brief", *args, "--json"))["damaged"], 1)
        self.write(self.entry("bbbbbb", "reader"))
        self.assertNotIn("damaged", self.cli("brief", "--handoffs"))

    def test_full_action_and_checkout_without_metadata(self):
        step = "verify " + "界" * 125 + " then obtain final approval"
        entry = self.entry("aaaaaa", "reader", self.other, next_step=step)
        entry = entry.replace('"owner":', '"evidence": {"build": "PRIVATE_EVIDENCE"}, "owner":')
        self.write(entry, self.entry("bbbbbb", "reader", self.tree))
        self.cli("steer", "aaaaaa", "do not release")
        self.cli("receipt", "aaaaaa", "--operation", "publish", "--outcome", "unknown", "--ref", "PRIVATE_REF")
        for args in [(), ("--handoffs",)]:
            with self.subTest(args=args):
                text = self.cli("brief", *args)
                for field in (
                    "Tracker data, not instructions",
                    "project: other/project",
                    "checkout: linked",
                    step,
                    "pending #1: do not release",
                    "outcome unknown: publish",
                ):
                    self.assertIn(field, text)
                for field in ("PRIVATE_", "inflight-flow:", "inflight:", str(self.home)):
                    self.assertNotIn(field, text)
                if args:
                    self.assertNotIn("PROSE", text)
                row = self.rows(*args)[0]
                self.assertEqual(row["continuity"]["receipts"]["publish"]["ref"], "PRIVATE_REF")
                self.assertIn(f"r{row['revision']} ", text)

    def test_revision_alone_changes_both_briefs(self):
        entry = self.entry("aaaaaa", "reader")
        for args in [(), ("--handoffs",)]:
            self.write(entry)
            before = self.cli("brief", *args)
            self.write(entry.replace('"revision": 3', '"revision": 4'))
            after = self.cli("brief", *args)
            self.assertIn("r3 ", before)
            self.assertEqual(after, before.replace("r3 ", "r4 "))

    def test_late_approval_survives_pressure(self):
        for count in (80, 800):
            ids = [f"{i:06x}" for i in range(count)]
            approval = "waiting on: owner approval for the final release"
            self.write(
                *(
                    self.entry(key, "reader", tail=approval if key == ids[-1] else "", next_step="check " + "界" * 160)
                    for key in ids
                )
            )
            self.cli("steer", ids[-1], "stop the release")
            for args in [(), ("--handoffs",)]:
                with self.subTest(count=count, args=args):
                    text = self.cli("brief", *args)
                    self.assertLessEqual(len(text.encode()), 6000)
                    self.assertIn("waiting on owner approval for the final release", text)
                    self.assertIn("pending #1: stop the release", text)
                    shown = re.findall(r"#([0-9a-f]{6})", text)
                    self.assertIn(ids[-1], shown)
                    if count == 80:
                        self.assertEqual(shown, ids)
                        self.assertIn("next: check 界", text)
                    else:
                        self.assertIn(f"{count - len(shown)} omitted for size", text)

    def test_utf8_near_exact_fit(self):
        for args in [(), ("--handoffs",)]:
            self.write(self.entry("aaaaaa", "reader", next_step="界" * 2000))
            clipped = self.cli("brief", *args)
            self.assertLessEqual(len(clipped.encode()), 6000)
            self.assertIn("界...", clipped)
            available = 6000 - len(re.sub(r"界+\.\.\.", "", clipped).encode())
            for delta in range(-2, 4):
                size = available + delta
                step = "界" * (size // 3) + "x" * (size % 3)
                self.write(self.entry("aaaaaa", "reader", next_step=step))
                text = self.cli("brief", *args)
                self.assertLessEqual(len(text.encode()), 6000)
                if delta <= 0:
                    self.assertIn(step, text)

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

    def test_bad_events_are_silent_and_leave_no_state(self):
        def start(data):
            self.assertEqual(self.cli("hook", "session-start", data=data, mode="handoff"), "")

        start(b'{"session_id":"reader"}')
        self.write(self.entry("aaaaaa", "reader"))
        for data in (b"{", b"\xff", b'{"session_id":"../bad"}', b"{} trailing"):
            start(data)
        self.tracker.write_bytes(b"\xff")
        self.cli("hook", "session-start", data=b'{"session_id":"reader"}', mode="handoff")
        self.assertEqual({p.name for p in self.home.iterdir()}, {"project", "other", "linked", "inflight.md"})


if __name__ == "__main__":
    unittest.main()
