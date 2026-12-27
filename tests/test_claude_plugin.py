#!/usr/bin/env python3
"""Exercise the native plugin from a local checkout without Claude Code."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/claude-code"
sys.path.insert(0, str(ROOT / "src"))

from agent_inflight import adapter_claude  # noqa: E402


class ClaudePlugin(unittest.TestCase):
    def test_local_marketplace_bundles_handoff(self):
        catalog = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(catalog["name"], "inflight-local")
        entry, = [p for p in catalog["plugins"] if p["name"] == "agent-inflight"]
        self.assertEqual(ROOT / entry["source"], PLUGIN)
        manifest = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(manifest["name"], entry["name"])
        skill = (PLUGIN / "skills/handoff/SKILL.md").read_text()
        self.assertIn("name: handoff", skill)
        self.assertIn("inflight handoff", skill)

    def test_native_hooks_match_adapter_and_fail_open(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        expected = adapter_claude.desired("inflight")
        for group in expected.values():
            group["hooks"][0]["command"] += " 2>/dev/null || :"
        self.assertEqual(hooks, {event: [group] for event, group in expected.items()})

        with tempfile.TemporaryDirectory() as home:
            repo = Path(home) / "checkout"
            (repo / ".git").mkdir(parents=True)
            env = {"HOME": home, "INFLIGHT_HOME": home, "CLAUDE_CONFIG_DIR": home + "/.claude",
                   "PYTHONDONTWRITEBYTECODE": "1", "PATH": home}

            def invoke(event, sid):
                payload = {"session_id": sid, "cwd": str(repo), "tool_name": "Write",
                           "tool_input": {"content": "ignored-fixture"}}
                cmd = hooks[event][0]["hooks"][0]["command"]
                result = subprocess.run(["/bin/sh", "-c", cmd], cwd=repo, env=env, input=json.dumps(payload),
                                        text=True, capture_output=True, check=True, timeout=10)
                self.assertEqual(result.stderr, "")
                return result.stdout

            for event in hooks:
                self.assertEqual(invoke(event, "missing"), "")
            (Path(home) / "inflight").symlink_to(ROOT / "bin/inflight-python")
            env["PATH"] = os.pathsep.join((home, str(Path(sys.executable).parent), os.defpath))
            self.assertEqual(invoke("PostToolUse", "writer"), "")
            out = json.loads(invoke("PreToolUse", "reader"))["hookSpecificOutput"]
            self.assertEqual(set(out), {"hookEventName", "additionalContext"})
            self.assertEqual(out["hookEventName"], "PreToolUse")
            self.assertIn("writer", out["additionalContext"])
            for path in Path(home).rglob("*"):
                if path.is_file():
                    self.assertNotIn(b"ignored-fixture", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
