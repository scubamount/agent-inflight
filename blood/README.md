# Agent Inflight in Blood

Use one Markdown tracker to carry open work between agents on the same machine. The `inflight` executable edits the tracker, reads session activity, delivers hook responses and audits local Git checkouts. It needs neither Python nor a running service. The [handoff walkthrough](../docs/index.html#blood) uses the same commands.

## Build and install

Use [Blood](https://github.com/anomalyco/blood) 0.0.30, Clang 18 or newer (Apple Clang 17 or newer), a POSIX host and SQLite with JSON support (headers and library, for example `libsqlite3-dev` on Debian). Install Git for `audit`. The observed build and timings below are on Apple silicon macOS. Linux is not measured here. From the checkout:

```sh
blood --version
make build
./bin/inflight --help
make install PREFIX="$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
inflight init
inflight doctor
```

`make` and `make build` produce `blood/inflight`. Both `./install.sh` and `make install` install only the native executable and refuse existing commands. Stage a package with `make install PREFIX=/usr/local DESTDIR="$stage"`. The installed file runs independently of the checkout. Native `doctor` checks tracker readiness, not adapter activation. See [installation and removal](../docs/install.md) before upgrading or setting up the separate Python backend plugins.

For 3.0.0, [migrate older writers](../docs/install.md#upgrading-to-300)
before sharing a tracker. `./blood/inflight --help` checks the local build;
`inflight --help` checks the command selected by the shell. Look for
`inbox`, `pending` and `--preflight` in both. A rebuild does not replace an
installed copy.

## Reproduce a handoff

This shell example uses a new temporary directory, not your usual tracker. The ID comes from the command, not a title or a timestamp. Run from `blood/` after building. The subshell restores your environment when it exits. The temporary files remain available at the printed path for inspection.

```sh
(
  set -eu
  bin="$PWD/inflight"
  sandbox=$(mktemp -d)
  cd "$sandbox"
  unset INFLIGHT_FILE
  export HOME="$sandbox" INFLIGHT_HOME="$sandbox" HERMES_ROOT="$sandbox" HERMES_HOME="$sandbox"
  export INFLIGHT_SESSION_ID=Atlas
  "$bin" init
  id=$("$bin" add 'Review release' --next 'Run the smoke test' --json | sed -n 's/.*"id":"\([a-f0-9]*\)".*/\1/p')
  "$bin" handoff "$id" --to Beacon --if-revision 1 --state 'Build complete'
  INFLIGHT_SESSION_ID=Beacon "$bin" brief --handoffs --json
  "$bin" add 'Review docs'
  "$bin" done Review || test "$?" = 2
  INFLIGHT_SESSION_ID=Beacon "$bin" show "$id" --json
)
```

One run printed `handoff OK: #8d16e1 revision 2`. The receiving brief had `creator: Atlas`, `owner: Beacon`, `mine: true` and `next_step: Run the smoke test`. With both titles present, `done Review` listed both IDs and returned `inflight: multiple entries match; use an exact ID` (exit 2). Neither entry closed. Your six hexadecimal digits will differ.

## Run a work session

Set `INFLIGHT_HOME` to the shared directory, and use a unique `INFLIGHT_SESSION_ID` per acting session. Without an override the CLI checks Codex session/thread, Hermes, Claude Code and Pi IDs. If Hermes and Claude IDs coexist, a nearer Claude process identified by `CLAUDE_PID` wins. `me` shows the selected tag. IDs start with an ASCII letter or digit, use letters, digits, `_ . : -`, have at most 128 bytes and cannot contain `..`. They coordinate writers, not authenticate them.

`path` shows the selected file. `INFLIGHT_FILE` overrides the default `inflight.md` under `INFLIGHT_HOME`, then `HERMES_HOME`, otherwise an existing tracker in `.hermes` or `.agent-inflight` under HOME. For a new tracker an existing `.hermes` takes precedence. `--file PATH` changes the tracker and its adjacent archive for one command, not the configured heartbeat directory. Set `HERMES_ROOT` separately to choose where read-only session database discovery starts.

| Goal | Commands and behavior |
|---|---|
| Create | `init` never overwrites. `add HEAD [BODY]` also initializes. With no operands, pipe a first line and optional body. Use `--session ID`, `--repo PATH`, `--next TEXT`, repeatable `--evidence name=value` and `--json`. Outside Git no checkout is inferred. Without a session the item starts unowned. |
| Save progress | `update ID --state TEXT --next TEXT --evidence pr=7` edits fields without closing. Empty values clear them. Evidence is reported, not verified. `--repo PATH` moves non-audit work. `add HEAD --supersedes ID` closes an owned, open predecessor and creates a new ID in one write. Repeat for several predecessors. |
| Transfer | `handoff ID --to SESSION` retains the creator. `release ID` leaves work open. `claim ID` takes released or confirmed-ended work; for an idle or unknown owner, verify independently and use `claim ID --from OWNER`. A live owner cannot be displaced. Claim also accepts unique words for legacy entries without IDs. |
| Avoid stale updates | Add `--if-revision N` to claim, update, release or handoff. Use `--dry-run` to preview. A no-op update does not advance revision. After a conflict, read `show ID --json` and reconsider the change. |
| Wait and close | `wait ID 'CI'`, `wait ID --clear`, `done ID`, `done ID --reopen`. These accept a unique heading substring and `--dry-run`. Owners make changes; a shell without a session can still close or annotate unowned and legacy entries. |
| Correct or confirm | `steer ID TEXT` appends a correction. Check `pending ID --json`, record receipt with `delivered ID --if-revision N` and acknowledge through sequence K with `ack ID --through K --if-revision N` using the latest revision. Add `--next STEP` to replace the recorded step or `--keep-next` if it still stands. A transfer resets both confirmations. |
| Track an external operation | `receipt ID --operation KEY --outcome unknown --ref REFERENCE` records a dispatch. Change `unknown` to `verified` only after checking the result, and decide the recorded step with `--next` or `--keep-next`. See [corrections and receipts](../docs/reference.md#corrections-and-receipts). |
| Find and resume | `brief` prioritizes owned items, then this Git project including linked worktrees, then unscoped notes. Use one of `--mine`, `--repo PATH`, `--orphaned`, `--all`; `--session ID` changes the reader only. `brief --all --json` exports every open item. Text folds detail to headlines, IDs and a recovery count within 6,000 UTF-8 bytes. |
| Find work across projects | `inbox [TERM ...] [--history] [--repo PATH] [-n N] [--json]` ranks saved work without requiring a checkout or session. Check matched passages, not just the first ID. [Scope, ranking and cache](../docs/reference.md#cross-project-inbox). |
| Check before closing | `done ID --preflight --if-revision N` reports unresolved work without writing. Exit 0 means the check ran. Plain `done` can close with a warning. |
| Inspect history | `show MATCH [--json]` searches the body too. `log [QUERY] -n 30` searches newest first; `-n 0` removes the limit. Live entries take precedence over archived copies of the same ID. |
| Resolve status | `sessions --children --json` reports owners, checkboxes, continued IDs, delegated children, activity and available resume commands. Omit `--json` for text. `--active-min N` changes the 15-minute display threshold. An ACTIVE session calls for coordination, not a second resume. |
| Check and maintain | `check` flags duplicate IDs/sections, damaged metadata, invalid dates, literal session variables, oversized files or legacy headlines, credential shapes and exposed permissions. `trim` previews. Use `trim --apply` after inspection. `--dry-run` wins over `--apply`. |
| Find Git obligations | `audit --json` previews recorded and discovered repositories. `audit --catch-up` uses recorded repositories only. `audit --apply` writes attributable findings without claiming them. See [audit rules and verification](AUDIT.md). |

`handoff` and `release` can include `--state`, `--next` and repeatable `--evidence name=value` in the same ownership revision. A rejected transfer applies none of those changes. `done`, `done --reopen`, `wait` and `wait --clear` also accept `--if-revision N`.

`brief --handoffs` puts assigned managed work first, then open items with an explicit wait, no owner or a confirmed ended owner in the current Git project. Without a project only assigned work qualifies. The JSON `handoff` field explains inclusion; a wait is not permission to claim another session's work.

`inbox` is separate from automatic briefs. With `ambiguous: true` in JSON,
compare the best matches even if you requested only one. Check `issue` on
review rows. `inbox --history` distinguishes a direct replacement
(`superseded_by`) from the live successor (`current_id`). Verify the
current owner with `show ID --json`. `pending ID --json` includes the
stored next step even when the inbox withholds it. Read all corrections
oldest first and reconcile unknown operations before retrying.

### How the tracker stays recoverable

A dated bold line in the first `## Right now` section opens an entry. Its heading stores the creator and ID. The next `inflight:` line is JSON with owner, revision, update date and optional fields. Do not hand-edit that line. A legacy entry starts at revision zero. Unfenced `status:` and `waiting on:` lines and `- [x]`, `- [ ]`, `- [~]` boxes determine lifecycle and progress on each read. A damaged record stays visible; repair it before changing its ownership.

Writers lock the adjacent `.lock`, recheck the file identity and timestamp, and publish a synced 0600 temporary file in the same directory. New files use a no-clobber link. Existing files use atomic rename. `add` retries editor conflicts up to three attempts. Other edits refuse on change. Advisory locking coordinates participating processes; an external editor can still race the final check and rename. Use a trusted local directory, not a shared writable directory or a synchronization service. The tracker and history are plain text, not encrypted. Credential detection is heuristic. `add --force` overrides a text false positive only and logs the pattern kind and ID, never the matched text.

Trim pauses after three untouched days. Only the newest open entry for each owner inherits session activity. Done work older than one day moves to a private `inflight-archive/inflight-*.md` before tracker replacement. Open managed entries stay even above budget. Legacy entries paused longer than seven days can be archived; `--paused-days 0` disables this. Old sections and duplicate live sections are archived whole. Budget eviction prefers done, paused, then active legacy work, oldest first, protecting the newest three open items. If replacement fails after archiving, inspect the tracker and rerun; history can contain a duplicate copy but the original was not deleted.

Override `--days 7`, `--stale-days 3`, `--done-grace-days 1`, `--paused-days 7`, `--max-bytes 64000`, `--max-lines 200` and `--min-entries 3` by flag or the matching `INFLIGHT_` variable in uppercase with underscores. The legacy headline budget is 5,000 bytes. `check` measures the entire file; the trim budget targets live work.

### Connect a hook client without Python

Configure the host to invoke the absolute binary path followed by `hook EVENT --harness NAME`. Send one [protocol v1](../docs/hook-protocol.md) JSON object on stdin. For example, in the same temporary environment as above, with `bin` still set:

```sh
printf '%s\n' '{"session_id":"Beacon","source":"resume"}' | "$bin" hook session-start --harness generic
printf '%s\n' '{"session_id":"Beacon"}' | "$bin" hook heartbeat
printf '%s\n' '{"session_id":"Beacon","reason":"finished"}' | "$bin" hook session-end
```

Use `session-start` with `startup`, `new`, `clear`, `resume` or `compact`. Startup, new and clear request bounded Git catch-up. For `pre-tool`, `post-tool` and `cwd-changed`, include absolute `cwd`. Post-tool and directory changes record the repository; pre-tool can warn once per checkout about another recent writer. A start alone does not attribute repository work. Resume resets the warning list; compaction retains it. End sets the reason and time. Hooks return 0, never issue a permission decision and do not inspect tool arguments. `--harness claude-code` wraps context as `hookSpecificOutput.additionalContext`. Use the host's actual session ID, not a permanent shell-wide value.

For a host that already tracks its sessions, use `INFLIGHT_MODE=handoff`. A `session-start` event then returns the focused view or silence without writing activity or scanning Git. Other lifecycle events do nothing. [Prompt-time refresh](../docs/hook-protocol.md#prompt-time-refresh) uses `hook brief` to distinguish a successful empty read from an error.

Private JSON heartbeats live under `inflight-state/sessions`. The native reader checks Hermes `state.db` and profile databases read-only before heartbeat fallback. Compression continuations inherit ownership; delegated children do not. Unknown liveness is not proof of abandonment. The executable prints available resume commands; it never launches a session itself. Host-specific in-process behavior such as Hermes history injection remains in the existing host adapter.

**Exit codes:** 0 success; 1 rejected transition, no match or failed check; 2 ambiguous selection, missing/unreadable input, undecided step or usage; 3 busy/changed tracker; 4 invalid work text or forged structure; 5 suspected credential. Hook errors fail open. See [audit](AUDIT.md) for Git-specific reporting.

## Verify and compare

From the repository root:

```sh
make check-blood
./bin/inflight-python --version
python3 blood/compare.py
python3 blood/compare.py --csv
```

`--csv` records every timed pair against the old Python reference in the test fixtures. `make check-blood` builds, lints and runs the native unit tests, CLI fixtures, Git audit and staged adapter checks. `make simulate` replays failures and checks that deliberately corrupted results are rejected. Bun or Node 22.6+ runs the TypeScript callback test; without either runtime the direct protocol and shell checks still run. `make check-python` exercises the Python integrations against the native build.

Python is needed only for these cross-process tests and the comparison against the original CLI. The tests create temporary homes and synthetic SQLite, Markdown and Git fixtures. They exercise handoff, no-op updates, stale revisions, concurrent claims and additions, malformed state, compression, hook collisions, scope, byte limits and archive recovery. The separate audit guide gives its Git checks.

One M4 Pro Mac running macOS 27.3, [measured revision](https://github.com/scubamount/agent-inflight/tree/0bc8964371e053ea3c5fa94a5bc7952c1ace118e), Python 3.12.16 and Blood 0.0.23. Wall-time medians in milliseconds include fresh-process startup and captured output:

| Work | Python CLI | Blood executable |
|---|---:|---:|
| `--version` | 50.59 | 3.74 |
| `brief --all --json`, 32 managed entries | 49.28 | 4.40 |

`compare.py` warms each command once, then alternates order for seven pairs. It checks all 32 IDs, owners, revisions and next steps, not byte-identical JSON formatting. Both implementations refused an ambiguous close (2), a non-owner release (1), a forged section (4) and a synthetic credential (5) without changing the tracker. These are small local measurements, not a throughput estimate or a claim of identical behavior across all inputs. The native parser and workflow code are Blood; `platform.c` binds POSIX file operations, process ancestry, clocks, random bytes, pattern matching and read-only system SQLite.
