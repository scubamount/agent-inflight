#!/bin/sh
set -eu
HERE="$(CDPATH= cd -P "$(dirname "$0")" && pwd)"
exec python3 -IB "$HERE/bin/inflight-python" uninstall "$@"
