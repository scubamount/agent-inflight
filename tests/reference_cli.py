"""Frozen Python baseline for cross-version migration and timing comparisons."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main(args):
    command, *rest = args
    if command == "brief":
        from agent_inflight import brief

        return brief.main(rest)
    if command == "--version":
        from agent_inflight import __version__

        print(__version__)
        return 0
    from agent_inflight import entries

    if command in ("release", "update"):
        return entries.work_main(command, rest)
    return {"add": entries.add_main, "done": entries.done_main}[command](rest)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
