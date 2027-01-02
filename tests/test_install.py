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

    def call(self, *args, rc=0, stdin=""):
        result = subprocess.run(
            args, env=self.env, cwd=self.home, capture_output=True, input=stdin, text=True, timeout=120
        )
        self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_missing_compiler_never_installs_python(self):
        repo = self.home / "source"
        (repo / "blood").mkdir(parents=True)
        (repo / "blood/platform.c").touch()
        for name in ("install.sh", "Makefile"):
            shutil.copy2(ROOT / name, repo / name)
        self.env["BLOOD"] = "missing-blood-compiler"
        output = self.call(repo / "install.sh", rc=2)
        self.assertIn("missing-blood-compiler", output)
        self.assertFalse(os.path.lexists(self.cli))
        self.assertFalse(self.data.exists())

    def test_native_install_works_without_checkout_and_preserves_tracker(self):
        repo = self.home / "source"
        (repo / "blood").mkdir(parents=True)
        (repo / "blood/platform.c").touch()
        for name in ("install.sh", "uninstall.sh", "Makefile"):
            shutil.copy2(ROOT / name, repo / name)
        shutil.copy(ROOT / "blood/inflight", repo / "blood/inflight")
        self.call(repo / "install.sh")
        self.assertFalse(self.cli.is_symlink())
        self.assertFalse(self.manifest.exists())
        moved = self.home / "moved"
        repo.rename(moved)
        self.assertIn("(Blood)", self.call(self.cli, "--version"))
        self.call(self.cli, "init")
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
        self.assertIn("Would remove", self.call(moved / "uninstall.sh"))
        self.call(moved / "uninstall.sh", "--apply")
        self.assertFalse(os.path.lexists(self.cli))
        self.assertEqual(saved, tracker.read_bytes())

    def test_host_and_checkout_use_blood_for_tracker_and_hook(self):
        self.env["INFLIGHT_SESSION_ID"] = "reader"
        host = ROOT / "bin/inflight-python"
        self.assertIn("(Blood)", self.call(host, "--version"))
        self.call(host, "init")
        task = json.loads(self.call(host, "add", "Check totals", "--json"))
        self.call(ROOT / "bin/inflight", "steer", task["id"], "Check the subtotal")
        self.assertEqual(
            json.loads(self.call(host, "pending", task["id"], "--json"))["pending"], ["Check the subtotal"]
        )
        self.env["INFLIGHT_MODE"] = "handoff"
        result = json.loads(
            self.call(
                host,
                "hook",
                "brief",
                "--harness",
                "omp",
                stdin=json.dumps({"session_id": "reader", "cwd": str(self.home), "source": "refresh"}),
            )
        )
        self.assertEqual(result["status"], "ok")
        self.assertIn("Check the subtotal", result["context"])

    def test_missing_or_recursive_override_cannot_use_another_core(self):
        recursive = self.home / "recursive"
        recursive.symlink_to(ROOT / "bin/inflight")
        for override in (self.home / "missing", recursive, ROOT / "bin/inflight-python"):
            self.env["INFLIGHT_NATIVE"] = str(override)
            for launcher in (ROOT / "bin/inflight", ROOT / "bin/inflight-python"):
                with self.subTest(launcher=launcher, override=override):
                    self.assertIn("INFLIGHT_NATIVE", self.call(launcher, "init", rc=1))
                    self.assertFalse(self.data.exists())
                    for args in (("hook", "session-start"), ("codex-hook",), ("hook", "brief")):
                        result = subprocess.run(
                            [launcher, *args],
                            cwd=self.home,
                            env=self.env,
                            input="{}",
                            capture_output=True,
                            text=True,
                            timeout=5,
                            check=True,
                        )
                        if args == ("hook", "brief"):
                            self.assertEqual(
                                json.loads(result.stdout), {"status": "error", "reason": "unavailable", "context": ""}
                            )
                        else:
                            self.assertEqual(result.stdout, "")

    def test_installed_lookup_skips_legacy_and_recursive_launchers(self):
        repo = self.home / "source"
        shutil.copytree(ROOT / "bin", repo / "bin")
        legacy = self.home / "legacy/inflight"
        legacy.parent.mkdir()
        legacy.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 2.0; else echo legacy; fi\n')
        legacy.chmod(0o700)
        self.cli.parent.mkdir()
        self.cli.write_text(f'#!/bin/sh\nexec "{repo}/bin/inflight" "$@"\n')
        self.cli.chmod(0o700)
        native = self.home / "native bin/inflight"
        native.parent.mkdir()
        shutil.copy(ROOT / "blood/inflight", native)
        self.env["PATH"] = os.pathsep.join([str(legacy.parent), str(native.parent), self.env["PATH"]])
        self.assertEqual(self.call(repo / "bin/inflight", "path").strip(), str(self.data / "inflight.md"))

    def recovery_launcher(self):
        repo = self.home / "source"
        shutil.copytree(ROOT / "bin", repo / "bin")
        self.env["PATH"] = os.defpath
        self.env["CALLS"] = str(self.home / "calls")
        return repo / "bin/inflight"

    def recovery_binary(self, path, commands):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "#!/bin/sh\n"
            "case $1 in\n"
            "  --version) echo 'inflight 2.2.0 (Blood)'; exit 0 ;;\n"
            f"  --help) echo 'inflight 2.2.0 (Blood) | {commands}'; exit 0 ;;\n"
            "esac\n"
            'echo "$0 $*" >> "$CALLS"\n'
            'case $1 in hook|codex-hook) cat >/dev/null ;; *) echo "$0" ;; esac\n'
        )
        path.chmod(0o700)
        return path

    def test_recovery_prefers_capabilities_at_the_same_version(self):
        launcher = self.recovery_launcher()
        self.recovery_binary(self.cli, "pending inbox")
        current = self.recovery_binary(self.home / "new bin/inflight", "pending --preflight inbox")
        self.env["PATH"] = str(current.parent) + os.pathsep + self.env["PATH"]
        for args in (("inbox", "two words"), ("pending", "abc"), ("path",)):
            self.assertEqual(self.call(launcher, *args).strip(), str(current))
        self.assertEqual(
            Path(self.env["CALLS"]).read_text().splitlines(),
            [f"{current} inbox two words", f"{current} pending abc", f"{current} path"],
        )

    def test_stale_checkout_and_explicit_recovery_selection(self):
        launcher = self.recovery_launcher()
        stale = self.recovery_binary(launcher.parents[1] / "blood/inflight", "pending")
        self.recovery_binary(self.cli, "inbox pending [--preflight]")
        self.assertEqual(self.call(launcher, "inbox").strip(), str(self.cli))
        self.env["INFLIGHT_NATIVE"] = str(stale)
        output = self.call(launcher, "inbox")
        self.assertIn(f"{stale} lacks inbox", output)
        self.assertIn("INFLIGHT_NATIVE", output)
        self.assertEqual(Path(self.env["CALLS"]).read_text().splitlines(), [f"{self.cli} inbox", f"{stale} inbox"])

    def test_stale_install_preserves_legacy_commands_and_quiet_hooks(self):
        launcher = self.recovery_launcher()
        self.recovery_binary(self.cli, "path pending hook")
        self.assertEqual(self.call(launcher, "path").strip(), str(self.cli))
        self.assertEqual(self.call(launcher, "pending", "abc").strip(), str(self.cli))
        self.assertIn("make build", self.call(launcher, "inbox"))
        self.assertIn("lacks --preflight", self.call(launcher, "show", "abc", "--preflight"))
        for args in (("hook", "session-start"), ("codex-hook",)):
            self.assertEqual(self.call(launcher, *args, stdin="{}"), "")

    def test_standalone_round_trip_without_checkout(self):
        repo = self.home / "copy $1"
        for folder in ("bin", "src"):
            shutil.copytree(ROOT / folder, repo / folder)
        for file in ("install-python.sh", "VERSION"):
            shutil.copy2(ROOT / file, repo / file)
        self.env["INFLIGHT_NATIVE"] = str(ROOT / "blood/inflight")
        self.call(repo / "install-python.sh")
        self.assertIn("(Blood)", self.call(self.cli, "--version"))
        self.assertIn("Refusing removal", self.call(ROOT / "uninstall.sh", "--apply", rc=1))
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
        probe = self.home / "broken-init"
        probe.write_text('#!/bin/sh\nmkdir "$INFLIGHT_HOME/inflight.md"\n')
        probe.chmod(0o700)
        self.env["INFLIGHT_NATIVE"] = str(probe)
        output = self.call(ROOT / "install-python.sh", rc=1)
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
