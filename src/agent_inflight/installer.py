"""Offline per-user installation, invoked by install-python.sh."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

from . import lifecycle, paths, safety

ROOT = Path(__file__).resolve().parents[2]


def launcher(files: dict, tracker: Path) -> bytes:
    return f"""#!/bin/sh
case "${{1:-}}" in
    doctor|uninstall) exec python3 -IB {shlex.quote(str(files["helper"]))} {shlex.quote(str(tracker))} "$@" ;;
esac
PY={shlex.quote(str(files["venv"] / "bin/python"))}
[ -x "$PY" ] || {{ echo "inflight: private venv missing; using python3 without backend plugins" >&2; PY=python3; }}
exec "$PY" -B {shlex.quote(str(ROOT / "bin/inflight-python"))} "$@"
""".encode()


def check_tracker(tracker: Path, *, allow_missing: bool = False) -> None:
    try:
        mode = tracker.lstat().st_mode
    except FileNotFoundError:
        if allow_missing:
            return
        raise
    if not stat.S_ISREG(mode) or not mode & 0o444 or not mode & 0o222 or not os.access(tracker, os.R_OK | os.W_OK):
        raise ValueError(f"tracker must be a readable, writable regular file: {tracker}")
    try:
        tracker.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"tracker is not UTF-8: {tracker}") from exc


def selected_targets(state: Path, args: argparse.Namespace) -> Dict[str, Path]:
    files = lifecycle.targets(state)
    hermes = lifecycle.hermes_home()
    legacy = not args.hermes and (args.no_skill or args.no_plugin or args.hermes_cron)
    if not (args.hermes or legacy) or args.no_plugin or not hermes.is_dir():
        del files["plugin"]
    if not legacy or args.no_skill or not hermes.is_dir() or (hermes / "skills/inflight-tracker/SKILL.md").is_file():
        del files["skill"]
    if not args.hermes_cron:
        del files["cron"]
    return files


def comparison_path(path: Path) -> Path:
    # Missing leaves cannot be compared with samefile on case-insensitive macOS volumes.
    real = os.path.realpath(path)
    return Path(real.casefold() if sys.platform == "darwin" else real)


def install(tracker: Path, state: Path, files: Dict[str, Path]) -> None:
    hermes = lifecycle.hermes_home()
    manifest = state / "install.json"
    data: dict = {"version": 1, "tracker": str(tracker), "checkout": str(ROOT), "owned": {}, "paths": {}}
    if os.path.lexists(manifest):
        data = lifecycle.load(manifest, tracker)
        if data["checkout"] != str(ROOT):
            raise ValueError("different checkout; uninstall the previous installation first")
    owned = data["owned"]
    existing = set()
    for key, path in files.items():
        if key in ("plugin", "skill", "cron"):
            for parent in path.parents:
                if parent == hermes:
                    break
                if parent.is_symlink():
                    raise ValueError(f"refusing linked integration directory: {parent}")
        if not os.path.lexists(path):
            continue
        if key not in owned:
            raise ValueError(f"refusing to replace unowned {path}; review it manually")
        if key == "venv":  # User-installed backend packages may have changed it.
            if lifecycle.interpreter(path) != data.get("interpreter"):
                raise ValueError(f"invalid venv: {path}")
        elif (not path.is_symlink() and path.is_dir()) or lifecycle.fingerprint(path, []) != owned[key]:
            raise ValueError(f"refusing to replace changed {path}")
        existing.add(key)

    subprocess.run([ROOT / "bin/inflight", "init", "--file", tracker], check=True)
    check_tracker(tracker)
    for key, path in files.items():
        if key in existing:
            print(f"ok {key} {path} (up to date)")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if key == "venv":
            path.mkdir(mode=0o700)
            cmd = [sys.executable, "-I", "-m", "venv"]
            if subprocess.call([*cmd, str(path)]):
                subprocess.run([*cmd, "--without-pip", str(path)], check=True)
            data["interpreter"] = lifecycle.interpreter(path)
        elif key in ("cli", "plugin"):
            path.symlink_to(files["launcher"] if key == "cli" else ROOT / "adapters/hermes/plugin")
        else:
            sources = {
                "helper": Path(lifecycle.__file__),
                "cron": ROOT / "adapters/hermes/inflight-trim.sh",
                "skill": ROOT / "skills/agent/inflight-tracker/SKILL.md",
            }
            content = launcher(files, tracker) if key == "launcher" else sources[key].read_bytes()
            with path.open("xb") as stream:
                stream.write(content)
            path.chmod(0o700 if key in ("launcher", "cron") else 0o600)
        owned[key] = lifecycle.fingerprint(path, [])
        data["paths"][key] = str(path)
        safety.write_private(manifest, json.dumps(data, indent=2) + "\n")
        print(f"created {key} {path}")
    result = subprocess.check_output([files["cli"], "path"], text=True)
    if Path(result.rstrip("\n")).absolute() != tracker:
        raise ValueError("installed command points to a different tracker")
    print(f"Installed {files['cli']}; tracker at {tracker}")
    if str(files["cli"].parent) not in os.get_exec_path():
        print(f"Add {files['cli'].parent} to PATH")
    if "plugin" in files:
        print("Enable agent-inflight in Hermes plugins.enabled and restart Hermes.")


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="install-python.sh", allow_abbrev=False)
    parser.add_argument("--hermes", action="store_true", help="link the Hermes plugin")
    parser.add_argument("--hermes-cron", action="store_true", help="also copy the legacy trim script")
    parser.add_argument("--no-skill", action="store_true", help="legacy: plugin without skill")
    parser.add_argument("--no-plugin", action="store_true", help="legacy: skill without plugin")
    args = parser.parse_args(argv)
    if (args.hermes or args.hermes_cron) and not lifecycle.hermes_home().is_dir():
        parser.error(f"no Hermes home at {lifecycle.hermes_home()}")
    tracker = paths.inflight_file().absolute()
    state = tracker.parent / "inflight-state"
    try:
        check_tracker(tracker, allow_missing=True)
        files = selected_targets(state, args)
        source = comparison_path(tracker)
        for path in (state, *files.values()):
            target = comparison_path(path)
            if source.is_relative_to(target) or target.is_relative_to(source):
                raise ValueError(f"tracker {tracker} overlaps installation path {path}")
        state.mkdir(mode=0o700, exist_ok=True, parents=True)
        with lifecycle.exclusive(state):
            install(tracker, state, files)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"install-python.sh: {exc}", file=sys.stderr)
        return 1
