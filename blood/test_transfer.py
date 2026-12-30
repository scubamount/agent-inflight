"""Native ownership and lifecycle transactions against a private synthetic tracker."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


BIN = Path(__file__).resolve().with_name("inflight")
KEY = "c0ffee"


class Transfer(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.env = {key: str(self.home) for key in ("HOME", "INFLIGHT_HOME", "HERMES_HOME", "HERMES_ROOT")}
        self.env["PATH"] = os.environ["PATH"]
        self.path = self.home / "inflight.md"
        self.path.write_text(f"## Right now\n\n**2026-01-02 [session A #{KEY}] Publish report.**\nKeep these notes.\n")
        self.path.chmod(0o600)

    def cli(self, *args: str, sid: str = "A", rc: int = 0) -> str:
        result = subprocess.run(
            [BIN, *args],
            cwd=self.home,
            env=dict(self.env, INFLIGHT_SESSION_ID=sid),
            input="",
            text=True,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, rc, (args, result.stdout, result.stderr))
        return result.stdout + result.stderr

    def unchanged(self, *args: str, sid: str = "A", rc: int = 0) -> str:
        before = self.path.stat()
        saved = self.path.read_bytes()
        output = self.cli(*args, sid=sid, rc=rc)
        after = self.path.stat()
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        return output

    def check_item(self, **expected: object) -> None:
        item = json.loads(self.cli("show", KEY, "--json"))
        self.assertEqual({k: item[k] for k in expected}, expected)
        self.assertEqual(item["creator"], "A")
        self.assertIn("Keep these notes.", item["entry"])

    def test_recipient_can_see_creator_and_complete_next_step(self):
        step = (
            "Check the invoice totals against the signed delivery list, then review the rounding adjustment on line 43."
        )
        self.cli("handoff", KEY, "--to", "B", "--next", step)
        brief = self.cli("brief", sid="B")
        self.assertIn(f"[session A #{KEY}]", brief)
        self.assertIn("Owner: B", brief)
        self.assertIn(step, brief)
        self.assertIn("Keep these notes.", brief)
        self.assertNotIn("inflight: {", brief)

    def test_owner_and_context_commit_together(self):
        self.cli("update", KEY, "--evidence", "review=9", "--next", "assemble")
        self.cli("wait", KEY, "approval")
        with self.path.open("a") as tracker:
            tracker.write("status: paused (stale since 2026-01-03)\n")
        self.cli(
            "handoff",
            KEY,
            "--to",
            "B",
            "--if-revision",
            "2",
            "--state",
            "ready",
            "--next",
            "publish",
            "--evidence",
            "build=17",
            "--evidence",
            "check=passed",
        )
        self.check_item(
            owner="B",
            revision=3,
            state="active",
            waiting="approval",
            summary="ready",
            next_step="publish",
            evidence={"review": "9", "build": "17", "check": "passed"},
        )
        self.unchanged("update", KEY, "--evidence", "build=", "--evidence", "build=17", "--state", "ready", sid="B")
        self.cli(
            "release",
            KEY,
            "--if-revision",
            "3",
            "--state",
            "rebuilt",
            "--next",
            "",
            "--evidence",
            "check=",
            "--evidence",
            "build=18",
            sid="B",
        )
        self.check_item(
            owner=None,
            revision=4,
            waiting="approval",
            summary="rebuilt",
            next_step="",
            evidence={"review": "9", "build": "18"},
        )
        self.unchanged("done", KEY, "--if-revision", "4", sid="B", rc=1)
        self.cli("done", KEY, "--if-revision", "4", sid="")
        self.check_item(owner=None, revision=5, state="done", waiting="approval")

    def test_transfer_errors_and_previews_do_not_write(self):
        self.cli("update", KEY, "--state", "initial")
        synthetic = "ghp_" + "Z7" * 15
        for command in [("release", KEY), ("handoff", KEY, "--to", "B")]:
            with self.subTest(command=command[0]):
                self.unchanged(*command, "--state", "preview", "--dry-run", "--if-revision", "1")
                self.unchanged(*command, "--next", "old", "--if-revision", "0", rc=1)
                for sid in ("C", "", "bad id"):
                    self.unchanged(*command, "--state", "new", sid=sid, rc=1)
                self.unchanged(*command, "--repo", str(self.home), rc=2)
                self.unchanged(*command, "--state", "--dry-run", rc=2)
                self.unchanged(*command, "--evidence", "ok=1", "--evidence", "broken", rc=2)
                self.unchanged(*command, "--next", "one\ntwo", rc=4)
                for flag, value in [("--state", synthetic), ("--evidence", "ref=" + synthetic)]:
                    self.assertNotIn(synthetic, self.unchanged(*command, flag, value, rc=5))
        for target in ("A", "bad id", "", synthetic):
            self.assertNotIn(synthetic, self.unchanged("handoff", KEY, "--to", target, "--state", "new", rc=1))
        self.unchanged("handoff", KEY, "--next", "test", rc=2)
        self.unchanged("release", "Publish report", rc=1)
        self.cli("done", KEY)
        self.unchanged("handoff", KEY, "--to", "B", "--state", "reopen", rc=1)
        self.unchanged("release", KEY, rc=1)

    def test_guarded_legacy_lifecycle_and_no_ops(self):
        self.unchanged("wait", KEY, "--clear", "--if-revision", "0")
        self.unchanged("done", KEY, "--if-revision", "0", "--dry-run")
        self.cli("wait", KEY, "review", "--if-revision", "0")
        self.cli("wait", KEY, "team   approval", "--if-revision", "1")
        self.check_item(owner="A", revision=2, waiting="team approval")
        self.unchanged("wait", KEY, "team approval", "--if-revision", "2")
        for command in [("done", KEY), ("wait", KEY, "--clear"), ("wait", KEY, "review")]:
            self.assertIn("revision changed", self.unchanged(*command, "--if-revision", "1", rc=1))
            for sid in ("B", ""):
                self.unchanged(*command, "--if-revision", "2", sid=sid, rc=1)
        self.cli("wait", KEY, "--clear", "--if-revision", "2")
        self.cli("done", KEY, "--if-revision", "3")
        self.unchanged("done", KEY, "--if-revision", "4")
        self.unchanged("done", KEY, "--reopen", "--if-revision", "3", rc=1)
        self.cli("done", KEY, "--reopen", "--if-revision", "4")
        self.check_item(owner="A", revision=5, state="active", waiting="")

    def test_unguarded_legacy_wait_does_not_adopt(self):
        self.cli("wait", KEY, "review", sid="")
        self.check_item(revision=0, waiting="review")
        self.cli("done", KEY, "--if-revision", "0")
        self.check_item(revision=1, state="done", owner="A", waiting="review")

    def test_only_the_owner_can_confirm_and_partial_ack_survives_updates(self):
        self.cli("handoff", KEY, "--to", "B")
        self.cli("steer", KEY, "Check draft")
        self.cli("steer", KEY, "Hold publication", sid="B")
        self.unchanged("steer", KEY, "Not involved", sid="stranger", rc=1)
        self.unchanged("steer", KEY, "Not signed in", sid="", rc=1)
        self.unchanged("delivered", KEY, "--if-revision", "3", rc=1)
        self.unchanged("ack", KEY, "--if-revision", "3", "--through", "2", rc=1)
        self.unchanged("ack", KEY, "--through", "1", sid="B", rc=2)
        self.unchanged("ack", KEY, "--if-revision", "3", "--through", "3", sid="B", rc=1)
        self.cli("ack", KEY, "--if-revision", "3", "--through", "1", sid="B")
        self.unchanged("ack", KEY, "--if-revision", "4", "--through", "0", sid="B", rc=1)
        self.cli("update", KEY, "--state", "Checked", sid="B")
        row = json.loads(self.cli("pending", KEY, "--json", sid="B"))
        self.assertEqual(row["pending"], ["Hold publication"])
        self.assertEqual(row["continuity"]["acknowledged"], 3)
        self.assertEqual(row["continuity"]["delivered"], 0)
        self.assertIn("unacknowledged corrections", self.cli("done", KEY, sid="B"))

    def test_corrupt_continuity_does_not_disappear_on_update(self):
        self.cli("update", KEY, "--next", "Check the report")
        self.cli("steer", KEY, "Check draft")
        damaged = self.path.read_text().replace('"through":0', '"through":9')
        self.path.write_text(damaged)
        self.assertIn("inflight-flow:", self.unchanged("update", KEY, "--state", "working", rc=1))
        self.assertIn("inflight-flow:", self.unchanged("pending", KEY, "--json", rc=1))
        self.assertIn("inflight-flow:", self.unchanged("check", rc=1))

    def test_unusable_lock_does_not_tell_the_owner_to_just_retry(self):
        self.path.with_suffix(".md.lock").mkdir()
        message = self.unchanged("handoff", KEY, "--to", "B", rc=3)
        self.assertIn("write access", message)
        self.assertIn(".lock", message)

    def test_only_one_guarded_writer_can_commit(self):
        commands = [("wait", KEY, "approval"), ("handoff", KEY, "--to", "B", "--state", "ready")]
        writers = [
            subprocess.Popen(
                [BIN, *cmd, "--if-revision", "0"],
                cwd=self.home,
                env=dict(self.env, INFLIGHT_SESSION_ID="A"),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            for cmd in commands
        ]
        outputs = [writer.communicate(timeout=8)[0] for writer in writers]
        codes = [writer.returncode for writer in writers]
        self.assertCountEqual(codes, [0, 1], outputs)
        self.assertIn("revision changed", outputs[codes.index(1)])
        if codes[0] == 0:
            self.check_item(revision=1, owner="A", waiting="approval", summary="")
        else:
            self.check_item(revision=1, owner="B", waiting="", summary="ready")

    def test_explicit_handoff_scope_is_exclusive(self):
        for scope in [("--mine",), ("--all",), ("--orphaned",), ("--repo", str(self.home))]:
            self.assertIn("choose one brief scope", self.unchanged("brief", "--handoffs", *scope, rc=2))


if __name__ == "__main__":
    unittest.main()
