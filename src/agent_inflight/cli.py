"""`inflight <command>` dispatcher. Stdlib only; Python >= 3.9."""
from __future__ import annotations

import sys
from typing import List, Optional

from . import __version__, paths

USAGE = f"""inflight {__version__}: shared work tracker for agent sessions

  inflight init                 create the file if missing
  inflight add "<head>" [body]  prepend a dated, session-tagged entry
  inflight claim <id> [--from OWNER]   take unowned or verified abandoned work
  inflight update <id> --state TEXT [--next TEXT] [--evidence NAME=VALUE]
  inflight handoff <id> --to SESSION   transfer ownership without replacing the id
  inflight release <id>                leave the work open and unowned
  inflight brief [--all|--mine|--repo PATH|--orphaned] [--json]
  inflight outcome ID RESULT --if-revision N   grade a delivered action (opt-in)
  inflight reflect | dream       report costs or propose a tested brief change
  inflight replay [--json|--export|--outputs ARM|--score]   compare synthetic handoffs offline
  inflight adopt ID|baseline [--trial] [--apply]   preview or apply a reviewed policy
  inflight sessions [--json] [--children]
                                who owns each entry; ACTIVE / IDLE / ENDED; progress
  inflight me                   print this session's tag
  inflight done <match> [--reopen] [--dry-run]
                                mark an entry done (trim archives it after a day)
  inflight wait <match> "<who or what>" | --clear
                                say what an entry is waiting on (shown in the brief)
  inflight show <match> [--json] one entry in full, open or archived
  inflight log [query] [-n N]   list entries, open and archived, newest first
  inflight trim [--apply]       pause stale entries; archive done + over-budget ones
  inflight check                lint (exit 1 on findings)
  inflight doctor               inspect the local installation and tracker path
  inflight uninstall [--apply]  preview removal of unchanged installed files
  inflight path                 print the resolved file path
  inflight audit [--apply] [--catch-up] [--json]
                                owed git work per session (dry run by default)
  inflight adapter install|uninstall|status claude-code [--apply]
                                Claude Code user hooks (dry run by default)
  inflight hook <event>         hook protocol v1: JSON on stdin, always exit 0
  inflight plugin list|enable|disable <name>
                                allowlist for backend plugins (entry points)

file: {{path}}
"""


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv else "help"
    if cmd in ("doctor", "uninstall"):
        from . import lifecycle
        return lifecycle.main(paths.inflight_file().absolute(), cmd, argv)
    if cmd == "hook":  # fast path: imports only what the hook needs
        from . import hook
        return hook.run(argv)
    if cmd == "plugin":
        from . import plugins
        return plugins.main(argv)
    if cmd == "audit":
        from . import audit
        return audit.main(argv)
    if cmd == "adapter":
        from . import adapter_claude
        return adapter_claude.main(argv)
    if cmd == "brief":
        from . import brief
        return brief.main(argv)
    if cmd == "replay":
        from . import replay
        return replay.main(argv)
    if cmd in ("outcome", "reflect", "dream", "adopt"):
        from . import learning
        return learning.main(cmd, argv)
    if cmd in ("show", "log"):
        from . import history
        return (history.show_main if cmd == "show" else history.log_main)(argv)
    from . import entries, sessions, trim
    if cmd in ("claim", "handoff", "release", "update"):
        return entries.work_main(cmd, argv)
    table = {
        "init": entries.init_main,
        "add": entries.add_main,
        "done": entries.done_main,
        "wait": entries.wait_main,
        "check": entries.check_main,
        "trim": trim.main,
        "sessions": sessions.main,
    }
    if cmd in table:
        return table[cmd](argv)
    if cmd == "me":
        return sessions.me_main()
    if cmd == "path":
        print(paths.inflight_file())
        return 0
    if cmd in ("--version", "version"):
        print(__version__)
        return 0
    print(USAGE.replace("{path}", str(paths.inflight_file())))
    return 0 if cmd in ("help", "-h", "--help") else 2


if __name__ == "__main__":
    raise SystemExit(main())
