#!/bin/sh
set -eu
HERE="$(CDPATH= cd -P "$(dirname "$0")" && pwd)"
exec python3 -IB -c '
import sys
if sys.version_info < (3, 9):
    sys.exit("python3 >= 3.9 required")
sys.path.insert(0, sys.argv[1])
from agent_inflight.installer import main
sys.exit(main(sys.argv[2:]))
' "$HERE/src" "$@"
