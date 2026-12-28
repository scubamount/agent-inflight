#!/bin/sh
set -eu
if [ "$#" -ne 0 ]; then
    echo 'Usage: [PREFIX=directory] [DESTDIR=stage] ./install.sh' >&2
    echo 'For the Python reference and its Hermes plugin, use ./install-python.sh.' >&2
    exit 2
fi
root=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
# Staged packages must not install a Python environment in the builder's home.
if [ -n "${DESTDIR:-}" ]; then
    exec make -C "$root" install
fi
if command -v make >/dev/null && make -C "$root" build && "$root/blood/inflight" --version >/dev/null; then
    exec make -C "$root" install
fi
echo 'Native build unavailable. Installing the Python CLI instead. Keep this checkout.' >&2
export INFLIGHT_BIN_DIR="${INFLIGHT_BIN_DIR:-${PREFIX:-$HOME/.local}/bin}"
exec "$root/install-python.sh"
