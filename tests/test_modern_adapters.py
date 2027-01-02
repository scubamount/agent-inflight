#!/usr/bin/env python3
"""Isolated host callbacks -> child process -> real inflight CLI. No running agents."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = ROOT / "adapters"
CODEX = ADAPTERS / "codex"


class TypeScriptHost(unittest.TestCase):
    runtime = None

    def javascript(self, host, script="modern_adapters.mjs", **env):
        if self.runtime is None:
            type(self).runtime = self.find_runtime()
        self.run_cmd([*self.runtime, str(ROOT / "tests" / script), host], **env)

    def find_runtime(self):
        for name in ("bun", "node"):
            binary = shutil.which(name)
            if not binary:
                continue
            probe = subprocess.run(
                [binary, "--version"],
                env=self.env,
                cwd=self.repo,
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            if probe.returncode:
                continue
            runtime = [binary]
            if name == "bun":
                runtime.append("--no-install")
            else:
                version = tuple(map(int, probe.stdout.strip().lstrip("v").split(".")[:2]))
                if version < (22, 6):
                    continue
                if version < (22, 18) or (23, 0) <= version < (23, 6):
                    runtime.append("--experimental-strip-types")
            return runtime
        self.skipTest("TypeScript callbacks require Bun or Node >=22.6")


class ModernAdapters(TypeScriptHost):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "work space"
        (self.repo / ".git").mkdir(parents=True)
        (self.home / "second" / ".git").mkdir(parents=True)
        (self.home / "inflight.md").write_text(
            "## Right now\n\n**2026-01-01 [session ses_alpha #aaaaaa] — First.** Alpha detail\n\n"
            "**2026-01-01 [session ses_beta #bbbbbb] — Second.** Beta detail\n",
            encoding="utf-8",
        )
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.env = dict(
            HOME=str(self.home),
            TMPDIR=str(self.home),
            INFLIGHT_HOME=str(self.home),
            INFLIGHT_BIN_DIR=str(self.bin),
            INFLIGHT_SESSION_ID="outer",
            PYTHONDONTWRITEBYTECODE="1",
            PATH=os.pathsep.join((str(self.bin), str(Path(sys.executable).parent), os.defpath)),
        )
        # Enforce privacy at the process boundary, before the core could ignore extra fields.
        self.launcher = self.bin / "inflight"
        self.launcher.write_text(
            """#!/usr/bin/env python3
import json, os, subprocess, sys

cli = """
            + repr(str(ROOT / "blood" / "inflight"))
            + """
if sys.argv[1] != "hook":
    os.execv(cli, [cli, *sys.argv[1:]])
p = json.load(sys.stdin)
assert p["session_id"] == os.environ["INFLIGHT_SESSION_ID"]
assert set(p) <= {"session_id", "cwd", "tool", "call_id", "reason", "source"}
with open(os.path.join(os.environ["HOME"], "calls.jsonl"), "a") as f:
    print(json.dumps([sys.argv[2], os.getenv("INFLIGHT_MODE"), p]), file=f)
if sys.argv[2] == "brief" and "TEST_REPLY" in os.environ:
    print(os.environ["TEST_REPLY"])
    sys.exit(int(os.getenv("TEST_EXIT", "0")))
