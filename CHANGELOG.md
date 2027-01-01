# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org/), except where an entry says that scripts need a change.

## 3.1.0

- Acknowledging a correction no longer brings back the step it replaced.
  `ack`, and `receipt` when it settles an unknown outcome, now ask the owner:
  `--next STEP` replaces the recorded step and `--keep-next` keeps it.
  **Scripts that use these commands on an item with a recorded step need one
  of the two.** Without it the command exits 2 and writes nothing.
- `show`, `pending`, `sessions` and `brief` report `next_step_confirmed` in
  JSON. Every text view marks a step in doubt or leaves it out.
- A missing or unreadable tracker is no longer reported as no work. Commands
  exit 2 and name the file. Connected agents get one notice when the tracker
  cannot be read, and a brief counts damaged records.
- Commands suggested in a brief open the tracker that the brief came from.
- An `error` reply from `hook brief` gives its `reason`. One
  [delivery table](tests/brief-delivery.json) tests the CLI and the OMP,
  OpenCode and Hermes adapters. You can use it for your own adapter.
- The [continuity rules](docs/continuity.md) list what the next session can
  rely on, with the tests for each rule.

3.0.0 and 3.1.0 can share a tracker. Update the CLI, adapters and skills
together.

## 3.0.0

The previous published release, 2.1.0, used Python.

- Blood now runs all tracker commands, including those from the Python host
  launcher. [Upgrade the CLI and its adapters together](docs/install.md).
  The installer reports a failed native build instead of switching runtimes.
- `inflight inbox` ranks open work across projects without a checkout or
  session ID. Search by topic for matching passages, or add `--history` for
  closed and archived work. A tie is reported even with `-n 1`.
- `steer` records a correction after transfer. `pending`, `delivered` and
  `ack` distinguish what a session received from what it acknowledged.
  `receipt` links a dispatch or verification record without running the action.
- OMP, OpenCode and Hermes refresh context at the next prompt. Briefs
  prioritize outstanding waits and corrections, label cross-project work
  and use remaining space for complete next steps. After a nonempty brief,
  a successful empty refresh clears the old context with one notice.
- Replacing work with `add --supersedes` keeps unresolved waits, corrections
  and operations whose outcome is unknown. `show ID --json` identifies the
  direct replacement; `inbox --history` can trace it to current work.
- `done ID --preflight --if-revision N` reports unresolved work without
  closing it. A normal close can still proceed with a warning.
- If the startup Git scan times out before checking any repository, the
  next startup resumes without waiting ten minutes.

## 2.1.1

Source changes, not a published release.

- The installer builds the faster Blood CLI when it can and falls back to
  Python. Both run the Codex hooks and the README handoff.
- The native brief keeps the creator and the full next step. Use
  `brief --handoffs` to see assignments and work ready to pick up.
- If the native CLI cannot open the tracker lock, it now tells you to check
  write access instead of asking you to retry.
