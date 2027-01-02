"""Python host integration commands; Blood owns all tracker and hook operations."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional

from . import paths


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cmd = args[0] if args else "help"
    if cmd in ("doctor", "uninstall"):
        from . import lifecycle

        return lifecycle.main(paths.inflight_file().absolute(), cmd, args[1:])
    if cmd == "plugin":
        if args[1:2] == ["sessions"]:
            from . import sessions

            return sessions.main(args[2:])
        from . import plugins

        return plugins.main(args[1:])
    if cmd == "adapter":
        from . import adapter_claude

        return adapter_claude.main(args[1:])
    if cmd in ("help", "-h", "--help"):
        print(
            "Python host commands: doctor | uninstall [--apply] | adapter | plugin\n"
            "  plugin sessions [--json] [--children]   Python backend status report only\n",
            flush=True,
        )
    launcher = Path(__file__).resolve().parents[2] / "bin/inflight"
    try:
        os.execv(launcher, [str(launcher), *(["--version"] if args == ["version"] else args)])
    except OSError as exc:
        print(f"inflight: cannot start native launcher: {exc}", file=sys.stderr)
        if args[:2] == ["hook", "brief"]:
            print('{"status":"error","reason":"unavailable","context":""}')
        return 0 if cmd in ("hook", "codex-hook") else 1


if __name__ == "__main__":
    raise SystemExit(main())
