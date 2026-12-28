#!/usr/bin/env python3
"""Exercise a cached local plugin without a Codex install or account."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/codex"
ADAPTER = ROOT / "adapters/codex"


class CodexPlugin(unittest.TestCase):
    def test_marketplace_and_skill(self):
        catalog = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
        self.assertEqual(catalog["name"], "inflight-local")
        entry = next(p for p in catalog["plugins"] if p["name"] == "agent-inflight")
        self.assertEqual(entry["source"], {"source": "local", "path": "./plugins/codex"})
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        manifest = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["name"], entry["name"])
        skill = (PLUGIN / manifest["skills"] / "inflight-handoff/SKILL.md").read_text()
        self.assertTrue(skill.startswith("---\nname: inflight-handoff\ndescription: "))
        self.assertIn("inflight handoff", skill)

    def test_cached_python_reference(self):
        self.run_cached("hooks/hooks.json", "hooks.json", ROOT / "bin/inflight-python")

    def test_cached_hooks_with_fallback_cli(self):
        self.run_cached(None, "native.json", ROOT / "bin/inflight-python")

    def test_cached_hooks_match_adapter_and_run(self):
        self.run_cached(None, "native.json", ROOT / "blood/inflight")

    def run_cached(self, reference, config, executable):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            cache = home / "plugin cache"
            shutil.copytree(PLUGIN, cache, symlinks=True)
            manifest = json.loads((cache / ".codex-plugin/plugin.json").read_text())
            hooks = json.loads((cache / (reference or manifest["hooks"])).read_text())["hooks"]
            expected = (ADAPTER / config).read_text().replace("$HOME/.codex", "${PLUGIN_ROOT}")
            self.assertEqual(hooks, json.loads(expected)["hooks"])
            self.assertEqual((cache / "hooks/inflight.py").read_bytes(), (ADAPTER / "inflight.py").read_bytes())
            env = dict(
                HOME=tmp,
                CODEX_HOME=str(home / ".codex"),
                PLUGIN_ROOT=str(cache),
                INFLIGHT_HOME=tmp,
                PYTHONDONTWRITEBYTECODE="1",
                PATH=os.pathsep.join((tmp, str(Path(sys.executable).parent), os.defpath)),
            )
            (home / "inflight").symlink_to(executable)
            (home / ".git").mkdir()
            for event in ("SessionStart", "PreToolUse", "PostToolUse", "SessionEnd"):
                command = hooks[event][0]["hooks"][0]["command"]
                payload = dict(
                    hook_event_name=event,
                    session_id="sample",
                    cwd=str(home),
                    source="startup",
                    tool_name="Bash",
                    tool_use_id="call-1",
                    reason="other",
                )
                # The hook gives up after about a second, so a busy computer can
                # miss an event. The host sends many; send this one again.
                record = home / "inflight-state/sessions/sample.json"
                recorded = {"PostToolUse": "repos", "SessionEnd": "ended_at"}.get(event, "harness")
                for _ in range(10):
                    subprocess.run(
                        ["sh", "-c", command],
                        input=json.dumps(payload),
                        text=True,
                        cwd=home,
                        env=env,
                        check=True,
                        capture_output=True,
                        timeout=10,
                    )
                    state = json.loads(record.read_text()) if record.exists() else {}
                    if state.get(recorded):
                        break
                self.assertEqual(state["harness"], "codex")
            self.assertIn(str(home), state["repos"])
            self.assertEqual(state["end_reason"], "other")
            self.assertFalse((home / ".codex/hooks.json").exists())


if __name__ == "__main__":
    unittest.main()
