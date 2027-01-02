#!/usr/bin/env python3
"""Derived state: progress, lifecycle, children, entry ids, done, trim order.
Pure-function tests plus CLI arms against a temp home."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "inflight-python"
sys.path.insert(0, str(ROOT / "src"))

from agent_inflight import progress as pg  # noqa: E402

E = (
    "**2026-09-30 19:10 [session S] — x.** prose\n- [x] a\n- [ ] b\n- [~] c\n"
    "```\n- [ ] not counted\nstatus: done 2026-01-01\n```\n  * [X] d"
)


def run(home: Path, *args: str, sid: str = "", env_extra=None) -> "tuple[int, str]":
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "HERMES_HOME",
            "HERMES_ROOT",
            "INFLIGHT_FILE",
            "HERMES_SESSION_ID",
            "INFLIGHT_SESSION_ID",
            "CLAUDE_CODE_SESSION_ID",
            "CLAUDE_PID",
            "PI_SESSION_ID",
            "CODEX_SESSION_ID",
            "CODEX_THREAD_ID",
            "INFLIGHT_MODE",
        )
    }
    env.update(
        {"INFLIGHT_HOME": str(home), "HERMES_ROOT": str(home), "INFLIGHT_SESSION_ID": sid, "HOME": str(home)},
        **(env_extra or {}),
    )
    p = subprocess.run([sys.executable, str(BIN), *args], capture_output=True, text=True, env=env, check=False)
    return p.returncode, p.stdout + p.stderr


def state_db(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(
        "create table sessions (id text, title text, started_at real, ended_at real, "
        "end_reason text, last_activity_at real, parent_session_id text, source text)"
    )
    con.executemany("insert into sessions values (?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


class Progress(unittest.TestCase):
    def test_counts_skip_head_and_fences(self):
        p = pg.progress(E)
        self.assertEqual((p.done, p.open, p.blocked, p.total), (2, 1, 1, 4))
        self.assertEqual(p.label(), "2/4 (1 blocked)")
        self.assertEqual(pg.progress("**2026 — - [ ] in the head.**").total, 0)

    def test_status_inside_fence_ignored(self):
        self.assertEqual(pg.lifecycle(E).state, "active")

    def test_lifecycle_roundtrip(self):
        t = pg.set_status(E, "done", date(2026, 10, 2))
        lc = pg.lifecycle(t)
        self.assertEqual((lc.state, lc.since), ("done", date(2026, 10, 2)))
        self.assertIn("status: done 2026-01-01", t)  # fenced line untouched
        back = pg.set_status(t, "active", date(2026, 10, 3))
        self.assertEqual(pg.lifecycle(back).state, "active")
        self.assertEqual(back.count("status:"), 1)  # only the fenced one remains

    def test_stale_pause_idempotent_never_deletes(self):
        t, changed = pg.reconcile_stale(E, date(2026, 9, 25), date(2026, 9, 30), 3)
        self.assertTrue(changed)
        self.assertIn("status: paused (stale since 2026-09-30)", t)
        self.assertIn("- [ ] b", t)
        self.assertEqual(pg.reconcile_stale(t, date(2026, 9, 1), date(2026, 10, 30), 3), (t, False))

    def test_recent_session_activity_keeps_active(self):
        touched = pg.last_touched(date(2026, 9, 1), time.time())
        self.assertFalse(pg.reconcile_stale(E, touched, date.today(), 3)[1])

    def test_summary(self):
        self.assertEqual(pg.summary(E), "2/4 (1 blocked)")
        self.assertEqual(pg.summary("**2026-09-30 — y.**\nstatus: done 2026-10-01"), "done")


class SessionsProgress(unittest.TestCase):
    def test_sessions_shows_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            now = time.time()
            state_db(home / "state.db", [("A", "t", now - 60, None, None, now - 30, None, "tui")])
            (home / "inflight.md").write_text(
                "## Right now\n\n**2026-09-30 [session A] — work.** p\n- [x] one\n- [ ] two\n- [~] three\n"
            )
            rc, out = run(home, "sessions", "--json", sid="A")
            row = json.loads(out)["entries"][0]
            self.assertEqual(row["progress"], {"done": 1, "open": 1, "blocked": 1, "total": 3})
            self.assertEqual(row["state"], "active")
            rc, out = run(home, "sessions", sid="A")
            self.assertIn("progress 1/3 (1 blocked)", out)


class Children(unittest.TestCase):
    def test_children_exclude_compression_continuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            now = time.time()
            state_db(
                home / "state.db",
                [
                    ("P", "parent", now - 900, now - 500, "compression", now - 500, None, "tui"),
                    ("SUB1", "Subagent: a", now - 800, now - 700, "agent_close", now - 700, "P", "subagent"),
                    ("C", "parent #2", now - 500, None, None, now - 10, "P", "tui"),
                    ("SUB2", "Subagent: b", now - 400, None, None, now - 20, "C", "desktop"),
                    ("X", "other", now - 300, None, None, now - 5, None, "tui"),
                ],
            )
            (home / "inflight.md").write_text("## Right now\n\n**2026-09-30 [session P] — work.** p\n")
            rc, out = run(home, "sessions", "--json", "--children")
            row = json.loads(out)["entries"][0]
            self.assertEqual(row["continued_as"], "C")
            self.assertEqual([k["id"] for k in row["children"]], ["SUB2", "SUB1"])
            rc, out = run(home, "sessions", "--json")
            self.assertNotIn("children", json.loads(out)["entries"][0])
            rc, out = run(home, "sessions", "--children")
            self.assertEqual(rc, 0, out)
            children = [
                json.loads(line.removeprefix("  child: ")) for line in out.splitlines() if line.startswith("  child: ")
            ]
            self.assertEqual([child["id"] for child in children], ["SUB2", "SUB1"])
            self.assertIsNone(children[0]["ended_at"])
            self.assertIsNotNone(children[1]["ended_at"])
            self.assertEqual(children[1]["end_reason"], "agent_close")

    def test_continuation_picks_post_end_child_not_latest_subagent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            now = time.time()
            state_db(
                home / "state.db",
                [
                    ("P", "p", now - 900, now - 500, "compression", now - 500, None, "tui"),
                    ("C", "p #2", now - 500, None, None, now - 10, "P", "tui"),
                    ("LATE", "Subagent: late", now - 499.5 - 2, None, None, now - 1, "P", "subagent"),
                ],
            )
            (home / "inflight.md").write_text("## Right now\n\n**2026-09-30 [session P] — w.**\n")
            rc, out = run(home, "sessions", "--json", "--children")
            row = json.loads(out)["entries"][0]
            self.assertEqual(row["continued_as"], "C")
            self.assertEqual([k["id"] for k in row["children"]], ["LATE"])


class EntryIds(unittest.TestCase):
    def test_parse_id_forms(self):
        from agent_inflight import core

        for head, sid, eid in (
            ("**2026-09-30 [session S #a1b2c3] — x.**", "S", "a1b2c3"),
            ("**2026-09-30 [session S] — old style.**", "S", None),
            ("**2026-09-30 [#a1b2c3] — untagged.**", None, "a1b2c3"),
            ("**2026-09-30 [session $HERMES_SESSION_ID #a1b2c3] — lit.**", None, "a1b2c3"),
        ):
            e = core.Entry(head)
            self.assertEqual((e.session, e.id), (sid, eid), head)

    def test_add_ids_unique(self):
        from agent_inflight import core

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for _ in range(3):
                run(home, "add", "same headline", sid="S")
            rn = core.right_now(core.parse((home / "inflight.md").read_text()))
            ids = [e.id for e in rn.entries]
            self.assertEqual(len(ids), 3)
            self.assertEqual(len(set(ids)), 3)
            self.assertTrue(all(i and len(i) >= 6 for i in ids))

    def test_strict_parser_bold_body(self):
        from agent_inflight import core

        t = "## Right now\n\n**2026-09-30 [session S] — a.** x\n\n**Note:** detail\n\n**2026-09-29 — b.**\n"
        rn = core.right_now(core.parse(t))
        self.assertEqual(len(rn.entries), 2)
        self.assertIn("**Note:** detail", rn.entries[0].text)
        self.assertEqual(core.render(core.parse(t)), core.render(core.parse(core.render(core.parse(t)))))

    def test_check_flags_stray_bold_lead(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "inflight.md").write_text("## Right now\n\n**not dated** x\n\n**2026-09-30 — ok.**\n")
            rc, out = run(home, "check")
            self.assertEqual(rc, 1)
            self.assertIn("bold line before first dated entry", out)


class DoneAndTrim(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name)
        self.f = self.home / "inflight.md"
        self.f.write_text(
            "## Right now\n\n"
            "**2026-09-30 10:00 [session S #aaaaaa] — push foo.** x\n- [x] a\n\n"
            "**2026-09-29 10:00 [session S #bbbbbb] — push bar.** y\n\n"
            "**2026-09-20 10:00 [session T #cccccc] — old work.** z\n"
        )

    def tearDown(self):
        self._t.cleanup()

    def test_done_by_id_and_substring(self):
        rc, out = run(self.home, "done", "#bbbbbb", "--today", "2026-09-30")
        self.assertEqual(rc, 0, out)
        self.assertIn("status: done 2026-09-30", self.f.read_text())
        rc, out = run(self.home, "done", "foo", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("would done #aaaaaa", out)
        self.assertEqual(self.f.read_text().count("status: done"), 1)

    def test_add_supersedes_closes_own_entry_in_one_write(self):
        rc, out = run(self.home, "add", "foo: pushed", "--supersedes", "#aaaaaa", sid="S")
        self.assertEqual(rc, 0, out)
        t = self.f.read_text()
        new_id = t.split("[session S #", 1)[1][:6]
        old = t[t.index("#aaaaaa]") : t.index("#bbbbbb]")]
        self.assertIn(f"superseded by #{new_id}\nstatus: done ", old)
        self.assertEqual(pg.lifecycle(old).state, "done")
        self.assertIn("- [x] a", old)  # body kept, never deleted

    def test_add_supersedes_refuses_other_sessions_entry_and_writes_nothing(self):
        before = self.f.read_text()
        rc, out = run(self.home, "add", "steal", "--supersedes", "cccccc", sid="S")
        self.assertEqual(rc, 1, out)
        self.assertIn("no open entry of this session", out)
        self.assertEqual(self.f.read_text(), before)
        rc, out = run(self.home, "add", "untagged", "--supersedes", "aaaaaa", sid="")
        self.assertEqual(rc, 4, out)
        self.assertEqual(self.f.read_text(), before)

    def test_trim_archives_long_paused_only(self):
        from agent_inflight import trim

        text = (
            "## Right now\n\n"
            "**2026-09-01 10:00 [session S #aaaaaa] — long paused.** x\nstatus: paused (stale since 2026-09-05)\n\n"
            "**2026-09-20 10:00 [session S #bbbbbb] — recently paused.** y\nstatus: paused (stale since 2026-09-27)\n\n"
            "**2026-09-01 10:00 [session T #cccccc] — paused, owner back.** z\nstatus: paused (stale since 2026-09-05)\n"
        )
        p = trim.plan(text, date(2026, 9, 30), 7, 10**9, 10**9, 0, activity={"T": time.time()})
        self.assertEqual([a.split(" — ")[1][:11] for a in p.archived], ["long paused"])
        self.assertIn("recently paused", p.text)
        self.assertIn("paused, owner back", p.text)
        off = trim.plan(text, date(2026, 9, 30), 7, 10**9, 10**9, 0, paused_days=0)
        self.assertEqual(off.archived, [])

    def test_done_ambiguous_and_missing(self):
        rc, out = run(self.home, "done", "push")
        self.assertEqual(rc, 2)
        self.assertIn("#aaaaaa", out)
        self.assertIn("#bbbbbb", out)
        rc, _ = run(self.home, "done", "nonesuch")
        self.assertEqual(rc, 1)

    def test_reopen(self):
        run(self.home, "done", "aaaaaa", "--today", "2026-09-30")
        rc, out = run(self.home, "done", "aaaaaa", "--reopen")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("status:", self.f.read_text())
        rc, out = run(self.home, "done", "aaaaaa", "--reopen")
        self.assertIn("unchanged", out)

    def test_trim_order_and_never_age_archive_active(self):
        from agent_inflight import trim

        run(self.home, "done", "bbbbbb", "--today", "2026-09-28")
        text = self.f.read_text()
        p = trim.plan(text, date(2026, 9, 30), 7, 10**9, 10**9, 0)
        self.assertTrue(any("push bar" in a for a in p.archived))  # done past grace -> archived
        self.assertIn("old work", p.text)  # 10 days old, active -> kept
        self.assertTrue(any("old work" in h for h in p.paused))  # ...but paused
        self.assertIn("status: paused (stale since 2026-09-30)", p.text)
        # under budget pressure paused goes before active
        p2 = trim.plan(p.text, date(2026, 9, 30), 7, len(p.text.encode()) - 1, 10**9, 0)
        self.assertTrue(any("old work" in a for a in p2.archived))
        self.assertIn("push foo", p2.text)

    def test_done_within_grace_kept(self):
        from agent_inflight import trim

        run(self.home, "done", "aaaaaa", "--today", "2026-09-30")
        p = trim.plan(self.f.read_text(), date(2026, 9, 30), 7, 10**9, 10**9, 0)
        self.assertIn("push foo", p.text)

    def test_session_activity_keeps_entry_active(self):
        from agent_inflight import trim

        p = trim.plan(self.f.read_text(), date(2026, 9, 30), 7, 10**9, 10**9, 0, activity={"T": time.time()})
        self.assertFalse(any("old work" in h for h in p.paused))

    def test_activity_vouches_for_newest_entry_only(self):
        """A busy long-lived session keeps its newest entry fresh; its older
        milestone entries still age out on their head date."""
        from agent_inflight import trim

        text = (
            "## Right now\n\n"
            "**2026-09-29 10:00 [session L #aaaaa1] — latest milestone.** x\n\n"
            "**2026-09-20 10:00 [session L #aaaaa2] — old milestone.** y\n\n"
            "**2026-09-19 10:00 [session L #aaaaa3] — older milestone.** z\n"
        )
        p = trim.plan(text, date(2026, 9, 30), 7, 10**9, 10**9, 0, activity={"L": time.time()})
        paused = " ".join(p.paused)
        self.assertNotIn("latest milestone", paused)
        self.assertIn("old milestone", paused)
        self.assertIn("older milestone", paused)
        # the newest is chosen by date, not file position
        swapped = text.replace("2026-09-29", "2026-09-10").replace(
            "2026-09-20 10:00 [session L #aaaaa2]", "2026-09-29 10:00 [session L #aaaaa2]"
        )
        p2 = trim.plan(swapped, date(2026, 9, 30), 7, 10**9, 10**9, 0, activity={"L": time.time()})
        self.assertNotIn("old milestone", " ".join(p2.paused))
        self.assertIn("latest milestone", " ".join(p2.paused))

    def test_cli_trim_reads_backend_activity(self):
        """Through the real CLI: T's entry is 10 days old; with T active now it stays active,
        without a backend it is paused."""
        rc, out = run(self.home, "trim", "--today", "2026-09-30")
        self.assertEqual(rc, 0, out)
        self.assertIn("pause: #cccccc **2026-09-20 10:00 [session T", out)
        now = time.time()
        state_db(self.home / "state.db", [("T", "t", now - 99, None, None, now - 5, None, "tui")])
        rc, out = run(self.home, "trim", "--today", date.today().isoformat())
        self.assertEqual(rc, 0, out)
        self.assertNotIn("pause: #cccccc", out)

    def test_done_refuses_on_concurrent_change(self):
        # exercise the stat check through the module (CLI can't be raced deterministically)
        # A writer that ignores the lock lands between done's read and its
        # write: simulated by bumping the mtime from inside parse(), which runs
        # after the `before` stat and before the `now` stat.
        from agent_inflight import entries as en

        real_parse = en.core.parse

        def parse(text):
            st = self.f.stat()
            os.utime(self.f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
            return real_parse(text)

        en.core.parse = parse
        try:
            rc = en.done_main(["aaaaaa", "--file", str(self.f)])
        finally:
            en.core.parse = real_parse
        self.assertEqual(rc, 3)
        self.assertNotIn("status:", self.f.read_text())


class Brief(unittest.TestCase):
    """The brief CLI, and the headline budget that trim and check hold the file to."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name)
        self.f = self.home / "inflight.md"

    def tearDown(self):
        self._t.cleanup()

    def entries(self, n: int, sid: str = "OTHER", body: str = "detail") -> str:
        return "\n\n".join(
            f"**2026-09-{1 + i % 28:02d} 10:00 [session {sid}{i} #{i:06x}] — thing {i}: " + "w" * 80 + f".** {body}"
            for i in range(n)
        )

    def test_cli_own_full_others_one_line(self):
        self.f.write_text(
            "## Right now\n\n**2026-10-01 10:00 [session ME #aaaaaa] — mine.** my body\n\n"
            + self.entries(3, body="other session prose")
            + "\n"
        )
        rc, out = run(self.home, "brief", sid="ME")
        self.assertEqual(rc, 0, out)
        self.assertIn("[inflight] session brief: 4 open.", out)
        self.assertIn("[session ME #aaaaaa]", out)
        self.assertIn("mine.\nmy body", out)
        self.assertIn("#000002 ", out)
        self.assertNotIn("other session prose", out)

    def test_cli_nothing_open(self):
        self.f.write_text("## Right now\n\n")
        self.assertEqual(run(self.home, "brief", sid="ME"), (0, ""))
        rc, out = run(self.home, "brief", "--json", sid="ME")
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out), {"entries": [], "omitted": 0, "damaged": 0})

    def test_trim_holds_headlines_to_brief_budget(self):
        from agent_inflight import brief, core, trim

        text = "## Right now\n\n" + self.entries(80, body="x" * 50) + "\n"
        rn = core.right_now(core.parse(text))
        self.assertGreater(brief.headlines_bytes(rn.entries), brief.HEADLINES_MAX_BYTES)
        self.assertLess(len(text.encode()), trim.DEFAULT_MAX_BYTES)  # the file cap alone would keep all 80
        p = trim.plan(text, date(2026, 10, 1), 7, trim.DEFAULT_MAX_BYTES, trim.DEFAULT_MAX_LINES, 3, stale_days=365)
        kept = core.right_now(core.parse(p.text)).entries
        self.assertLessEqual(brief.headlines_bytes(kept), brief.HEADLINES_MAX_BYTES)
        self.assertTrue(p.archived)
        self.assertEqual(len(kept) + len(p.archived), 80)  # count in == count out

    def test_check_flags_headlines_over_budget(self):
        self.f.write_text("## Right now\n\n" + self.entries(80) + "\n")
        self.f.chmod(0o600)
        rc, out = run(self.home, "check")
        self.assertEqual(rc, 1, out)
        self.assertIn("legacy headlines exceed 5000 bytes", out)


