"""Read-only diagnostics and removal. Also runs as a standalone installed file."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Tuple


def home() -> Path:
    """Explicit homes win. Don't switch an existing standalone tracker to
    an empty ~/.hermes just because a skill installer created that directory.
    """
    if os.environ.get("INFLIGHT_HOME"):
        return Path(os.environ["INFLIGHT_HOME"]).expanduser()
    if os.environ.get("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"]).expanduser()
    user = Path.home()
    hermes = user / ".hermes"
    standalone = user / ".agent-inflight"
    if hermes.is_dir() and ((hermes / "inflight.md").exists() or not (standalone / "inflight.md").exists()):
        return hermes
    return standalone


def inflight_file() -> Path:
    if os.environ.get("INFLIGHT_FILE"):
        return Path(os.environ["INFLIGHT_FILE"]).expanduser()
    return home() / "inflight.md"


def hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or "~/.hermes").expanduser().absolute()


def targets(state: Path) -> Dict[str, Path]:
    # Never accept deletion destinations from JSON.
    bin_dir = Path(os.environ.get("INFLIGHT_BIN_DIR") or "~/.local/bin").expanduser().absolute()
    hermes = hermes_home()
    return {"venv": state / "venv", "helper": state / "lifecycle.py",
            "launcher": state / "inflight", "cli": bin_dir / "inflight",
            "plugin": hermes / "plugins/agent-inflight",
            "skill": hermes / "skills/agent/inflight-tracker/SKILL.md",
            "cron": hermes / "scripts/inflight-trim.sh"}


@contextmanager
def exclusive(state: Path) -> Iterator[None]:
    import fcntl

    fd = os.open(state, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError(f"unsafe state directory: {state}")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def interpreter(venv: Path) -> list:
    info = venv.lstat()
    python = venv / "bin/python"
    if not stat.S_ISDIR(info.st_mode) or not os.access(python, os.X_OK):
        raise ValueError(f"invalid venv: {venv}")
    config = venv / "pyvenv.cfg"
    cfg = config.lstat()
    if not stat.S_ISREG(cfg.st_mode) or cfg.st_nlink != 1:
        raise ValueError(f"invalid venv configuration: {config}")
    return [info.st_dev, info.st_ino, str(python.resolve(strict=True)), fingerprint(python, []),
            fingerprint(config, [])]


def fingerprint(path: Path, members: List[Tuple[Path, os.stat_result]]) -> str:
    """Bind content to the original location and inode. Never follow a leaf link."""
    digest = hashlib.sha256(os.fsencode(path.parent.resolve(strict=True)))

    def visit(item: Path) -> None:
        info = item.lstat()
        mode = info.st_mode
        digest.update(repr((item.name, info.st_dev, info.st_ino, mode, info.st_uid, info.st_size)).encode())
        if stat.S_ISLNK(mode):
            digest.update(os.fsencode(os.readlink(item)))
        elif stat.S_ISREG(mode):
            with item.open("rb") as stream:
                for block in iter(lambda: stream.read(65536), b""):
                    digest.update(block)
        elif stat.S_ISDIR(mode):
            for child in sorted(item.iterdir()):
                visit(child)
            digest.update(b"/")
        else:
            raise ValueError(f"unexpected file type: {item}")
        members.append((item, info))

    visit(path)
    return digest.hexdigest()


def load(manifest: Path, tracker: Path) -> dict:
    info = manifest.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
        raise ValueError(f"unsafe manifest: {manifest}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    files = targets(manifest.parent)
    if (not isinstance(data, dict) or data.get("version") != 1 or data.get("tracker") != str(tracker)
            or not isinstance(data.get("checkout"), str) or not isinstance(data.get("owned"), dict)
            or "venv" not in data["owned"] or not data["owned"].keys() <= files.keys()
            or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in data["owned"].values())
            or data.get("paths") != {k: str(files[k]) for k in data["owned"]}):
        raise ValueError(f"invalid or mismatched manifest: {manifest}")
    return data


def inspect_install(tracker: Path, doctor: bool, apply: bool) -> int:
    state = tracker.parent / "inflight-state"
    manifest = state / "install.json"
    print(f"tracker: {tracker}")
    if not doctor:
        print("Keeping tracker, archive, sessions and configuration. Remove host plugins and hooks separately first.")
    if not os.path.lexists(manifest):
        print(f"No manifest at {manifest}; nothing removed. Review any legacy install manually.")
        return int(doctor)
    with exclusive(state):
        data = load(manifest, tracker)
        print(f"manifest: {manifest}")
        healthy = True
        if doctor:
            print(f"checkout: {data['checkout']}")
            for required in (tracker, Path(data["checkout"]) / "bin/inflight-python"):
                if not required.is_file():
                    print(f"missing {required}")
                    healthy = False
            if not {"cli", "launcher", "helper", "venv"} <= data["owned"].keys():
                print("incomplete installation")
                healthy = False
        for key, path in targets(state).items():
            if key not in data["owned"]:
                continue
            members: List[Tuple[Path, os.stat_result]] = []
            try:
                if key != "venv" and not path.is_symlink() and path.is_dir():
                    raise ValueError("changed to directory")
                if doctor and key == "venv" and interpreter(path) != data.get("interpreter"):
                    raise ValueError("changed interpreter or pyvenv.cfg")
                match = fingerprint(path, members) == data["owned"][key]
            except (OSError, ValueError) as exc:
                print(f"keep {key} {path}: {exc}")
                healthy = False
                continue
            if not match:
                print(f"keep {key} {path}: changed")
                if key != "venv":  # Backend packages can legitimately change the venv.
                    healthy = False
                continue
            if apply:
                for item, before in members:
                    now = item.lstat()
                    if not os.path.samestat(before, now) or before.st_mode != now.st_mode:
                        raise ValueError(f"changed during removal: {item}")
                    if stat.S_ISDIR(now.st_mode):
                        item.rmdir()
                    elif now.st_ctime_ns != before.st_ctime_ns:
                        raise ValueError(f"changed during removal: {item}")
                    else:
                        item.unlink()
            action = "ok" if doctor else "removed" if apply else "would remove"
            print(f"{action} {key} {path}")
        if apply:
            manifest.unlink()
        if not doctor:
            print(f"{'removed' if apply else 'would remove'} manifest {manifest}")
        return int(doctor and not healthy)


def main(tracker: Path, cmd: str, argv: List[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"inflight {cmd}", allow_abbrev=False)
    if cmd == "uninstall":
        parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        current = inflight_file().absolute()
        if current != tracker:
            raise ValueError(f"tracker mismatch: installed for {tracker}, current settings select {current}")
        return inspect_install(tracker, cmd == "doctor", getattr(args, "apply", False))
    except (OSError, ValueError) as exc:
        print(f"inflight: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2], sys.argv[3:]))
