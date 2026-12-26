#!/usr/bin/env bash
# Run against a built CLI. All Git objects, refs, state and logs live in the fixture.
set -euo pipefail
if [[ ${1:-} != --isolated ]]; then
    exec env -i PATH="$PATH" TMPDIR="${TMPDIR:-/tmp}" bash "$0" --isolated "${1:-./inflight}"
fi
bin=$2
scratch=$(mktemp -d "${TMPDIR%/}/inflight-audit.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
root=$(cd "$scratch" && pwd -P)
export HOME="$root" INFLIGHT_HOME="$root" HERMES_ROOT="$root" GIT_CONFIG_NOSYSTEM=1
repo="$root/code/owned"
state="$root/inflight-state"
tracker="$root/inflight.md"
mkdir -p "$state/sessions" "$repo" "$root/code/group/other" "$root/code/group/deeper/skip"
printf '## Right now\n\n' > "$tracker"
cp "$tracker" "$root/original"
printf '{"audit":{"roots":[{"path":"~/code","depth":2}]}}\n' > "$state/config.json"
init() { git -C "$1" -c init.defaultBranch=main init -q --template=; }
init "$repo"
init "$root/code/group/other"
init "$root/code/group/deeper/skip"
printf x > "$root/code/group/other/unowned"
printf x > "$root/code/group/deeper/skip/deep"
g() { git -C "$repo" -c core.hooksPath=/dev/null -c core.fsmonitor=false "$@"; }
now=$(date +%s)
# Write synthetic object graphs without using a configured Git identity or hooks.
object() {
    local tree=$1 parent=${2:-} msg=${3:-fixture}
    {
        printf 'tree %s\n' "$tree"
        if [[ -n $parent ]]; then printf 'parent %s\n' "$parent"; fi
        printf 'author fixture <> %s +0000\ncommitter fixture <> %s +0000\n\n%s\n' "$now" "$now" "$msg"
    } | g hash-object -t commit -w --stdin
}
for name in tracked included managed; do printf 'a\n' > "$repo/$name"; done
g add -- tracked included managed
base=$(object "$(g write-tree)")
g update-ref refs/heads/main "$base"
g update-ref refs/remotes/origin/main "$base"
printf 'step 1\n' > "$repo/topic"
g add -- topic
one=$(object "$(g write-tree)" "$base" first)
printf 'step 2\n' > "$repo/topic"
g add -- topic
two=$(object "$(g write-tree)" "$one" second)
squash=$(object "$(g write-tree)" "$base" combined)
g update-ref refs/heads/topic "$two"
g update-ref refs/remotes/origin/main "$squash"
g update-ref refs/heads/main "$squash"
g update-ref --create-reflog refs/stash "$one"
# A gitlink whose inner repository has its own filter must not be inspected by outer status.
mkdir "$repo/sub"
init "$repo/sub"
printf 'a\n' > "$repo/sub/inner"
git -C "$repo/sub" add -- inner
inner_tree=$(git -C "$repo/sub" write-tree)
inner=$(printf 'tree %s\nauthor fixture <> %s +0000\ncommitter fixture <> %s +0000\n\nnested\n' "$inner_tree" "$now" "$now" | git -C "$repo/sub" hash-object -t commit -w --stdin)
git -C "$repo/sub" update-ref refs/heads/main "$inner"
g update-index --add --cacheinfo "160000,$inner,sub"
outer=$(object "$(g write-tree)" "$squash" gitlink)
g update-ref refs/heads/main "$outer"
g update-ref refs/remotes/origin/main "$outer"
cat > "$root/mark" <<'SH'
#!/bin/sh
printf invoked >> "$HOME/unexpected"
cat
SH
chmod +x "$root/mark"
mkdir -p "$repo/.git/hooks"
cp "$root/mark" "$repo/.git/hooks/post-index-change"
printf 'inner filter=nested\n' > "$repo/sub/.gitattributes"
git -C "$repo/sub" config filter.nested.clean "$root/mark"
printf 'b\n' > "$repo/sub/inner"
printf '[filter "included"]\n clean = "%s/mark"\n' "$root" > "$root/include.cfg"
printf 'tracked filter=local diff=local\nincluded filter=included\nmanaged filter=process\n' > "$repo/.gitattributes"
g config core.fsmonitor "$root/mark"
g config filter.local.clean "$root/mark"
g config filter.local.required true
g config filter.process.process "$root/mark"
g config diff.local.textconv "$root/mark"
g config include.path "$root/include.cfg"
for name in tracked included managed; do printf 'b\n' > "$repo/$name"; done
record() {
    printf '{"session":"%s","started_at":1,"heartbeat_at":%s,"ended_at":%s,"repos":{"%s":%s},"writes":%s}\n' \
        "$1" "$now" "$2" "$repo" "$now" "$3" > "$state/sessions/$1.json"
}
record first "$now" '{}'
run() {
    GIT_DIR="$root/code/group/other/.git" GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.fsmonitor GIT_CONFIG_VALUE_0="$root/mark" \
        "$bin" audit --json "$@" > "$root/report"
    if [[ -e $root/unexpected ]]; then echo 'unexpected Git helper invocation' >&2; exit 1; fi
    grep -Fq '"errors": []' "$root/report" || { cat "$root/report" >&2; exit 1; }
}
expect() { grep -Fq -- "$1" "${2:-$root/report}" || { cat "${2:-$root/report}" >&2; echo "missing $1" >&2; exit 1; }; }
reject() { if grep -Fq -- "$1" "${2:-$root/report}"; then echo "unexpected $1" >&2; exit 1; fi; }
run --apply --dry-run
cmp "$tracker" "$root/original"
expect '"written": null'
expect '"branch": "topic"'
expect '"commits": "2"'
expect '1 stash entry'
expect '/group/other'
reject '/deeper/skip'
run --apply --catch-up
expect '"added": 1'
expect '[session first #' "$tracker"
expect 'uncommitted: 3 modified, 1 untracked' "$tracker"
reject '/group/other'
reject 'on topic' "$tracker"
cp "$tracker" "$root/once"
run --apply
expect '"unchanged": 1'
cmp "$tracker" "$root/once"
record rival "$now" '{}'
record first "$now" "{\"$repo/tracked\":$now}"
run --apply
expect 'uncommitted: 1 modified' "$tracker"
expect 'uncommitted: 2 modified, 1 untracked (still in the repo; maker not provable)' "$tracker"
reject '[session rival #' "$tracker"
record rival null '{}'
printf '\nwaiting on: review\n- [ ] verify hand-written work\n' >> "$tracker"
run --apply
expect '"catch_up": []'
expect 'waiting on: review' "$tracker"
printf '{"audit":{"ignore_repos":["~/code/owned/"],"roots":[]}}\n' > "$state/config.json"
run --apply
expect '"updated": 1'
expect 'verify hand-written work' "$tracker"
reject 'status: done' "$tracker"
reject 'uncommitted:' "$tracker"
cp "$root/once" "$tracker"
run --apply
expect '"done": 1'
expect 'status: done' "$tracker"
# A published branch is not proof that another branch was pushed. Keep local-only
# work visible, redact the branch, then check explicit branch filtering.
local_repo="$root/local"
mkdir "$local_repo"
init "$local_repo"
token="ghp_$(printf 'x%.0s' {1..24})"
tree=$(git -C "$local_repo" write-tree)
tip=$(printf 'tree %s\nauthor fixture <> %s +0000\ncommitter fixture <> %s +0000\n\nlocal\n' "$tree" "$now" "$now" | git -C "$local_repo" hash-object -t commit -w --stdin)
git -C "$local_repo" update-ref "refs/heads/$token" "$tip"
printf '{"session":"local","started_at":1,"heartbeat_at":%s,"ended_at":%s,"repos":{"%s":1}}\n' "$now" "$now" "$local_repo" > "$state/sessions/local.json"
run --apply
expect '1 local-only commit(s) on [redacted: GitHub token] (no upstream) (no remote-tracking refs)' "$tracker"
reject "$token"
reject "$token" "$tracker"
printf '{"audit":{"ignore_repos":["~/code/owned"],"ignore_branches":["ghp_*"],"roots":[]}}\n' > "$state/config.json"
run --apply
expect '"done": 1'
# Session startup has a single deadline. A repository stuck in config must
# neither change the tracker later nor starve the next repository on retry.
mkdir "$root/a-blocked" "$root/z-later"
init "$root/a-blocked"
init "$root/z-later"
mv "$root/a-blocked/.git/config" "$root/blocked-config"
mkfifo "$root/a-blocked/.git/config"
printf dirty > "$root/z-later/file"
mv "$state/sessions" "$root/saved-sessions"
mkdir "$state/sessions"
printf '{"session":"stopped","started_at":1,"heartbeat_at":%s,"ended_at":%s,"repos":{"%s/a-blocked":1,"%s/z-later":1}}\n' "$now" "$now" "$root" "$root" > "$state/sessions/stopped.json"
cp "$root/original" "$tracker"
start() { printf '{"session_id":"fresh","source":"startup"}\n' | "$bin" hook session-start > "$root/brief"; }
start
cmp "$tracker" "$root/original"
expect ' 1' "$state/last-catch-up"
printf '0 1\n' > "$state/last-catch-up"
start
expect 'repo: ' "$tracker"
expect '/z-later' "$tracker"
reject '/a-blocked' "$tracker"
cp "$tracker" "$root/before-rate-limit"
printf another > "$root/z-later/next"
start
cmp "$root/before-rate-limit" "$tracker"
printf 'audit CLI: safe Git, squash, stash, attribution, recheck, apply and startup rotation passed\n'
