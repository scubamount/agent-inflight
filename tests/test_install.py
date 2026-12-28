#!/usr/bin/env python3
"""Offline install and removal through the public entry points."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Version(unittest.TestCase):
    def test_every_package_carries_the_same_version(self):
        # An installed plugin or skill sees an update only when its number changes.
        version = (ROOT / "VERSION").read_text().strip()
        found = {}
        for name in ("plugins/claude-code/.claude-plugin/plugin.json", "plugins/codex/.codex-plugin/plugin.json"):
            found[name] = json.loads((ROOT / name).read_text())["version"]
        for name, pattern in (
            ("src/agent_inflight/__init__.py", r'__version__ = "(.+)"'),
            ("skills/agent/inflight-tracker/SKILL.md", r'version: "(.+)"'),
            ("adapters/hermes/plugin/plugin.yaml", r'version: "(.+)"'),
            ("blood/package.blood", r'version: "(.+)"'),
            ("CHANGELOG.md", r"## (\d.+)"),
        ):
            found[name] = re.search(pattern, (ROOT / name).read_text(encoding="utf-8")).group(1)
        self.assertEqual(found, dict.fromkeys(found, version))


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.hermes = self.home / "hermes"
        self.hermes.mkdir()
        self.data = self.home / "tracker's files"
        self.state = self.data / "inflight-state"
        self.manifest = self.state / "install.json"
        self.cli = self.home / "bin/inflight"
        self.plugin = self.hermes / "plugins/agent-inflight"
        self.env = dict(
            HOME=str(self.home),
            TMPDIR=str(self.home),
            HERMES_HOME=str(self.hermes),
            HERMES_ROOT=str(self.hermes),
            INFLIGHT_HOME=str(self.data),
            INFLIGHT_BIN_DIR=str(self.cli.parent),
            PIP_NO_INDEX="1",
            PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"],
        )

    def call(self, *args, rc=0):
        result = subprocess.run(args, env=self.env, cwd=self.home, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_fallback_installs_a_working_cli_and_preserves_the_tracker(self):
        repo = self.home / "source"
        for folder in ("bin", "src", "adapters/codex"):
            shutil.copytree(ROOT / folder, repo / folder)
        for file in ("install.sh", "install-python.sh", "uninstall.sh", "uninstall-python.sh", "VERSION", "Makefile"):
            shutil.copy2(ROOT / file, repo / file)
        (repo / "blood").mkdir()
        (repo / "blood/platform.c").touch()
        self.env["BLOOD"] = "missing-blood-compiler"
        self.call(repo / "install.sh")
        self.call(self.cli, "add", "Review receipt", "--next", "Confirm the total")
        self.assertIn("Confirm the total", self.call(self.cli, "brief"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        sender, receiver = re.findall(r"```sh\n(# Session [AB]\n.*?)```", readme, re.S)
        self.env["PATH"] = str(self.cli.parent) + os.pathsep + self.env["PATH"]
        add, handoff = sender.rstrip().rsplit("\n", 1)
        task = json.loads(self.call("sh", "-eu", "-c", add))
        self.env["INFLIGHT_SESSION_ID"] = task["creator"]
        self.call("sh", "-eu", "-c", handoff.replace("4e0028", task["id"]))
        brief = self.call("sh", "-eu", "-c", receiver.replace("4e0028", task["id"]))
        self.assertIn("Review the diff", brief)
        entry = json.loads(self.call(self.cli, "show", task["id"], "--json"))
        self.assertEqual((entry["creator"], entry["owner"], entry["state"]), ("build-7", "review-3", "done"))
        tracker = self.data / "inflight.md"
        saved = tracker.read_bytes()
        self.assertIn("would remove", self.call(repo / "uninstall.sh"))
        self.call(repo / "uninstall.sh", "--apply")
        self.assertFalse(os.path.lexists(self.cli))
        self.assertEqual(saved, tracker.read_bytes())

    def test_standalone_round_trip_without_checkout(self):
        repo = self.home / "copy $1"
        for folder in ("bin", "src"):
            shutil.copytree(ROOT / folder, repo / folder)
        for file in ("install-python.sh", "VERSION"):
            shutil.copy2(ROOT / file, repo / file)
        self.call(repo / "install-python.sh")
        self.assertEqual(list(self.hermes.iterdir()), [])
        self.assertEqual(self.manifest.stat().st_mode & 0o777, 0o600)
        self.assertIn(str(self.cli), self.call(self.cli, "doctor"))
        tracker = self.data / "inflight.md"
        saved = {tracker: tracker.read_bytes()}
        for path in (
            self.data / "inflight-archive/old.md",
            self.state / "sessions/example.json",
            self.state / "config.json",
            self.state / "hooks.log",
        ):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"untouched")
            saved[path] = path.read_bytes()
        repo.rename(self.home / "moved")
        for cmd in ((ROOT / "uninstall-python.sh",), (self.cli, "uninstall")):
            self.assertIn("would remove", self.call(*cmd))
            self.assertTrue(self.cli.exists())
        self.call(self.cli, "uninstall", "--apply")
        for path in (self.cli, self.state / "inflight", self.manifest, self.state / "venv"):
            self.assertFalse(os.path.lexists(path), path)
        for path, content in saved.items():
            self.assertEqual(path.read_bytes(), content)

    def test_hermes_opt_in_and_mixed_changes(self):
        self.call(ROOT / "install-python.sh")
        self.call(ROOT / "install-python.sh", "--hermes")
        self.assertEqual(os.readlink(self.plugin), str(ROOT / "adapters/hermes/plugin"))
        self.assertFalse((self.hermes / "skills").exists())
        self.assertFalse((self.hermes / "config.yaml").exists())
        self.call(ROOT / "install-python.sh", "--no-skill", "--no-plugin")
        self.plugin.unlink()
        self.plugin.symlink_to("other")
        backend = self.state / "venv/added"
        backend.write_text("user installed")
        launcher = self.state / "inflight"
        launcher.write_text("local changes")
        self.assertIn("changed", self.call(ROOT / "bin/inflight-python", "doctor", rc=1))
        self.call(ROOT / "uninstall-python.sh", "--apply")
        self.assertFalse(self.cli.is_symlink())
        self.assertEqual(os.readlink(self.plugin), "other")
        self.assertEqual(backend.read_text(), "user installed")
        self.assertEqual(launcher.read_text(), "local changes")

    def test_legacy_options_and_unowned_sibling(self):
        self.call(ROOT / "install-python.sh", "--no-skill")
        self.assertTrue(self.plugin.is_symlink())
        self.call(ROOT / "install-python.sh", "--no-plugin", "--hermes-cron")
        skill = self.hermes / "skills/agent/inflight-tracker/SKILL.md"
        cron = self.hermes / "scripts/inflight-trim.sh"
        self.assertTrue(skill.is_file())
        self.assertTrue(os.access(cron, os.X_OK))
        sibling = skill.with_name("notes.md")
        sibling.write_bytes(b"mine")
        self.call(ROOT / "uninstall-python.sh", "--apply")
        self.assertFalse(skill.exists() or cron.exists() or self.plugin.is_symlink())
        self.assertEqual(sibling.read_bytes(), b"mine")

    def test_unowned_paths_and_unknown_install(self):
        self.plugin.parent.mkdir()
        self.plugin.symlink_to("someone-else")
        self.assertIn("unowned", self.call(ROOT / "install-python.sh", "--hermes", rc=1))
        self.assertFalse(self.cli.is_symlink())
        self.cli.parent.mkdir()
        self.cli.write_text("legacy")
        self.call(ROOT / "install-python.sh", rc=1)
        self.assertIn("No manifest", self.call(ROOT / "uninstall-python.sh", "--apply"))
        self.assertEqual(self.cli.read_text(), "legacy")
        self.assertEqual(os.readlink(self.plugin), "someone-else")

    def test_invalid_manifest_and_abbreviated_apply_fail_closed(self):
        self.call(ROOT / "install-python.sh")
        self.call(ROOT / "uninstall-python.sh", "--ap", rc=2)
        self.assertTrue(self.cli.exists())
        self.manifest.write_text('{"version": 1, "owned": {"../inflight.md": "bad"}}')
        self.call(ROOT / "uninstall-python.sh", "--apply", rc=1)
        self.assertTrue(self.cli.exists())
        self.manifest.unlink()
        self.manifest.symlink_to(self.data / "inflight.md")
        self.call(ROOT / "uninstall-python.sh", "--apply", rc=1)
        self.assertTrue(self.cli.exists())

    def test_installed_commands_refuse_tracker_drift(self):
        self.call(ROOT / "install-python.sh")
        manifest = self.manifest.read_bytes()
        original = self.data / "inflight.md"
        other = self.home / "other"
        for settings in (
            {"INFLIGHT_FILE": str(self.data / "other.md")},
            {"INFLIGHT_HOME": str(other)},
            {"INFLIGHT_HOME": "", "HERMES_HOME": str(other)},
            {"INFLIGHT_HOME": "", "HERMES_HOME": ""},
        ):
            self.env["INFLIGHT_FILE"] = ""
            self.env.update(settings)
            current = self.call(self.cli, "path").strip()
            self.assertNotEqual(current, str(original))
            for args in (("doctor",), ("uninstall",), ("uninstall", "--apply")):
                output = self.call(self.cli, *args, rc=1)
                self.assertIn("tracker mismatch", output)
                self.assertIn(current, output)
                self.assertIn(str(original), output)
                self.assertEqual(self.manifest.read_bytes(), manifest)
                self.assertTrue(self.cli.exists())
                self.assertTrue((self.state / "venv/bin/python").exists())

    def test_venv_config_required_but_packages_may_change(self):
        self.call(ROOT / "install-python.sh")
        venv = self.state / "venv"
        package = next(venv.glob("lib/python*/site-packages")) / "backend.py"
        package.write_bytes(b"# user package")
        self.call(self.cli, "doctor")
        self.call(ROOT / "install-python.sh")
        config = venv / "pyvenv.cfg"
        other = self.home / "original.cfg"
        original = config.read_bytes()
        config.rename(other)
        for kind in ("missing", "changed", "linked"):
            if kind == "changed":
                other.rename(config)
                config.write_bytes(original + b"\n# changed\n")
            elif kind == "linked":
                config.write_bytes(original)
                config.rename(other)
                config.symlink_to(other)
            with self.subTest(kind=kind):
                self.assertIn("venv", self.call(self.cli, "doctor", rc=1))
                self.call(ROOT / "install-python.sh", "--hermes", rc=1)
                self.assertFalse(self.plugin.is_symlink())
                self.assertEqual(package.read_bytes(), b"# user package")
        self.call(self.cli, "uninstall", "--apply")
        self.assertEqual(package.read_bytes(), b"# user package")
        self.assertTrue(config.is_symlink())

    def test_tracker_cannot_overlap_install_targets(self):
        candidates = [self.state, self.cli, self.plugin, self.cli.parent, self.cli / "tracker.md"]
        if sys.platform == "darwin":
            candidates.extend([self.state.with_name("INFLIGHT-STATE"), self.home / "BIN/INFLIGHT"])
        for tracker in candidates:
            with self.subTest(tracker=tracker):
                self.env["INFLIGHT_FILE"] = str(tracker)
                output = self.call(ROOT / "install-python.sh", "--hermes", rc=1)
                self.assertIn("tracker", output)
                self.assertFalse(os.path.lexists(tracker))
                self.assertFalse((tracker.parent / "inflight-state").exists())

    def test_tracker_must_be_regular_after_init(self):
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
from agent_inflight import installer
installer.entries.init_main = lambda argv: installer.paths.inflight_file().mkdir()
sys.exit(installer.main([]))
"""
        output = self.call(sys.executable, "-IB", "-c", probe, ROOT / "src", rc=1)
        self.assertIn("regular file", output)
        self.assertEqual(list(self.state.iterdir()), [])
        self.assertFalse(os.path.lexists(self.cli))

    def test_unusable_tracker_fails_before_install(self):
        self.data.mkdir()
        tracker = self.data / "inflight.md"
        for kind in ("directory", "dangling", "fifo", "invalid text", "read only"):
            with self.subTest(kind=kind):
                if kind == "directory":
                    tracker.mkdir()
                elif kind == "dangling":
                    tracker.symlink_to("missing")
                elif kind == "fifo":
                    os.mkfifo(tracker)
                elif kind == "invalid text":
                    tracker.write_bytes(b"\xff")
                else:
                    tracker.write_bytes(b"legacy")
                    tracker.chmod(0o400)
                try:
                    self.assertIn("tracker", self.call(ROOT / "install-python.sh", "--hermes", rc=1))
                    self.assertFalse(self.state.exists())
                    self.assertFalse(self.cli.is_symlink() or self.plugin.is_symlink())
                finally:
                    if tracker.is_dir():
                        tracker.rmdir()
                    else:
                        tracker.unlink()
        tracker.write_bytes(b"legacy\r\n")
        self.call(ROOT / "install-python.sh")
        self.assertEqual(tracker.read_bytes(), b"legacy\r\n")

    def test_wrong_bin_directory_cannot_orphan_the_install(self):
        self.call(ROOT / "install-python.sh")
        self.env["INFLIGHT_BIN_DIR"] = str(self.home / "other")
        self.call(ROOT / "uninstall-python.sh", "--apply", rc=1)
        self.assertTrue(self.manifest.exists())
        self.assertTrue(self.cli.exists())

    def test_no_install_through_linked_skill_directory(self):
        shared = self.home / "elsewhere"
        shared.mkdir()
        skill = self.hermes / "skills/agent/inflight-tracker"
        skill.parent.mkdir(parents=True)
        skill.symlink_to(shared)
        self.call(ROOT / "install-python.sh", "--no-plugin", rc=1)
        self.assertEqual(list(shared.iterdir()), [])

    def test_replaced_venv_is_not_reused(self):
        self.call(ROOT / "install-python.sh")
        venv = self.state / "venv"
        venv.rename(self.state / "other")
        (venv / "bin").mkdir(parents=True)
        (venv / "bin/python").symlink_to(sys.executable)
        self.call(ROOT / "install-python.sh", rc=1)
        self.call(ROOT / "uninstall-python.sh", "--apply")
        self.assertTrue((venv / "bin/python").is_symlink())


if __name__ == "__main__":
    unittest.main()
