"""Run staged native commands and OMP callbacks outside the source tree."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_modern_adapters import ADAPTERS, ROOT, TypeScriptHost


class NativeAdapter(TypeScriptHost):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "work space"
        (self.repo / ".git").mkdir(parents=True)
        stage = self.home / "package root"
        self.bin = stage / "usr/local/bin"
        self.cli = self.bin / "inflight"
        self.env = dict.fromkeys(("HOME", "INFLIGHT_HOME", "HERMES_HOME", "HERMES_ROOT"), str(self.home))
        self.env.update(PATH=os.defpath, DESTDIR=str(stage), PREFIX="/usr/local")
        self.run_cmd([ROOT / "install.sh"])
        self.env.update(
            INFLIGHT_BIN_DIR=str(self.bin),
            INFLIGHT_MODE="handoff",
            INFLIGHT_SESSION_ID="outer",
            PATH=os.pathsep.join((str(ADAPTERS / "omp"), str(self.bin), os.defpath)),
        )

    def run_cmd(self, command, stdin="", *, rc=0, **env):
        result = subprocess.run(
            command, cwd=self.repo, env={**self.env, **env}, text=True, input=stdin, capture_output=True, timeout=15
        )
        self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
        return result.stdout.strip()

    def test_staged_cli_and_removal(self):
        version = (ROOT / "VERSION").read_text().strip()
        self.assertEqual(self.run_cmd([self.cli, "--version"], PATH=""), f"inflight {version} (Blood)")
        self.assertEqual(self.run_cmd(["inflight", "me"], PI_SESSION_ID="inner"), "[session inner]")
        self.run_cmd([self.cli, "init"])
        tracker = self.home / "inflight.md"
        saved = tracker.read_bytes()
        self.run_cmd([ROOT / "uninstall.sh"], INFLIGHT_BIN_DIR="")
        self.assertTrue(self.cli.exists())
        self.run_cmd([ROOT / "uninstall.sh", "--apply"], INFLIGHT_BIN_DIR="")
        self.assertFalse(self.cli.exists())
        self.assertEqual(tracker.read_bytes(), saved)
        self.cli.write_bytes(b"existing command")
        self.run_cmd([ROOT / "install.sh"], rc=2, INFLIGHT_BIN_DIR="/usr/local/bin")
        self.run_cmd([ROOT / "uninstall.sh", "--apply"], rc=1, INFLIGHT_BIN_DIR="")
        self.assertEqual(self.cli.read_bytes(), b"existing command")

    def test_wrapper_session_start(self):
        self.run_cmd(["inflight", "add", "Review release", "--next", "Read the diff"], PI_SESSION_ID="reader")
        payload = json.dumps(dict(session_id="reader", source="resume", cwd=str(self.repo)))
        brief = self.run_cmd(
            ["inflight", "hook", "session-start", "--harness", "omp"],
            payload,
            INFLIGHT_SESSION_ID="reader",
            PI_SESSION_ID="outer",
        )
        self.assertIn("Read the diff", brief)
        self.assertFalse((self.home / "inflight-state/sessions").exists())

    def test_prompt_time_transfer(self):
        self.javascript("handoff")
        self.assertFalse((self.home / "inflight-state/sessions").exists())


if __name__ == "__main__":
    unittest.main()
