#!/bin/sh
# Run the macOS checks on this Mac. GitHub often has no Mac free, so it checks Linux only.
#
#   scripts/check-mac.sh            test the last commit
#   scripts/check-mac.sh --report   also show the result on GitHub for that commit
#
# Every run gets a clean copy of the commit and an empty home folder, like a new
# machine. Uncommitted edits are not tested. uv supplies the Python versions.
set -eu

case "${1:-}" in
"" | --report) ;;
*)
    echo "usage: scripts/check-mac.sh [--report]" >&2
    exit 2
    ;;
esac
if [ "$(uname -s)" != Darwin ]; then
    echo "check-mac: this needs a Mac" >&2
    exit 2
fi

repo=$(cd "$(dirname "$0")/.." && pwd)
commit=$(git -C "$repo" rev-parse HEAD)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"

# "run check-blood-3.12" runs "make check-blood" with Python 3.12.
run() {
    mkdir -p "$1/home"
    # The compiler finds the version that the project pins here.
    [ ! -d "$HOME/.blood" ] || ln -s "$HOME/.blood" "$1/home/.blood"
    git clone --quiet --no-local --no-checkout "$repo" "$1/src"
    git -C "$1/src" checkout --quiet --detach "$commit"
    uv venv --quiet --python "${1##*-}" "$1/venv"
    env -i HOME="$work/$1/home" PATH="$work/$1/venv/bin:$PATH" make -C "$1/src" "${1%-*}" PY=python
    touch "$1/passed"
}

runs="check-3.9 check-3.10 check-3.11 check-3.12 check-3.13 check-blood-3.12"
echo "Testing $commit"
for name in $runs; do
    run "$name" >"$name.log" 2>&1 &
done
wait

state=success
for name in $runs; do
    if [ -e "$name/passed" ]; then
        echo "pass  $name"
    else
        echo "FAIL  $name"
        tail -n 40 "$name.log"
        state=failure
    fi
done

if [ "${1:-}" = --report ]; then
    cd "$repo"
    gh api --silent "repos/{owner}/{repo}/statuses/$commit" -f state="$state" \
        -f context="macOS (run locally)" -f description="make check on Python 3.9 to 3.13, make check-blood"
    echo "Reported to GitHub: $state"
fi
[ "$state" = success ]