- Before updating a Python install, [remove the old launcher](docs/install.md#native-cli).
  Your tracker stays in place. Reinstall the Codex plugin and review its new hooks.

## 2.1.0

- Connect Claude Code and Codex with a native plugin. Each one brings the
  hooks and a handoff skill, and installs from the marketplace file in the
  checkout. The plugins call the CLI, so install that first. Use a plugin or
  the manual hooks for one agent, not both.
- `./install.sh` now sets up the command and the tracker only. Connect Hermes
  with `./install.sh --hermes`. The older options still work.
- `inflight doctor` checks the installation and shows which tracker is used.
- `inflight uninstall` previews what it would remove. Add `--apply` to remove
  it. The installer keeps a list of the files it created, and only those that
  are still unchanged go. The tracker, archive, sessions and settings stay.
  Both commands work without the checkout.
- The installer stops at files it did not create and leaves them in place.
- New guides for [installing, updating and removing](docs/install.md) and for
  [Codex](adapters/codex/README.md). The
  [handoff page](https://scubamount.github.io/agent-inflight/) replays a task
  that moves from one session to the next.
- Updating from 2.0: update the checkout in place. The tracker format is the
  same. A 2.0 install needs [one reinstall](docs/install.md#update-from-20)
  before `doctor` and `uninstall` can manage it.

## 2.0.0

- Keep one work ID across updates, claims, handoffs and releases. The
  original creator remains visible. Record a next step and evidence, or
  reject a stale update by revision. Open 2.0 items remain claimable even
  when paused or over the old tracker budget.
- Briefs prioritize the current owner and project. Choose `--repo`, `--mine`,
  `--orphaned` or `--all`. Use JSON for the full selected set. Text stays
  within 6,000 bytes even when the list of IDs alone is too long.
- Add opt-in integrations for OMP, Codex CLI and OpenCode.
- Install `inflight-tracker` across agents with `npx skills add`. The
  offline installer leaves a separately installed Hermes skill in place.
- Audit preserves notes, explicit ownership and ambiguous findings. It
  recognizes local-only commits, distinguishes unpublished merge resolutions
  and attributes new files individually. Startup scans rotate through repos.
- Hermes checks the first edit after a read and keeps pre-compaction work
  attributable. A continuation can update its own work; a subagent cannot.
- Upgrade all writers together. Existing 1.x entries are read in place;
  [ownership rules](docs/reference.md#ownership-and-updates) now apply to
  session edits. Use `claim` instead of a hand-written takeover note.

## 1.6.1

### Fixed

- Old entries from a long-lived session now go stale. `trim` counted the
  owner session's last activity as a touch on EVERY one of its entries, so a
  session that logs a new entry per milestone kept all of them active for as
  long as it ran: on the audited machine one 5-day session held 25 open
  entries, none ever paused, and the brief carried them all. Activity now
  vouches for the session's newest open entry (by date) only; the older ones
  age on their own head date and pause after `--stale-days`.

## 1.6.0

### Fixed

- The brief no longer leaves out open entries. When the one-line list did
  not fit, the tail was cut to `(N more; ...)`: on the audited machine 11 of
  38 open entries were not in any session's brief. Now the owner with the
  most open entries folds first, to its newest headline plus
  `also open (N): #id ...`, and as a last resort entries are named by id.
  Every open entry is named in every brief, still within 6,000 bytes.
- Audit entries no longer go stale while their repo is in use. A repo with
  an ACTIVE recorder used to be skipped, so its open audit entry kept
  claiming work that had been committed or pushed (one listed 16 stashes
  when 1 was left). Open entries are now re-checked on every run: closed when
  their work is gone, trimmed when part of it is. Work that can no longer be
  pinned on the entry's session stays listed and marked; hand-added lines
  are kept. The re-check never adds an entry for a repo in use.
- Collision warnings: no warning about a Hermes session that wrote no file
  in the repo (it only read there), and the Hermes plugin warns only on tools
  that can change files. Replaying the 126 warnings in this machine's
  state.db through the new rules leaves 4.


## 1.5.0

Fixes from a usage audit of one machine (5 days, 17 sessions).

### Fixed

- `inflight audit` no longer reports squash-merged branches as unpushed
  work. A branch counts as already on the default branch when one commit
  there, since the merge base, makes exactly the branch's net change. On the
  audited machine every catch-up finding for one repo (9 branches) was a
  squash-merged PR.
- Collision warnings skip a Hermes session's own family (its subagents, its
  parent, siblings under the same root). 76% of the warnings on the audited
  machine (84 of 111) were a session being warned about its own subagents.

### Added

- `inflight add --supersedes <id>`: closes this session's open entry `<id>`
  in the same write, with a `superseded by` line. One session had 16 open
  entries, 13 of them earlier states of the same work, which pushed the
  brief over its budget.
- `inflight trim` archives entries paused longer than `INFLIGHT_PAUSED_DAYS`
  (default 7, `--paused-days`, 0 = never) whose session has not been active
  since. Before, paused entries were archived only under budget pressure.


## 1.4.0

### Added

- `audit.ignore_repos` in `config.json`: path globs for repos that are dirty
  on purpose (a plugin checkout carrying live patches). They are never
  inspected, open audit entries for them close, and `inflight check` and the
  audit list them. `--json` gains `ignored`.

### Removed

- `inflight sessions --me`: use `inflight me`.

## 1.3.0

### Changed

- `inflight audit` attributes each finding to the session that made it, not
  to whichever session recorded the repo last. A dirty file goes to the
  session that recorded writing it (the Hermes plugin now records the files
  `write_file` and `patch` write), else to the one Claude Code session whose
  active hours span the file's mtime. An unpushed branch or stash entry goes
  to the one recorder whose active hours span its time. Anything else is
  **unattributed**: listed, never written. Catch-up entries list only their
  session's own work, one per (session, repo).
- An entry closes when its session owes nothing in the repo any more, not
  only when the repo is clean. While the repo holds unattributed work, its
  open entries stay open.
- `--json`: `pending` lists repos not inspected because every recorder is
  idle under the stale limit (they were in `waiting` before).
- The "older local branches" section is gone: a branch no session made is
  unattributed.
- `--json`: new `unattributed`; `local_branches` removed.

## 1.2.3

### Fixed

- `inflight trim --dry-run` is accepted (it was rejected as an unknown
  argument). The dry run stays the default, and `--dry-run` wins over
  `--apply`, as in `audit`.
- Docs: the Hermes delivery table and adapter README now say a restart gets
  no new brief when the history already holds one (true since 1.2.1).

### Changed (no change in output)

- The 15-minute active window has one source, `state.ACTIVE_MIN`. Session
  status, the brief, `audit` and the collision warning all read it.
- Entry-id parsing (`core.normalize_id`) and the plain-text head
  (`Entry.label`) each have one implementation instead of two and six.
- Removed an unused constant. AGENTS.md lists every module.
- Tests: raw `git` calls in the audit tests close stdin, as `safe_git`
  does. A test run with an open stdin pipe (a pipeline, some agent shells)
  hung on the hostile fixture's filters and left orphaned processes.

## 1.2.2

### Fixed

- Compaction markers and briefs inside tool results no longer count. A grep
  or log read that printed `[CONTEXT COMPACTION` (common in sessions that
  debug Hermes itself) made the plugin think a compaction had happened after
  the last brief, so 1.2.1 still re-sent the brief after a restart.

## 1.2.1

Fixes found by watching a long-running Hermes session through a day of
update cycles.

### Fixed

- **One repo, two spellings.** On macOS `~/Code/x` and `~/code/x` are the
  same directory, but repos were recorded as written, so two sessions in one
  repo were not warned about each other and `audit` wrote two entries for
  it. Repos are now recorded and compared by canonical path (symlinks
  resolved, on-disk case). Entries written under the old spelling are matched
  by their `repo:` line; when a newer session owns the repo, the older entry
  is marked done.
- **Brief re-sent after every restart.** A Hermes restart forgot which
  sessions had their brief, so each restart sent the whole brief again,
  labelled `compaction`. The plugin now checks the history: a brief after the
  last compaction marker means the session still has it. Otherwise it is
  sent, labelled `resume`.
- **"After this session ended" on sessions that hadn't.** Audit entries now
  say `session ended <time>` or `session idle since <time>`.
- **Old local branches counted as owed work.** A branch with no upstream
  whose last commit predates the owning session is listed on its own line,
  not as an open checkbox.


## 1.2.0

Read the history back, and say what an entry is waiting on.

`trim` never deletes, but nothing read the archive: `inflight done` on an
archived id answered "no entry matches", as if the entry never existed. On
the author's machine the archive held 25 files and 88 entries that no command
could reach.

### Added

- `inflight show <id|words>` prints one entry in full, open or archived, and
  names the file it is in. The newest copy wins when an entry was archived
  more than once.
- `inflight log [query] [-n N]` lists the tracker and the archive as one
  history, newest first, and searches it.
- `inflight wait <id> "<who or what>"` writes an optional `waiting on:` line.
  Every session's brief shows it after the headline; `--clear` removes it.
  It is a note, not a gate: nothing polls it.

### Changed

- `done` and `wait` on an entry that has been archived say which archive
  file holds it.
- `add` never gives a new entry an id that an archived entry already has.


## 1.1.0

Sessions get a brief instead of the whole tracker.

Before, every session read the whole tracker at start, and the file kept
outgrowing its 24 KB budget: the tracker was over budget 28 times in one day
of real use. Now each session gets the **brief**: its own open entries in full,
then one line per other open entry, at most 6 KB. With 22 open entries, this
cut the start-of-session read from 24 KB to 3.6 KB.

### Added

- `inflight brief` prints the brief for this session.
- The Hermes plugin injects the brief on a session's first turn. It already
  re-injected after a compaction or resume, and those deliveries now carry
  the brief too. Subagents and cron runs get none.
- Hook protocol `session-start` prints the brief for every source
  (`startup`, `new`, `clear`, `compact`, `resume`), and prints nothing when
  no entry is open. Claude Code receives it as `additionalContext`.
- `inflight check` reports when the headlines of open entries go over the
  brief's 5,000-byte budget.

### Changed

- `inflight trim` keeps all open entries' headlines inside the brief's
  budget, so a session that owns nothing still sees every entry.
- The file budget is now a soft cap: `INFLIGHT_MAX_BYTES` defaults to 64,000
  (was 24,000) and `INFLIGHT_MAX_LINES` to 200 (was 80).
- The re-inject block is replaced by the brief. Its header changed from
  `[inflight: your open entries, re-read after …]` to `[inflight brief: …]`.
- The skill, the instruction snippet, the Hermes SOUL.md lines and the
  template tell agents to read the brief and open the full file only when an
  entry's detail matters.

## 1.0.1

Documentation only. The README is now a landing page, with the full detail
moved to `docs/reference.md`. Adds `AGENTS.md` for coding agents that
contribute to the repo. The instruction snippet and template close entries
with `inflight done`.

## 1.0.0

First public release.
