#!/bin/sh
set -eu
if [ "$#" -ne 0 ]; then
    echo 'Usage: [PREFIX=directory] [DESTDIR=stage] ./install.sh' >&2
    echo 'For the Python reference and its Hermes plugin, use ./install-python.sh.' >&2
    exit 2
fi
root=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
exec make -C "$root" install
