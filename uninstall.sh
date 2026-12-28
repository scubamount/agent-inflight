#!/bin/sh
set -eu
if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != --apply ]; }; then
    echo 'Usage: ./uninstall.sh [--apply]' >&2
    exit 2
fi
root=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
file=${DESTDIR:-}${INFLIGHT_BIN_DIR:-${PREFIX:-$HOME/.local}/bin}/inflight
if [ -z "${DESTDIR:-}" ] && [ -L "$file" ]; then
    export INFLIGHT_BIN_DIR="${file%/inflight}"
    exec "$root/uninstall-python.sh" "$@"
fi
if [ -L "$file" ] || [ ! -f "$file" ] || ! cmp -s "$root/blood/inflight" "$file"; then
    echo "Refusing removal: $file is not a regular copy of this build. Review it manually." >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then
    echo "Would remove $file only. Disconnect hooks first, then use --apply."
else
    rm -- "$file"
fi