sys.exit(subprocess.run([cli, *sys.argv[1:]], input=json.dumps(p), text=True, timeout=4).returncode)
"""
        )
        self.launcher.chmod(0o700)
        self.run_cmd(
            [ROOT / "blood" / "inflight", "hook", "post-tool"],
            json.dumps({"session_id": "peer", "cwd": str(self.repo)}),
        )
        hooks = self.home / ".codex" / "hooks"
        hooks.mkdir(parents=True)
        (hooks / "inflight.py").symlink_to(CODEX / "inflight.py")
        self.config = json.loads((CODEX / "hooks.json").read_text())["hooks"]

    def run_cmd(self, command, stdin="", **env):
        result = subprocess.run(
            command,
            cwd=self.repo,
            env={**self.env, **env},
            text=True,
            input=stdin,
            capture_output=True,
            timeout=12,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout.strip()

    def state(self, sid):
        return json.loads((self.home / "inflight-state" / "sessions" / (sid + ".json")).read_text())

    def codex(self, event, raw=None, **fields):
        command = self.config[event][0]["hooks"][0]["command"]
        payload = {"hook_event_name": event, "session_id": "ses_alpha", "cwd": str(self.repo), **fields}
        return self.run_cmd(["sh", "-c", command], json.dumps(payload) if raw is None else raw)

    def test_codex_native_context_and_end(self):
        start = json.loads(self.codex("SessionStart", source="startup"))
        self.assertIn("Alpha detail", start["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(start["hookSpecificOutput"]["hookEventName"], "SessionStart")
        tool = dict(tool_name="apply_patch", tool_use_id="call-1", tool_input={"command": "not forwarded"})
        warning = json.loads(self.codex("PreToolUse", **tool))
        message = warning["hookSpecificOutput"]["additionalContext"]
        self.assertIn("peer", message)
        self.assertEqual(warning, {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": message}})
        self.assertEqual(self.codex("PostToolUse", tool_response="not forwarded", **tool), "")
        self.assertEqual(self.codex("SessionEnd", reason="other"), "")
        state = self.state("ses_alpha")
        self.assertEqual((state["harness"], state["end_reason"]), ("codex", "other"))
        self.assertIn(str(self.repo), state["repos"])
        self.assertIn("Alpha detail", self.codex("SessionStart", source="resume"))
        self.assertIsNone(self.state("ses_alpha")["ended_at"])

    def test_codex_fail_open(self):
        for raw in ("{", "[]", '{"hook_event_name":"Stop"}'):
            self.assertEqual(self.codex("PreToolUse", raw), "")
        self.assertEqual(self.codex("SessionStart", session_id="", source="resume"), "")
        self.launcher.write_text("#!/bin/sh\necho 'not context'\nexit 2\n")
        self.assertEqual(self.codex("SessionStart", source="resume"), "")
        self.launcher.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(3)\nprint('too late')\n")
        self.assertEqual(self.codex("PreToolUse", tool_name="Bash", tool_use_id="call-2"), "")

    def test_native_shell_ids_override_outer_only_for_cli(self):
        for adapter, env, expected in (
            ("omp", {"PI_SESSION_ID": "one"}, "one"),
            ("omp", {"PI_SESSION_ID": "two"}, "two"),
            ("codex", {"CODEX_THREAD_ID": "thread"}, "thread"),
            ("codex", {"CODEX_SESSION_ID": "parent", "CODEX_THREAD_ID": "sub"}, "parent"),
        ):
            path = str(ADAPTERS / adapter) + os.pathsep + self.env["PATH"]
            command = ["sh", "-c", 'inflight me && echo "$INFLIGHT_SESSION_ID"']
            self.assertEqual(self.run_cmd(command, PATH=path, **env), f"[session {expected}]\nouter")

    def test_omp(self):
        self.javascript("omp")
        state = self.state("ses_alpha")
        self.assertEqual(state["harness"], "omp")
        self.assertIn(str(self.repo), state["repos"])
        self.assertTrue(state["ended_at"])
        self.assertIsNone(self.state("ses_beta")["ended_at"])

    def test_opencode(self):
        self.javascript("opencode")
        state = self.state("ses_alpha")
        self.assertEqual(state["harness"], "opencode")
        self.assertIn(str(self.repo), state["repos"])
        self.assertTrue(state["ended_at"])
        self.assertIn(str(self.home / "second"), self.state("ses_beta")["repos"])
        self.assertIsNone(self.state("ses_beta")["ended_at"])

    def test_opencode_v1(self):
        self.javascript("v1")
        self.assertTrue(self.state("ses_alpha")["ended_at"])

    def test_every_host_follows_the_delivery_table(self):
        for host in ("omp", "opencode", "v1"):
            with self.subTest(host=host):
                self.javascript(host, "brief_delivery.mjs")

    def handoff_host(self, host, **env):
        for name, item in (("alpha", "aaaaaa"), ("beta", "bbbbbb")):
            self.run_cmd(
                [ROOT / "blood" / "inflight", "update", item, "--next", f"publish {name}"],
                INFLIGHT_SESSION_ID=f"ses_{name}",
            )
        self.javascript(host, **env)
        calls = [json.loads(line) for line in (self.home / "calls.jsonl").read_text().splitlines()]
        expected = {"ses_alpha": self.repo}
        if host != "v1":
            expected["ses_beta"] = self.home / "second"
        self.assertEqual({p["session_id"] for _, _, p in calls}, set(expected))
        for event, mode, p in calls:
            self.assertEqual((event, mode), ("brief", "handoff"))
            sid = p["session_id"]
            self.assertEqual(p, {"session_id": sid, "cwd": str(expected[sid]), "source": "refresh"})
            self.assertFalse((self.home / "inflight-state" / "sessions" / f"{sid}.json").exists())

    def test_omp_handoff_mode(self):
        self.handoff_host("omp", INFLIGHT_MODE="handoff")

    def test_omp_private_launcher(self):
        private = self.launcher.rename(self.home / "private launcher")
        self.launcher.write_text("#!/bin/sh\nexit 1\n")
        self.launcher.chmod(0o700)
        self.handoff_host("omp", PRIVATE_CLI=str(private))

    def test_missing_private_launcher(self):
        self.javascript("missing", PRIVATE_CLI=str(self.home / "missing"))
        self.assertFalse((self.home / "calls.jsonl").exists())

    def test_opencode_handoff_mode(self):
        self.handoff_host("opencode", INFLIGHT_MODE="handoff")

    def test_opencode_v1_handoff_mode(self):
        self.handoff_host("v1", INFLIGHT_MODE="handoff")

    def test_missing_cli(self):
        self.launcher.unlink()
        self.javascript("missing")


if __name__ == "__main__":
    unittest.main()
