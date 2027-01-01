#!/usr/bin/env python3
"""PR 2 arms: hook protocol v1, per-session state, backend chain, plugin
allowlist + entry-point loading, private-venv install. Stdlib only; every arm
runs against a temp home, never the user's files."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import venv
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "inflight-python"
sys.path.insert(0, str(ROOT / "src"))

from agent_inflight import backends, hook, plugins, state  # noqa: E402

SCRUB = (
    "HERMES_HOME",
    "HERMES_ROOT",
    "INFLIGHT_FILE",
    "INFLIGHT_MODE",
    "INFLIGHT_NATIVE",
    "HERMES_SESSION_ID",
    "INFLIGHT_SESSION_ID",
    "CODEX_SESSION_ID",
    "CODEX_THREAD_ID",
    "PI_SESSION_ID",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_PID",
    "INFLIGHT_HOME",
    "PYTHONPATH",
)


def env_for(home: Path, **extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env.update({"INFLIGHT_HOME": str(home), "HERMES_ROOT": str(home), "HOME": str(home), **extra})
    return env


def cli(home: Path, *args: str, stdin: str = "", py: str = sys.executable, **extra: str):
    p = subprocess.run(
        [py, str(BIN), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env_for(home, **extra),
        check=False,
        timeout=60,
    )
    return p.returncode, p.stdout, p.stderr


class Home(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name).resolve()
        self._env = {k: os.environ.get(k) for k in SCRUB}
        for k in SCRUB:
            os.environ.pop(k, None)
        os.environ["INFLIGHT_HOME"] = str(self.home)
        os.environ["HERMES_ROOT"] = str(self.home)
        (self.home / "inflight.md").write_text("## Right now\n\n")
        self.repo = self.home / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / "sub").mkdir()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._t.cleanup()

    def hook(self, event: str, payload) -> tuple:
        out = io.StringIO()
        real = sys.stdout
        sys.stdout = out
        try:
            rc = hook.run([event], stdin=io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
        finally:
            sys.stdout = real
        return rc, out.getvalue()


class HookProtocol(Home):
    def test_fail_open_on_handler_error(self):
        real = hook.handle

        def boom(*a, **k):
            raise RuntimeError("secret-ish detail")

        hook.handle = boom
        try:
            rc, out = self.hook("pre-tool", {"session_id": "s1"})
        finally:
            hook.handle = real
        self.assertEqual((rc, out), (0, ""))
        log = state.read_log()
        self.assertEqual(log[-1]["action"], "hook-error")
        self.assertEqual(log[-1]["error"], "RuntimeError")
        self.assertNotIn("secret-ish", state.hooks_log().read_text())

    def test_fail_open_via_cli(self):
        for event, stdin in (("pre-tool", "{not json"), ("pre-tool", "[1,2]"), ("nope", "{}"), ("", "")):
            rc, out, err = cli(self.home, "hook", *([event] if event else []), stdin=stdin)
            self.assertEqual((rc, out), (0, ""), f"{event!r} {stdin!r}: {err}")

    def test_public_brief_distinguishes_invalid_input_from_empty_tracker(self):
        for payload in ("", "[]", "{", '{"session_id":"s1"} trailing', '{"session_id":"../bad"}'):
            rc, out, err = cli(self.home, "hook", "brief", "--harness", "hermes", stdin=payload)
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out), {"status": "error", "reason": "request", "context": ""})
        rc, out, err = cli(self.home, "hook", "brief", "--harness", "hermes", stdin='{"session_id":"s1"}')
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out), {"status": "empty", "context": ""})
        self.assertFalse(state.state_dir().exists())
        self.assertFalse(state.hooks_log().exists())

    def test_bad_session_id_never_becomes_a_path(self):
        for bad in ("../../etc/x", "a/b", "..", ".hidden", "x" * 200, "id\n", "", 5):
            rc, out = self.hook("post-tool", {"session_id": bad, "cwd": str(self.repo)})
            self.assertEqual((rc, out), (0, ""))
            with self.assertRaises(ValueError):
                state.session_path(bad if isinstance(bad, str) else "a/b")
        sd = state.sessions_dir()
        self.assertFalse(sd.exists() and any(sd.iterdir()))
        self.assertFalse((self.home.parent / "etc").exists())

    def test_omp_shell_tracks_current_session_across_switch(self):
        for sid in ("first", "second"):
            rc, _, err = cli(self.home, "add", sid, PI_SESSION_ID=sid)
            self.assertEqual(rc, 0, err)
        rc, out, err = cli(self.home, "brief", "--mine", "--json", PI_SESSION_ID="second")
        self.assertEqual(rc, 0, err)
        self.assertEqual([e["owner"] for e in json.loads(out)["entries"]], ["second"])

    def test_codex_thread_and_explicit_override(self):
        os.environ.update(CODEX_THREAD_ID="thread-1", HERMES_SESSION_ID="outer")
        self.hook("post-tool", {"cwd": str(self.repo)})
        self.assertIn(str(self.repo), state.load("thread-1")["repos"])
        self.assertFalse(state.load("outer"))
        os.environ["INFLIGHT_SESSION_ID"] = "other-harness"
        self.hook("heartbeat", {})
        self.assertIn("heartbeat_at", state.load("other-harness"))
        os.environ.pop("INFLIGHT_SESSION_ID")
        os.environ["CODEX_THREAD_ID"] = "../invalid"
        self.assertEqual(self.hook("heartbeat", {}), (0, ""))
        self.assertEqual(state.read_log()[-1]["action"], "hook-refused")
        self.assertFalse(state.load("outer"))

    def test_state_recorded_private(self):
        self.hook("session-start", {"session_id": "s1", "cwd": str(self.repo / "sub"), "source": "startup"})
        self.hook(
            "post-tool",
            {"session_id": "s1", "cwd": str(self.repo), "tool": "Bash", "args": {"command": "echo TOPSECRETARG"}},
        )
        p = state.session_path("s1")
        d = json.loads(p.read_text())
        self.assertIn(str(self.repo), d["repos"])
        self.assertIsNone(d.get("ended_at"))
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        self.assertEqual(state.sessions_dir().stat().st_mode & 0o777, 0o700)
        self.assertEqual(state.state_dir().stat().st_mode & 0o777, 0o700)
        for f in [p, *state.hooks_log().parent.glob("*")]:
            if f.is_file():
                self.assertNotIn("TOPSECRETARG", f.read_text(errors="ignore"))

    def test_session_end_then_heartbeat_backend_says_ended(self):
        self.hook("session-start", {"session_id": "s1", "cwd": str(self.repo)})
        info = backends.HeartbeatBackend().lookup("s1")
        self.assertIsNone(info.ended_at)
        self.hook("session-end", {"session_id": "s1", "reason": "clear"})
        info = backends.HeartbeatBackend().lookup("s1")
        self.assertIsNotNone(info.ended_at)
        self.assertEqual(info.end_reason, "clear")
        self.hook("session-start", {"session_id": "s1", "source": "resume"})
        self.assertIsNone(backends.HeartbeatBackend().lookup("s1").ended_at)

    def test_collision_warning_once(self):
        self.hook("post-tool", {"session_id": "A", "cwd": str(self.repo)})
        rc, out = self.hook("pre-tool", {"session_id": "B", "cwd": str(self.repo / "sub")})
        self.assertIn("another active session (A)", out)
        rc, out2 = self.hook("pre-tool", {"session_id": "B", "cwd": str(self.repo)})
        self.assertEqual(out2, "")
        self.hook("session-end", {"session_id": "A"})
        rc, out3 = self.hook("pre-tool", {"session_id": "C", "cwd": str(self.repo)})
        self.assertEqual(out3, "")  # ended sessions don't collide

    def test_fresh_heartbeat_does_not_refresh_an_old_checkout(self):
        old = time.time() - hook.ACTIVE_WINDOW_S - 1
        state.update("A", repos={str(self.repo): old})
        self.hook("heartbeat", {"session_id": "A"})
        edit = {"session_id": "B", "cwd": str(self.repo)}
        self.assertEqual(self.hook("pre-tool", edit), (0, ""))
        self.hook("post-tool", {"session_id": "A", "cwd": str(self.repo)})
        self.assertIn("another active session (A)", self.hook("pre-tool", edit)[1])

    def test_resume_rearms_warning_but_compaction_does_not(self):
        state.update("A", repo=str(self.repo))
        edit = {"session_id": "B", "cwd": str(self.repo)}
        self.assertIn("another active session (A)", self.hook("pre-tool", edit)[1])
        self.hook("session-start", dict(edit, source="compact"))
        self.assertEqual(self.hook("pre-tool", edit), (0, ""))
        self.hook("session-end", edit)
        self.hook("session-start", dict(edit, source="resume"))
        self.assertIn("another active session (A)", self.hook("pre-tool", edit)[1])
        self.assertEqual(self.hook("pre-tool", edit), (0, ""))

    def test_session_start_prints_brief(self):
        (self.home / "inflight.md").write_text(
            "## Right now\n\n**2026-10-01 10:00 [session s1 #aaaaaa] — mine: NOT pushed.** x\n\n"
            "**2026-10-01 09:00 [session s2 #bbbbbb] — theirs.** y\n"
        )
        for source, reason in (
            ("startup", "session start"),
            ("clear", "session start"),
            ("compact", "compaction"),
            ("resume", "resume"),
        ):
            rc, out = self.hook("session-start", {"session_id": "s1", "source": source})
            self.assertEqual(rc, 0)
            self.assertIn(f"[inflight brief: {reason}]", out)
            self.assertIn("mine: NOT pushed.** x", out)  # own entry, in full
            self.assertIn("#bbbbbb UNKNOWN 10-01 s2: theirs.", out)  # other entry, one line, no body
            self.assertNotIn(" y\n", out + "\n")
            self.assertIn("Verify on disk", out)

    def test_handoff_mode_reads_obligations_without_recording_a_session(self):
        settings = {"INFLIGHT_MODE": "handoff", "PI_SESSION_ID": "reader"}
        payload = json.dumps({"session_id": "reader", "cwd": str(self.repo), "source": "startup"})
        tracker = self.home / "inflight.md"
        rc, added, err = cli(
            self.home,
            "add",
            "review",
            "--repo",
            str(self.repo),
            "--next",
            "check CI",
            "--json",
            INFLIGHT_SESSION_ID="writer",
        )
        self.assertEqual(rc, 0, err)
        key = json.loads(added)["id"]
        args = ("hook", "session-start", "--harness", "claude-code")
        self.assertEqual(cli(self.home, *args, stdin=payload, **settings)[:2], (0, ""))
        self.assertIn(key, cli(self.home, "brief", "--all", **settings)[1])
        self.assertNotIn(key, cli(self.home, "brief", **settings)[1])
        self.assertEqual(cli(self.home, "handoff", key, "--to", "reader", INFLIGHT_SESSION_ID="writer")[0], 0)
        before = tracker.read_bytes()
        code, text, err = cli(self.home, *args, stdin=payload, **settings)
        self.assertEqual(code, 0, err)
        context = json.loads(text)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("check CI", context)
        self.assertIn(key, context)
        for event in ("pre-tool", "post-tool", "heartbeat", "cwd-changed", "session-end"):
            self.assertEqual(cli(self.home, "hook", event, stdin=payload, **settings)[:2], (0, ""))
        self.assertEqual(tracker.read_bytes(), before)
        self.assertFalse(state.state_dir().exists())
        self.assertFalse(state.hooks_log().exists())

    def test_session_start_nothing_open_prints_nothing(self):
        rc, out = self.hook("session-start", {"session_id": "s1", "source": "startup"})
        self.assertEqual((rc, out), (0, ""))

    def test_hook_log_whitelist(self):
        state.log("x", session="s1", tool_args="LEAK", content="LEAK", error="E")
        text = state.hooks_log().read_text()
        self.assertNotIn("LEAK", text)
        self.assertEqual(state.hooks_log().stat().st_mode & 0o777, 0o600)

    def test_force_override_logged_without_value(self):
        fake = "sk-proj-" + "x9Y" * 30
        rc, out, err = cli(self.home, "add", f"leak {fake}", "--force", INFLIGHT_SESSION_ID="s1")
        self.assertEqual(rc, 0, err)
        log = [r for r in state.read_log() if r["action"] == "secret-force"]
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["kinds"], ["openai/anthropic-style key"])
        self.assertRegex(log[0]["entry_id"], r"^[0-9a-f]{6}$")
        self.assertNotIn(fake, state.hooks_log().read_text())


class Backends(Home):
    def test_chain_heartbeat_used_when_no_hermes_db(self):
        self.hook("post-tool", {"session_id": "cc-1", "cwd": str(self.repo)})
        (self.home / "inflight.md").write_text("## Right now\n\n**2026-10-01 10:00 [session cc-1 #aaaaaa] — x.**\n")
        rc, out, err = cli(self.home, "sessions", "--json")
        d = json.loads(out)
        self.assertEqual(d["backend"], "heartbeat")
        self.assertEqual(d["entries"][0]["status"], "ACTIVE")
        self.assertEqual(d["entries"][0]["backend"], "heartbeat")

    def test_status_override_and_unknown_falls_through(self):
        class A:
            name = "a"

            def available(self):
                return True

            def lookup(self, sid):
                return backends.SessionInfo(status="UNKNOWN")

        class B:
            name = "b"

            def available(self):
                return True

            def lookup(self, sid):
                return backends.SessionInfo(status="ENDED", end_reason="x")

        ch = backends.Chain([A(), B()])
        info = ch.lookup("q")
        self.assertEqual((info["backend"], info["status"]), ("b", "ENDED"))
        self.assertEqual(ch.lineage("q"), ["q"])  # B has no lineage(): default

    def test_broken_backend_skipped(self):
        class Bad:
            name = "bad"

            def available(self):
                return True

            def lookup(self, sid):
                raise RuntimeError("x")

        self.assertIsNone(backends.Chain([Bad()]).lookup("q"))
        self.assertEqual(state.read_log()[-1]["action"], "backend-error")


def make_plugin_pkg(where: Path, name: str, marker: Path, api: int = 1) -> Path:
    """A real installable package with an `agent_inflight.backends` entry point.
    Its module writes `marker` on import, so tests can prove it was (not) imported."""
    pkg = where / f"src_{name}"
    mod = pkg / f"{name}_mod"
    mod.mkdir(parents=True)
    (mod / "__init__.py").write_text(
        textwrap.dedent(f"""
        from pathlib import Path
        Path({str(marker)!r}).write_text("imported")
        PLUGIN_API_VERSION = {api}
        class Backend:
            name = {name!r}
            def available(self):
                return True
            def lookup(self, sid):
                return {{"status": "ACTIVE", "last_activity_at": 1.0, "title": "from {name}"}} if sid.startswith("ext-") else None
    """)
    )
    (pkg / "pyproject.toml").write_text(
        textwrap.dedent(f"""
        [build-system]
        requires = ["setuptools>=61"]
        build-backend = "setuptools.build_meta"
        [project]
        name = "{name}"
        version = "0.0.1"
        [project.entry-points."agent_inflight.backends"]
        {name} = "{name}_mod:Backend"
    """)
    )
    return pkg


def install_dist_info(site: Path, name: str, src_root: Path) -> None:
    """Install without pip/network: a .pth for the source + a dist-info with
    entry_points.txt. Exactly what importlib.metadata reads."""
    (site / f"{name}.pth").write_text(str(src_root) + "\n")
    di = site / f"{name}-0.0.1.dist-info"
    di.mkdir()
    (di / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.0.1\n")
    (di / "entry_points.txt").write_text(f"[agent_inflight.backends]\n{name} = {name}_mod:Backend\n")


class PluginsEndToEnd(Home):
    """Done-criterion 2: a throwaway plugin in a temp venv, enabled by name,
    discovered by `inflight-python plugin sessions`, with zero edits to this repo."""

    def setUp(self):
        super().setUp()
        self.venv = self.home / "venv"
        # Match `python -m venv` on POSIX. Standalone CPython 3.9 locates
        # its standard library relative to the real executable.
        venv.EnvBuilder(symlinks=True).create(self.venv)
        self.py = str(self.venv / "bin" / "python")
        site = Path(
            subprocess.check_output(
                [self.py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], text=True
            ).strip()
        )
        self.marker_ok = self.home / "ok.marker"
        self.marker_off = self.home / "off.marker"
        for name, marker in (("goodbe", self.marker_ok), ("offbe", self.marker_off)):
            pkg = make_plugin_pkg(self.home, name, marker)
            install_dist_info(site, name, pkg)
        (self.home / "inflight.md").write_text(
            "## Right now\n\n**2026-10-01 10:00 [session ext-1 #aaaaaa] — from a plugin session.**\n"
        )

    def test_listed_but_not_imported_until_enabled(self):
        rc, out, err = cli(self.home, "plugin", "list", py=self.py)
        self.assertEqual(rc, 0, err)
        self.assertIn("disabled  goodbe", out)
        self.assertIn("disabled  offbe", out)
        rc, out, err = cli(self.home, "plugin", "sessions", "--json", py=self.py)
        self.assertIn(json.loads(out)["entries"][0]["status"], ("UNKNOWN", "NO-BACKEND"))
        self.assertFalse(self.marker_ok.exists() or self.marker_off.exists(), "imported without enable")

    def test_enable_then_sessions_uses_it(self):
        rc, out, err = cli(self.home, "plugin", "enable", "goodbe", py=self.py)
        self.assertEqual(rc, 0, err)
        rc, out, err = cli(self.home, "plugin", "sessions", "--json", py=self.py)
        d = json.loads(out)
        e = d["entries"][0]
        self.assertEqual((e["status"], e["backend"], e["title"]), ("ACTIVE", "goodbe", "from goodbe"))
        self.assertTrue(self.marker_ok.exists())
        self.assertFalse(self.marker_off.exists(), "a plugin not on the allowlist was imported")
        cfg = state.state_dir() / "config.json"
        self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
        acts = [r["action"] for r in state.read_log()]
        self.assertIn("plugin-enable", acts)
        rc, out, err = cli(self.home, "plugin", "disable", "goodbe", py=self.py)
        self.assertIn("plugin-disable", [r["action"] for r in state.read_log()])

    def test_enable_unknown_refused(self):
        rc, out, err = cli(self.home, "plugin", "enable", "nosuch", py=self.py)
        self.assertEqual(rc, 1)

    def test_add_and_hook_never_import_plugins(self):
        cli(self.home, "plugin", "enable", "goodbe", py=self.py)
        if self.marker_ok.exists():
            self.marker_ok.unlink()
        rc, _, err = cli(self.home, "add", "x", py=self.py, INFLIGHT_SESSION_ID="s1")
        self.assertEqual(rc, 0, err)
        rc, _, err = cli(self.home, "check", py=self.py)
        self.assertEqual(rc, 0, err)
        rc, out, err = cli(self.home, "hook", "pre-tool", stdin='{"session_id":"s1"}', py=self.py)
        self.assertEqual((rc, out), (0, ""), err)
        self.assertEqual(state.load("s1")["session"], "s1")
        self.assertFalse(self.marker_ok.exists(), "fast-path command imported a plugin")


class EntryPointShim(unittest.TestCase):
    def test_39_dict_shape(self):
        from importlib import metadata

        real = metadata.entry_points

        class EP:
            name, value = "x", "m:B"

        def fake():  # Python 3.9: a dict of group -> tuple, no .select
            return {plugins.GROUP: (EP(),), "other": ()}

        metadata.entry_points = fake
        try:
            self.assertEqual([e.name for e in plugins._entry_points()], ["x"])
        finally:
            metadata.entry_points = real

    def test_current_python(self):
        self.assertIsInstance(plugins._entry_points(), list)


class NestedHarnessId(unittest.TestCase):
    """Claude Code started from a Hermes terminal inherits HERMES_SESSION_ID.
    The nearest harness ancestor owns the id. Real process chain, real `ps`."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.t = Path(self._t.name)
        self.env = {k: v for k, v in os.environ.items() if k not in SCRUB + ("CLAUDE_PID",)}
        self.env.update(PYTHONPATH=str(ROOT / "src"), HERMES_SESSION_ID="H-outer", CLAUDE_CODE_SESSION_ID="cc-inner")

    def tearDown(self):
        self._t.cleanup()

    def chain(self, *names: str) -> List[str]:
        """Build launchers outer->inner; each runs the next as a child (never
        exec), the innermost runs python. `claude` is a shell script that
        exports CLAUDE_PID=$$, as Claude Code does; `hermes*` is a python
        process with hermes in its args, as the real Hermes runtime is."""
        nxt = f"{sys.executable} -c 'from agent_inflight import paths; print(paths.session_id())'"
        for name in reversed(names):
            exe = self.t / name
            if name.startswith("hermes"):
                # Real Hermes is a python process with `hermes` in its args.
                exe.write_text(f"import subprocess, sys\nsys.exit(subprocess.call({nxt!r}, shell=True))\n")
                nxt = f"{sys.executable} {exe}"
            else:
                pid = "export CLAUDE_PID=$$\n" if name == "claude" else ""
                exe.write_text(f"{pid}{nxt}\nexit $?\n")
                nxt = f"/bin/sh {exe}"
        return nxt.split(" ", 1)[:1] + [nxt.split(" ", 1)[1]]

    def me(self, *names: str) -> str:
        p = subprocess.run(self.chain(*names), env=self.env, capture_output=True, text=True, timeout=20)
        return p.stdout.strip() or p.stderr.strip()

    def test_claude_inside_hermes_uses_claude_id(self):
        self.assertEqual(self.me("hermes-agent", "claude", "zsh"), "cc-inner")

    def test_hermes_inside_claude_uses_hermes_id(self):
        self.assertEqual(self.me("claude", "hermes-agent", "zsh"), "H-outer")

    def test_stale_claude_pid_falls_back_to_hermes(self):
        from agent_inflight import paths

        env = {
            "HERMES_SESSION_ID": "H",
            "CLAUDE_CODE_SESSION_ID": "C",
            "CLAUDE_PID": "999999",
            "INFLIGHT_SESSION_ID": "",
            "CODEX_THREAD_ID": "",
            "CODEX_SESSION_ID": "",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            self.assertEqual(paths.session_id(), "H")
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_override_and_single_id_unchanged(self):
        from agent_inflight import paths

        keys = (
            "INFLIGHT_SESSION_ID",
            "CODEX_SESSION_ID",
            "CODEX_THREAD_ID",
            "HERMES_SESSION_ID",
            "CLAUDE_CODE_SESSION_ID",
            "CLAUDE_PID",
        )
        old = {k: os.environ.get(k) for k in keys}
        try:
            for k in keys:
                os.environ.pop(k, None)
            os.environ["CLAUDE_CODE_SESSION_ID"] = "C"
            self.assertEqual(paths.session_id(), "C")
            os.environ["INFLIGHT_SESSION_ID"] = "X"
            os.environ["HERMES_SESSION_ID"] = "H"
            self.assertEqual(paths.session_id(), "X")
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


class Install(unittest.TestCase):
    """install-python.sh offline + idempotent, into a temp home."""

    def test_new_hermes_skill_directory_does_not_hide_tracker(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t).resolve()
            env = {"INFLIGHT_HOME": ""}
            rc, _, err = cli(home, "init", **env)
            self.assertEqual(rc, 0, err)
            (home / ".hermes" / "skills" / "inflight-tracker").mkdir(parents=True)
            self.assertEqual(cli(home, "path", **env)[1].strip(), str(home / ".agent-inflight" / "inflight.md"))
            existing = home / ".hermes" / "inflight.md"
            existing.touch()
            self.assertEqual(cli(home, "path", **env)[1].strip(), str(existing))

    def test_installer_respects_shared_skill(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t).resolve()
            hermes = home / ".hermes"
            skills = hermes / "skills"
            shared = home / ".agents" / "skills" / "inflight-tracker"
            shared.mkdir(parents=True)
            (shared / "SKILL.md").write_text("managed externally")
            skills.mkdir(parents=True)
            (skills / "inflight-tracker").symlink_to(shared)
            env = env_for(home, INFLIGHT_BIN_DIR=str(home / "bin"), HERMES_HOME=str(hermes))
            subprocess.run(
                ["sh", str(ROOT / "install-python.sh"), "--no-plugin"],
                env=env,
                capture_output=True,
                check=True,
                timeout=30,
            )
            self.assertEqual((skills / "inflight-tracker" / "SKILL.md").read_text(), "managed externally")
            self.assertFalse((skills / "agent" / "inflight-tracker").exists())

    def test_install_venv_launcher_idempotent(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t).resolve()
            env = env_for(home, INFLIGHT_BIN_DIR=str(home / "bin"), HERMES_HOME=str(home / "nohermes"))
            env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")

            def run():
                return subprocess.run(
                    ["sh", str(ROOT / "install-python.sh"), "--no-skill", "--no-plugin"],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )

            p1 = run()
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            st = home / "inflight-state"
            self.assertTrue((st / "venv" / "bin" / "python").exists(), p1.stdout + p1.stderr)
            self.assertEqual(os.readlink(home / "bin" / "inflight"), str(st / "inflight"))
            self.assertEqual(st.stat().st_mode & 0o777, 0o700)
            p = subprocess.run([str(home / "bin" / "inflight"), "check"], env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn("not the pinned venv", p.stdout)
            p = subprocess.run([sys.executable, str(BIN), "check"], env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn("not the pinned venv", p.stdout)
            p2 = run()
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertIn("ok venv", p2.stdout)
            self.assertIn("ok launcher", p2.stdout)
            self.assertIn("(up to date)", p2.stdout)
            # missing venv: launcher still runs, and says so on stderr (never silently)
            shutil.rmtree(st / "venv")
            p = subprocess.run([str(home / "bin" / "inflight"), "path"], env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("private venv missing", p.stderr)
            self.assertEqual(p.stdout.count("\n"), 1)  # stdout stays machine-clean


if __name__ == "__main__":
    unittest.main()
