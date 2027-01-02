"""Exercise the compiled executable, never the user's journal or agent settings."""

from contextlib import closing
import fcntl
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

    def cmd(self, *args, **kwargs):
        result = self.invoke(*args, **kwargs)
        return result.stdout if result.returncode == 0 else result.stderr + result.stdout

    def invoke(self, *args, sid="Atlas", data="", rc=0, cwd=None, executable=BIN):
        result = subprocess.run(
            [executable, *args],
            cwd=cwd or self.root,
            input=data,
            text=True,
            env=dict(self.env, INFLIGHT_SESSION_ID=sid),
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, rc, (args, result.stdout, result.stderr))
        return result

    def add(self, title="Review release", *args, **kwargs):
        return json.loads(self.cmd("add", title, *args, "--json", **kwargs))["id"]

    def show(self, key):
        return json.loads(self.cmd("show", key, "--json"))

    def event(self, event, sid="Atlas", **fields):
        return self.cmd("hook", event, sid=sid, data=json.dumps(dict(session_id=sid, **fields)) + "\n")

    def inbox(self, *args, rc=0, **kwargs):
        result = self.invoke("inbox", *args, "--json", rc=rc, **kwargs)
        data = json.loads(result.stdout)
        if rc == 1:
            self.assertEqual(data, {"entries": [], "omitted": 0, "ambiguous": False})
        return data["entries"]

    def inbox_cache(self):
        (cache,) = (self.root / "inflight-state").glob("inbox-v1-*.json")
        self.assertRegex(cache.name, r"^inbox-v1-[0-9a-f]{16}\.json$")
        return cache

    def test_inbox_launchers_warm_reads_and_source_edits(self):
        key = self.add("Ledger", "cinnabar invoice")
        self.env["INFLIGHT_NATIVE"] = str(BIN)
        self.cmd("brief")
        self.cmd("log", "invoice")
        self.event("brief", source="refresh")
        before = self.show(key)
        state = self.root / "inflight-state"
        self.assertFalse(list(state.glob("inbox-*")))
        saved = self.path.read_bytes()
        stamp = self.path.stat()
        lock = self.path.with_suffix(".md.lock")
        lock.unlink(missing_ok=True)
        args = ("inbox", "cinnabar", "--json")
        cold = self.cmd(*args)
        (row,) = json.loads(cold)["entries"]
        self.assertEqual((row["id"], row["owner"], row["mine"]), (key, "Atlas", True))
        cache = self.inbox_cache()
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        initial = cache.stat()
        self.assertEqual(initial.st_mode & 0o777, 0o600)
        for executable in (BIN, BIN.parents[1] / "bin/inflight", BIN.parents[1] / "bin/inflight-python"):
            with self.subTest(executable=executable):
                self.assertEqual(self.cmd(*args, executable=executable), cold)
                current = cache.stat()
                self.assertEqual((current.st_ino, current.st_mtime_ns), (initial.st_ino, initial.st_mtime_ns))
        self.assertFalse(lock.exists())
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(self.path.stat().st_mtime_ns, stamp.st_mtime_ns)
        self.assertEqual(self.show(key), before)

        self.path.write_bytes(saved.replace(b"cinnabar", b"amethyst"))
        os.utime(self.path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.inbox("cinnabar", rc=1)
        (edited,) = self.inbox("amethyst")
        self.assertEqual((edited["id"], edited["revision"]), (key, before["revision"]))
        self.assertIn("amethyst", edited["excerpt"])
        self.cmd("handoff", key, "--to", "Beacon")
        (moved,) = self.inbox("amethyst")
        self.assertEqual((moved["owner"], moved["mine"], moved["revision"]), ("Beacon", False, 2))
        self.assertTrue(self.inbox("amethyst", sid="Beacon")[0]["mine"])

    def test_inbox_done_reopen_trim_and_missing_tracker(self):
        key = self.add("Marigold")
        self.inbox("marigold")
        self.cmd("done", key, "--today", "2026-05-01")
        self.inbox("marigold", rc=1)
        (done,) = self.inbox("--history", "marigold")
        self.assertEqual((done["state"], done["where"], done["status"]), ("done", "tracker", None))
        self.cmd("done", key, "--reopen")
        self.assertEqual(self.inbox("marigold")[0]["state"], "active")
        self.cmd("done", key, "--today", "2026-05-01")
        self.cmd("trim", "--today", "2026-05-05", "--apply")
        name = self.show(key)["where"]
        archive = self.root / "inflight-archive" / name
        saved = archive.read_bytes()
        stamp = archive.stat().st_mtime_ns
        self.path.unlink()
        for args in ((), ("marigold",), ("--json",)):
            self.assertIn("no tracker at", self.invoke("inbox", *args, rc=2).stderr)
        (row,) = self.inbox("--history", "marigold")
        self.assertEqual((row["id"], row["state"], row["where"]), (key, "archived", name))
        self.assertEqual((archive.read_bytes(), archive.stat().st_mtime_ns), (saved, stamp))
        self.assertFalse(self.path.exists())
        index = self.inbox_cache()
        self.invoke("inbox", "marigold", rc=2)
        self.assertIn(name, json.loads(index.read_text())["sources"])
        archive.unlink()
        self.invoke("inbox", "--history", "marigold", rc=2)
        self.assertNotIn(name, json.loads(index.read_text())["sources"])
        self.assertFalse(self.path.exists())
        self.cmd("init")
        self.assertIn("no open work", self.cmd("inbox"))
        self.assertIn("no saved work", self.cmd("inbox", "--history"))

    def test_inbox_history_suppresses_older_only_matches_even_on_warm_search(self):
        folder = self.root / "inflight-archive"
        folder.mkdir(mode=0o700)
        old = folder / "inflight-20260901_000000.md"
        new = folder / "inflight-20260902_000000.md"
        old.write_text(
            "# Archived\n\n**2026-09-01 [session Old #aaaaaa] Draft** obsolete\n**2026-09-01 Untagged**\nsuperseded\n"
        )
        new.write_text(old.read_text().replace("obsolete", "revised").replace("superseded", "amended"))
        self.cmd("init")
        for term in ("obsolete", "superseded", "obsolete"):
            self.inbox("--history", term, rc=1)
        self.assertEqual(self.inbox("--history", "revised")[0]["where"], new.name)
        self.path.write_text("## Right now\n**2026-09-03 [session New #aaaaaa] Published**\n")
        self.inbox("--history", "revised", rc=1)
        self.inbox("--history", "revised", rc=1)
        new.unlink()
        self.assertEqual(self.inbox("--history", "superseded")[0]["where"], old.name)
        self.inbox("--history", "obsolete", rc=1)

    def test_inbox_file_selects_private_index_and_adjacent_history(self):
        original = self.add("Orchard")
        self.inbox("orchard")
        first = self.inbox_cache()
        folder = self.root / "elsewhere"
        archives = folder / "inflight-archive"
        archives.mkdir(parents=True)
        args = ("--file", str(folder / "notes.md"))
        other = self.add("Pasture", *args)
        (archives / "inflight-20260902_000000.md").write_text(
            "# Archived\n\n**2026-09-01 [session Old #aaaaaa] Brook**\n"
        )
        self.assertEqual(self.inbox(*args, "pasture")[0]["id"], other)
        self.assertEqual(self.inbox(*args, "--history", "brook")[0]["id"], "aaaaaa")
        self.inbox(*args, "orchard", rc=1)
        self.inbox("--history", "brook", rc=1)
        self.assertEqual(self.inbox("orchard")[0]["id"], original)
        self.assertEqual(len(list(first.parent.glob("inbox-v1-*.json"))), 2)
        self.assertFalse((folder / "inflight-state").exists())

    def test_inbox_rejects_bad_sources_not_cached_results(self):
        self.add("Ginger")
        self.inbox("ginger")
        folder = self.root / "inflight-archive"
        folder.mkdir(exist_ok=True)
        archive = folder / "inflight-20260902_000000.md"
        for source in (archive, self.path):
            with self.subTest(source=source):
                source.write_bytes(b"\xff")
                args = ("--history",) if source == archive else ()
                if source == archive:
                    self.assertIn("Ginger", self.cmd("inbox", "ginger"))
                for kind in ("invalid UTF-8", "directory"):
                    with self.subTest(kind=kind):
                        if kind == "directory":
                            source.unlink()
                            source.mkdir()
                        result = self.invoke("inbox", *args, "ginger", "--json", rc=2)
                        self.assertEqual(result.stdout, "")
                source.rmdir()

    def test_inbox_rebuilds_corrupt_cache(self):
        key = self.add("Tangelo")
        expected = self.inbox("tangelo")
        cache = self.inbox_cache()
        clean = json.loads(cache.read_text())
        source = clean["sources"]["tracker"]
        self.assertEqual(clean["version"], 1)
        self.assertEqual(source["identities"], [f"id:{key}"])
        self.assertTrue(source["postings"])
        for failure in ("unreadable", "version", "out of range", "duplicate ordinal", "missing identity"):
            with self.subTest(failure=failure):
                index = json.loads(cache.read_text())
                table = index["sources"]["tracker"]
                if failure == "version":
                    index["version"] += 1
                elif failure == "missing identity":
                    table["identities"].clear()
                elif failure in ("out of range", "duplicate ordinal"):
                    for ordinals in table["postings"].values():
                        ordinals[:] = [1] if failure == "out of range" else [0, 0]
                cache.write_text("{" if failure == "unreadable" else json.dumps(index))
                self.assertEqual(self.inbox("tangelo"), expected)
                self.assertEqual(json.loads(cache.read_text()), clean)

    def test_inbox_busy_and_symlink_cache_search_fresh_source(self):
        key = self.add("Vermilion")
        self.inbox("vermilion")
        cache = self.inbox_cache()
        previous = cache.read_bytes()
        self.cmd("update", key, "--next", "Saffron")

        def fallback():
            result = self.invoke("inbox", "saffron", "--json")
            self.assertEqual(result.stderr.splitlines(), ["inflight: inbox cache unavailable; searched source data"])
            (row,) = json.loads(result.stdout)["entries"]
            self.assertEqual((row["id"], row["next_step"]), (key, "Saffron"))

        with cache.with_suffix(".json.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            fallback()
            self.assertEqual(cache.read_bytes(), previous)
        target = self.root / "unrelated"
        target.write_bytes(b"leave alone")
        cache.unlink()
        cache.symlink_to(target)
        fallback()
        self.assertTrue(cache.is_symlink())
        self.assertEqual(target.read_bytes(), b"leave alone")

    def test_inbox_withholds_flagged_entries_and_never_logs_search_text(self):
        secret = "ghp_" + "a1" * 14
        key = self.add("Withheldtitle", "Hiddenbody " + secret, "--next", "Hiddenaction", "--force", sid="Hiddenowner")
        self.add("Visibleledger", "Visiblepassage")
        before = self.path.read_bytes()
        for args in ((), ("#" + key,)):
            output = self.cmd("inbox", *args)
            self.assertIn(key, output)
            self.assertIn("[credential-like text omitted]", output)
            rows = self.inbox(*args)
            (row,) = [item for item in rows if item["id"] == key]
            self.assertEqual(row["reason"], "review")
            for field in ("owner", "repo", "project", "revision", "status"):
                self.assertIsNone(row[field])
            for field in ("pending", "unknown_operations"):
                self.assertEqual(row[field], [])
            for field in ("waiting", "next_step"):
                self.assertEqual(row[field], "")
            for value in (secret, "Hiddenowner", "Hiddenbody", "Withheldtitle", "Hiddenaction"):
                self.assertNotIn(value, output + json.dumps(rows))
        self.inbox("Withheldtitle Hiddenbody Hiddenaction", rc=1)
        self.inbox("Visiblepassage Queryonly")
        cache = self.inbox_cache()
        logs = list(self.root.rglob("*.log"))
        for path in [cache, *logs]:
            content = path.read_text().lower()
            for value in (secret, "Hiddenbody", "Withheldtitle", "Visibleledger", "Visiblepassage", "Queryonly"):
                self.assertNotIn(value.lower(), content, path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_inbox_tied_evidence_survives_limit_and_urgency(self):
        older = self.add("Invoice", "manifest " + "界" * 200 + " north: build 417")
        newer = self.add("Invoice", "manifest south: build 122", sid="Beacon")
        self.cmd("wait", newer, "signoff", sid="Beacon")
        query = ("inbox", "invoice", "manifest", "-n", "1")
        tied = json.loads(self.cmd(*query, "--json"))
        self.assertTrue(tied["ambiguous"])
        self.assertEqual(tied["omitted"], 1)
        self.assertIn("ambiguous", self.cmd(*query))
        clear = json.loads(self.cmd(*query, "north", "--json"))
        self.assertFalse(clear["ambiguous"])
        self.assertEqual(clear["entries"][0]["id"], older)
        self.assertIn("north: build 417", clear["entries"][0]["excerpt"])

    def test_inbox_duplicate_id_never_selects_a_winner(self):
        key = self.add("First", "--next", "Ship invoice")
        original = self.path.read_text()
        self.path.write_text(original + "\n**2026-02-01 [session Other #" + key + "] Second**\n")
        for query in (key, "#" + key, "First"):
            error = self.invoke("show", query, "--json", rc=2)
            self.assertEqual(error.stdout, "")
            self.assertIn("duplicate live ID", error.stderr)
        rows = self.inbox(key, "--history")
        self.assertEqual([r["issue"] for r in rows], ["duplicate live ID"] * 2)
        self.assertFalse(any(r["next_step"] for r in rows))
        self.assertNotIn("Ship invoice", self.cmd("inbox", key))
        self.assertEqual(self.cmd("log", key).count(f"#{key} "), 2)

    def test_inbox_holds_stored_action_until_review(self):
        key = self.add("Release", "--next", "Publish artifacts")
        self.cmd("steer", key, "Proceed with the upload")
        self.cmd("steer", key, "Do not publish")
        text = self.cmd("inbox", key)
        self.assertIn("pending (2): Do not publish", text)
        self.assertNotIn("Publish artifacts", text)
        self.assertEqual(self.inbox(key)[0]["next_step"], "")
        self.assertEqual(self.show(key)["next_step"], "Publish artifacts")
        self.cmd("ack", key, "--through", "2", "--if-revision", "3", "--next", "Hold artifacts")
        self.assertIn("next: Hold artifacts", self.cmd("inbox", key))
        self.cmd("receipt", key, "--operation", "upload", "--outcome", "unknown", "--ref", "attempt-1")
        self.assertEqual(self.inbox(key)[0]["next_step"], "")
        self.assertIn("unknown operations: upload", self.cmd("inbox", key))
        self.cmd("done", key)
        self.assertEqual(self.inbox(key, "--history")[0]["unknown_operations"], ["upload"])

    def test_inbox_follows_renamed_chain_through_warm_archive(self):
        first = self.add("Tangerine", "example\n```\nsuperseded by #decade\nstatus: done 2026-01-01\n```")
        middle = self.add("Calendars", "unfinished\n~~~\nnotes", "--supersedes", first)
        current = self.add("Warehouse", "--supersedes", middle)
        self.assertEqual(self.show(first)["superseded_by"], middle)
        self.assertEqual(self.show(middle)["superseded_by"], current)
        self.assertIsNone(self.show(current)["superseded_by"])
        self.cmd("trim", "--apply", "--today", "2099-01-01", "--stale-days", "99999")
        self.assertNotEqual(self.show(first)["where"], "tracker")
        for query in ("tangerine", "tangerine", "#" + first):
            (row,) = self.inbox(query, "--history")
            self.assertEqual((row["superseded_by"], row["current_id"]), (middle, current))
            self.assertIn(f"current: #{current}", self.cmd("inbox", "--history", query))
        self.cmd("done", current)
        self.assertIsNone(self.inbox("tangerine", "--history")[0]["current_id"])

    def test_inbox_never_resolves_cycles_or_duplicate_targets(self):
        first = self.add("Copper")
        second = self.add("Brass", "--supersedes", first)
        saved = self.path.read_text()
        self.path.write_text(saved + "\n**2026-02-01 [session Other #" + second + "] Other**\n")
        self.assertIsNone(self.inbox("copper", "--history")[0]["current_id"])
        self.path.write_text(saved)
        self.cmd("done", second)
        self.path.write_text(self.path.read_text().replace("status: done", f"superseded by #{first}\nstatus: done", 1))
        self.assertIsNone(self.inbox("copper", "--history")[0]["current_id"])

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

    def test_python_launcher_and_native_exchange_one_record(self):
        launcher = BIN.parents[1] / "bin/inflight-python"

        def python(*args, sid="Beacon"):
            return subprocess.run(
                [launcher, *args],
                cwd=self.root,
                env=dict(self.env, INFLIGHT_SESSION_ID=sid, INFLIGHT_NATIVE=str(BIN)),
                check=True,
                text=True,
                capture_output=True,
                timeout=8,
            ).stdout

        key = self.add("Review", "Private notes", "--evidence", "pr=9")
        self.cmd("wait", key, "approval", "--if-revision", "1")
        python(
            "handoff",
            key,
            "--to",
            "Beacon",
            "--state",
            "built",
            "--next",
            "inspect",
            "--evidence",
            "build=17",
            "--if-revision",
            "2",
            sid="Atlas",
        )
        self.cmd("steer", key, "Do not publish.", "--if-revision", "3")
        brief = python("brief", "--handoffs")
        self.assertIn("Do not publish.", brief)
        self.assertNotIn("Private notes", brief)
        python("ack", key, "--through", "1", "--if-revision", "4", "--keep-next")
        python("release", key, "--next", "verify", "--if-revision", "5")
        self.cmd("claim", key, "--if-revision", "6")
        item = self.show(key)
        self.assertEqual((item["owner"], item["revision"], item["waiting"]), ("Atlas", 7, "approval"))
        self.assertEqual(item["evidence"], {"pr": "9", "build": "17"})
        self.assertEqual(item["continuity"]["through"], 0)
        self.assertIn("Private notes", item["entry"])
        self.assertNotIn("continuity", json.loads(item["entry"].splitlines()[1].removeprefix("inflight: ")))

    def test_owner_epoch_and_partial_ack(self):
        key = self.add()
        self.cmd("steer", key, "One")
        self.cmd("steer", key, "Two")
        self.cmd("delivered", key, "--if-revision", "3")
        self.cmd("ack", key, "--through", "1", "--if-revision", "4")
        before = self.path.read_bytes()
        pending = json.loads(self.cmd("pending", key, "--json"))
        self.assertEqual(pending["pending"], ["Two"])
        self.assertEqual(pending["continuity"]["delivered"], 3)
        self.assertEqual(pending["continuity"]["acknowledged"], 4)
        for args, code in [
            (("--through", "3", "--if-revision", "5"), 1),
            (("--through", "1"), 2),
            (("--through", "0", "--if-revision", "5"), 1),
        ]:
            self.cmd("ack", key, *args, rc=code)
        self.cmd("steer", key, "unrelated", sid="Other", rc=1)
        self.cmd("delivered", key, "--if-revision", "5", sid="Other", rc=1)
        self.assertEqual(before, self.path.read_bytes())
        self.cmd("handoff", key, "--to", "Beacon")
        self.cmd("handoff", key, "--to", "Atlas", sid="Beacon")
        self.cmd("ack", key, "--through", "2", "--if-revision", "5", rc=1)
        row = json.loads(self.cmd("pending", key, "--json"))
        self.assertEqual(row["pending"], ["One", "Two"])
        self.assertEqual([row["continuity"][k] for k in ("epoch", "delivered", "acknowledged")], [3, 0, 0])

    def test_replacement_combines_unresolved_work_and_preserves_receipt_collisions(self):
        keys = [self.add("Build"), self.add("Test")]
        for n, key in enumerate(keys):
            self.cmd("wait", key, f"approval{n}")
            self.cmd("steer", key, f"verify{n}")
            self.cmd("receipt", key, "--operation", "publish", "--outcome", "unknown", "--ref", f"event-{n}")
        replacement = self.add("Release", "--supersedes", keys[0], "--supersedes", keys[1])
        row = self.show(replacement)
        for n in range(2):
            self.assertIn(f"approval{n}", row["waiting"])
        flow = row["continuity"]
        self.assertEqual(flow["corrections"], ["verify0", "verify1"])
        self.assertEqual({r["ref"] for r in flow["receipts"].values()}, {"event-0", "event-1"})
        self.cmd("receipt", replacement, "--operation", "publish", "--outcome", "verified", "--ref", "review-123")
        self.assertEqual(self.show(replacement)["continuity"]["receipts"]["publish"]["outcome"], "verified")

    def test_corrupt_continuity_and_unsafe_inputs_do_not_write(self):
        key = self.add()
        before = self.path.read_bytes()
        self.cmd("add", "Forged", "Notes\ninflight-flow: {}", rc=4)
        self.cmd("steer", key, "correction\nstatus: done", rc=4)
        self.cmd("steer", key, "ghp_" + "a1" * 14, rc=5)
        self.cmd("receipt", key, "--operation", "send", "--outcome", "verified", "--ref", "  ", rc=2)
        self.cmd("receipt", key, "--operation", "send", "--outcome", "unknown", "--ref", "password=" + "z" * 12, rc=5)
        self.assertEqual(self.path.read_bytes(), before)
        self.cmd("steer", key, "Hold")
        broken = self.path.read_text().replace("inflight-flow: ", "inflight-flow: {")
        self.path.write_text(broken)
        self.assertIn("inflight-flow", self.cmd("check", rc=1))
        self.cmd("handoff", key, "--to", "Beacon", rc=1)
        self.cmd("add", "New", "--supersedes", key, rc=1)
        self.assertEqual(broken, self.path.read_text())

    def test_refresh_differentiates_unreadable_empty_and_available_without_writes(self):
        def refresh():
            return json.loads(self.event("brief", source="refresh"))

        self.assertEqual(refresh(), {"status": "error", "reason": "missing", "context": ""})
        self.cmd("init")
        self.assertEqual(refresh(), {"status": "empty", "context": ""})
        key = self.add()
        before = self.path.read_bytes()
        out = refresh()
        self.assertEqual(out["status"], "ok")
        self.assertIn(key, out["context"])
        self.assertEqual(refresh(), out)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.root / "inflight-state").exists())
        self.path.write_bytes(b"\xff")
        self.assertEqual(refresh()["status"], "error")
        self.assertEqual(json.loads(self.cmd("hook", "brief", data="{"))["status"], "error")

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
