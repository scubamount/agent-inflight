#!/bin/sh
set -eu
if [ "$#" -ne 0 ]; then
    echo 'Usage: [PREFIX=directory] [DESTDIR=stage] ./install.sh' >&2
    echo 'For Python host integrations, use ./install-python.sh after building Blood.' >&2
    exit 2
fi
root=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
exec make -C "$root" install