class History(unittest.TestCase):
    """`show` / `log` read the tracker and the archive as one history; `done`
    names where an archived entry went; `add` never reuses an archived id."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name)
        self.f = self.home / "inflight.md"
        self.f.write_text("## Right now\n\n**2026-10-02 09:00 [session ME #cccccc] — open thing.** body c\n")
        self.f.chmod(0o600)
        a = self.home / "inflight-archive"
        a.mkdir()
        (a / "inflight-20260901_000000.md").write_text(
            "# Archived\n\n**2026-09-01 10:00 [session OLD #aaaaaa] — old thing v1.** first copy\n"
            "status: done 2026-09-01\n\n**2026-09-01 11:00 [session $HERMES_SESSION_ID] — untagged thing.** x\n"
        )
        (a / "inflight-20260902_000000.md").write_text(
            "# Archived\n\n**2026-09-01 10:00 [session OLD #aaaaaa] — old thing v2.** newer copy\n"
            "status: done 2026-09-02\n\n**2026-09-01 11:00 [session OLD] — untagged thing.** x retagged\n"
        )

    def tearDown(self):
        self._t.cleanup()

    def test_show_archived_newest_copy(self):
        rc, out = run(self.home, "show", "aaaaaa")
        self.assertEqual(rc, 0, out)
        self.assertIn("[inflight-20260902_000000.md]", out)
        self.assertIn("newer copy", out)
        self.assertNotIn("first copy", out)

    def test_show_open_and_missing_and_ambiguous(self):
        rc, out = run(self.home, "show", "#cccccc")
        self.assertEqual((rc, out.splitlines()[0]), (0, "[tracker]"))
        self.assertEqual(run(self.home, "show", "nonesuch")[0], 1)
        rc, out = run(self.home, "show", "thing")
        self.assertEqual(rc, 2, out)

    def test_log_dedupes_retagged_copies_count(self):
        rc, out = run(self.home, "log", "-n", "0")
        self.assertEqual(rc, 0, out)
        rows = out.splitlines()
        self.assertEqual(len(rows), 3, rows)
        self.assertEqual(sum(row.startswith("#aaaaaa ") for row in rows), 1)
        self.assertEqual(sum(row.startswith("#cccccc ") for row in rows), 1)
        self.assertEqual(sum("untagged thing" in row for row in rows), 1)
        rc, out = run(self.home, "show", "untagged thing")
        self.assertEqual(rc, 0, out)
        self.assertIn("x retagged", out)
        rc, out = run(self.home, "log", "newer copy")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.splitlines(), [row for row in rows if row.startswith("#aaaaaa ")])
        self.assertEqual(run(self.home, "log", "nonesuch")[0], 1)

    def test_done_names_archive(self):
        rc, out = run(self.home, "done", "aaaaaa")
        self.assertEqual(rc, 1)
        self.assertIn("archived in inflight-20260902_000000.md", out)

    def test_add_never_reuses_archived_id(self):
        from agent_inflight import history

        self.assertEqual(history.ids(self.f), {"aaaaaa"})  # `add` unions these into `taken`


class Waiting(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name)
        self.f = self.home / "inflight.md"
        self.f.write_text(
            "## Right now\n\n**2026-10-02 09:00 [session OTHER #bbbbbb] — vendor thing.** body\n"
            "```\nwaiting on: fenced, ignored\n```\n"
        )
        self.f.chmod(0o600)

    def tearDown(self):
        self._t.cleanup()

    def test_pure_roundtrip(self):
        t = "**2026-10-02 [session S] — x.** b\n```\nwaiting on: no\n```"
        self.assertEqual(pg.waiting(t), "")
        w = pg.set_waiting(t, "  vendor   support ")
        self.assertEqual(pg.waiting(w), "vendor support")
        self.assertEqual(pg.set_waiting(pg.set_waiting(w, "CI"), "CI").count("waiting on: CI"), 1)
        self.assertEqual(pg.set_waiting(w, ""), t)
        self.assertIn("waiting on vendor support", pg.summary(w))
        self.assertNotIn("waiting", pg.summary(pg.set_status(w, "done", date(2026, 10, 2))))

    def test_cli_wait_shows_in_brief_then_clear(self):
        rc, out = run(self.home, "wait", "bbbbbb", "vendor support")
        self.assertEqual(rc, 0, out)
        self.assertIn("waiting on: vendor support", self.f.read_text())
        rc, out = run(self.home, "brief", sid="ME")
        self.assertEqual(rc, 0, out)
        self.assertIn("vendor thing. | waiting on vendor support", out)
        rc, out = run(self.home, "wait", "bbbbbb", "--clear")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("waiting on: vendor", self.f.read_text())
        self.assertIn("waiting on: fenced, ignored", self.f.read_text())

    def test_cli_wait_refuses(self):
        self.assertEqual(run(self.home, "wait", "bbbbbb")[0], 2)  # argparse: nothing to say
        self.assertEqual(run(self.home, "wait", "bbbbbb", "x\n## Right now")[0], 4)
        self.assertEqual(run(self.home, "wait", "nonesuch", "CI")[0], 1)


class Consistency(unittest.TestCase):
    """One source per fact: the active window, entry-id reading, plain labels."""

    def test_active_window_single_source(self):
        import inspect
        from agent_inflight import audit, brief, hook, state

        self.assertEqual(hook.ACTIVE_WINDOW_S, state.ACTIVE_MIN * 60)
        for fn in (brief.statuses, audit.classify):
            self.assertEqual(inspect.signature(fn).parameters["active_min"].default, state.ACTIVE_MIN)
        from agent_inflight import sessions

        self.assertIn('"--active-min", type=int, default=state.ACTIVE_MIN', inspect.getsource(sessions.main))

    def test_id_normalisation_shared(self):
        from agent_inflight import core, entries, history

        e = core.Entry("**2026-10-01 10:00 [session S #abc123] — x.** y")
        self.assertEqual(entries.match([e], " #ABC123 "), [0])
        self.assertEqual(len(history.find([history.Found(e, "tracker", True)], " #ABC123 ")), 1)

    def test_label(self):
        from agent_inflight import core

        self.assertEqual(
            core.Entry("**2026-10-01 [session S] — a  b.**  c\nbody").label, "2026-10-01 [session S] — a b. c"
        )

    def test_trim_accepts_dry_run(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            f = home / "inflight.md"
            f.write_text("## Right now\n\n**2026-01-01 10:00 [session S #aaaaaa] — old.** x\nstatus: done 2026-01-01\n")
            before = f.read_bytes()
            rc, out = run(home, "trim", "--dry-run")
            self.assertEqual(rc, 0, out)
            self.assertIn("dry run", out)
            rc, out = run(home, "trim", "--dry-run", "--apply")  # --dry-run wins, as in `audit`
            self.assertEqual((rc, f.read_bytes()), (0, before), out)
            rc, out = run(home, "trim", "--apply")
            self.assertNotEqual(f.read_bytes(), before, out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
