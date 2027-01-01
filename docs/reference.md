# Reference

Start with the [native CLI guide](../blood/README.md) for the installed command.
The optional Python host launcher adds `plugin`, `adapter`, `uninstall`
and installation diagnostics. It sends tracker commands to Blood.

## Installation and removal

`./install.sh` builds the native binary without changing host settings.
A failed build does not install another runtime.
`inflight init` creates a missing tracker, `doctor` checks its privacy and
`check` inspects its contents. [Host plugins](integrations.md) connect agent
events to the tracker. Disconnect them before removal. Preview the matching
binary with `./uninstall.sh`; `--apply` removes it, not your work.

The separate [Python installer](install.md#python-reference) uses a private
manifest. Its `doctor` checks installation health and its `uninstall` helper
can preview removal even after the checkout has moved.

## Terms

| Term | Meaning |
|---|---|
| **Tracker** | The Markdown file, `inflight.md` by default. `inflight path` prints where it is. |
| **`## Right now`** | The first such section holds current work. History lookups can also read the archive. |
| **Entry** | One paragraph in `## Right now`, starting with `**YYYY-MM-DD`. See [Entry format](#entry-format). |
| **Session tag** | `[session <creator> #<work-id>]` in the heading. Ownership can change without changing either identifier. |
| **Session status** | ACTIVE, IDLE, ENDED, UNKNOWN or NO-BACKEND, resolved live by a [backend](#session-status-backends). It is never stored in the file. |
| **Entry state** | active, paused or done, stored as a `status:` line in the entry. |
| **Owed work** | Git state that isn't landed: uncommitted changes, unpushed commits, a branch without an upstream, or a stash. |
| **Brief** | Bounded view of open work, scoped by owner and project. See [`brief`](#inflight-brief---session-id). |
| **Catch-up** | `inflight audit` writing entries for owed work left by ENDED sessions. |
| **Home** | The directory that holds the tracker, `inflight-archive/` and `inflight-state/`. See `INFLIGHT_HOME`. |

## Commands

Tracker commands accept `--file <path>` to use another file. To isolate the
session state as well, set `INFLIGHT_HOME` instead.
`trim`, `audit` and `adapter` print a dry run unless you pass `--apply`.
`add`, `done` and `init` write directly.

### `inflight add "<head>" [body]`

Prepends one entry to `## Right now`:

```text
**<YYYY-MM-DD HH:MM> [session <id> #<entry-id>] — <head>.** <body>
```

- With no arguments, it reads the entry from stdin: the first line is the
  head, the rest is the body.
- The session id comes from `--session`, then `INFLIGHT_SESSION_ID`, then the
  harness's own variable. Without an id, the entry is written untagged.
- New IDs are six hex characters, checked against live and archived entries.
  `--json` prints `id`, `creator`, `owner` and `revision` (initially 1).
- `--repo PATH` selects a Git checkout. Otherwise the current checkout is
  used, or the item is unscoped outside Git. `--next TEXT` records the next
  action. `--evidence name=value` is repeatable; these are user-reported
  references, not facts verified by the tool.
- A period is added to the head if it doesn't end in punctuation.
- `--force` overrides the credential check (exit 5) only. The override is
  logged to `hooks.log` (pattern kinds and entry id only).
- `--supersedes <id>` (repeatable) marks this session's open entry `<id>`
  done in the same write, with a `superseded by #<new-id>` line. Use it when
  the state of a piece of work changes, instead of adding a second entry
  beside the first. It refuses (exit 1, nothing written) when `<id>` is not
  an open entry of this session, and (exit 4) when there is no session id.

### Ownership and updates

| Command | Result |
|---|---|
| `claim ID` | Take unowned or confirmed ended work. A session can also adopt its own legacy item. |
| `claim ID --from OWNER` | Confirm the previous ID after independently verifying that an idle or unknown owner has abandoned the work. An active owner cannot be displaced. |
| `handoff ID --to SESSION` | Transfer directly to that session, leaving the creator intact. |
| `release ID` | Leave open with no owner. |
| `update ID --state TEXT` | Record current progress in `summary`. This does not close an item. |

Use `inflight` before each command. All four require a session ID. They
operate on an exact work ID, refuse closed items and reactivate paused work.
`claim` also accepts unique words from a legacy heading that has no ID and
assigns one. `update` accepts any combination of `--state`, `--next`, `--repo`
and `--evidence name=value`. Use an empty state, next step or evidence value
to clear it. Evidence names start with a lowercase letter; letters, digits,
`_` and `-` are allowed, up to 32 characters. Audit work stays in its original
checkout.

In the native CLI, `handoff` and `release` also accept `--state`, `--next`
and repeatable `--evidence`. These fields and the owner change in a single
revision or not at all. Waiting items keep their wait. Use `update --repo`
separately to move the checkout. Native `done` and `wait`, including
`--reopen` and `--clear`, accept the same revision guard.

Use `--dry-run` for a preview. `--if-revision N` rejects a stale work revision
under the same lock as the owner check and write. Re-read `show ID --json`
after a refusal. The revision tracks explicit work changes, not hand edits,
automatic Git observations or the file as a whole. A no-op update does not
advance it. `update` retains the ID; `add --supersedes` creates a distinct
replacement and will not replace a closed item twice.

Ownership coordinates cooperating sessions; it is not authentication.
Hermes compression continues ownership, but delegation does not. A session
must own work to change it, including `done` and `wait`. A shell without a
session ID can still mark legacy or unowned entries done or waiting.

### Corrections and receipts

Read `inflight pending ID --json` before acting on open managed work. Check
`owner`, `revision`, the full recorded `next_step` and `continuity.receipts`.
`pending` lists corrections after `continuity.through`, oldest first.
Sequence numbers start at 1. `continuity.corrections` keeps the full list.
Reconcile the corrections with the recorded step before acting: the latest
correction may contradict it.

| Command | What it records |
|---|---|
| `steer ID 'Verify only'` | The creator or current owner appends a correction without replacing the next step. |
| `delivered ID --if-revision N` | The owner confirms receipt of revision N. This does not clear corrections. |
| `ack ID --through K --if-revision N` | The owner explicitly acknowledges corrections 1 through K at revision N. Use 0 for an assignment without corrections. Decide the recorded step as described below. |
| `receipt ID --operation publish --outcome unknown --ref dispatch-17` | The owner references a dispatch whose outcome is uncertain. Check it before retrying. |
| `receipt ID --operation publish --outcome verified --ref result-17` | The owner records the independent evidence they checked for that operation. Inflight does not execute or verify it. Decide the recorded step if the outcome was unknown. |

While a correction or an unknown outcome is open, the recorded step may be
wrong. Views label it `recorded step (unconfirmed)` or leave it out, and JSON
reports `next_step_confirmed` as `false`. It is `true` when nothing is open
and `null` when no step is recorded. `ack` and `receipt --outcome verified`
ask the owner to decide when they close such an open point:

- `--next STEP` replaces the recorded step. An empty step clears it.
- `--keep-next` confirms that it still stands.

Without one of these the command exits 2 and writes nothing. Items without
a recorded step need no decision. See the [continuity rules](continuity.md).

Every change advances the revision. Read it again after each write. A stale
acknowledgement cannot clear a newer correction. `delivered` and `acknowledged`
record the revision seen, or 0 if absent. Neither is inferred from rendering.
Every owner change increments `epoch` and resets delivery, acknowledgement
and `through`, even if ownership returns to the same session. A compression
continuation still owns the same work. `--supersedes` carries waits, pending
corrections and unknown outcomes to the replacement. Conflicting operation
names get distinct keys. Use a separate operation key per dispatch.

To follow a replacement, read `show ID --json` for the direct successor
(`superseded_by`). Use `inbox --history '#a1b2c3' --json` with the old ID
to find `current_id` across multiple replacements. It is null if no unique
live replacement resolves. Inspect the current item and its owner afresh.

Run `inflight done ID --preflight --if-revision N` to check the current
revision without writing. Read the report: valid requests return 0 even
when corrections or operations remain unresolved. This is advisory, not
a reservation or a completion test. After verification use
`inflight done ID --if-revision N`. Closing with unresolved work can still
proceed with a warning. Closing does not verify a receipt.

### `inflight brief [--session ID]`

In a Git checkout, the default view is your open work (including other
projects), then this project's other items, then legacy and unscoped notes.
A count replaces unrelated items. Outside Git the default is global.
A checkout and its linked worktrees share project context; unrelated clones
with the same name do not. Activity warnings remain checkout-specific.

| Option (choose one) | Scope |
|---|---|
| `--repo PATH` | Only the Git project containing PATH, including linked worktrees |
| `--mine` | Current owner or compression lineage only |
| `--handoffs` | Native: assigned work and project handoffs (see below) |
| `--orphaned` | Confirmed ended owners and explicitly unowned work, not idle, unknown or untagged legacy notes |
| `--all` | All open work, regardless of checkout |

For your own work, the detailed brief keeps the original creator and
the full next step even after someone hands the task to you.
Text fits 6,000 UTF-8 bytes. It reserves space for IDs, waits and pending
corrections, labels other projects and uses spare space for complete actions.
If even the IDs do not fit, it gives an omitted count and a recovery command.
`show ID` retrieves one entry. `--json`
returns `entries`, `omitted` and `damaged` without the text byte cap. Use
`brief --all --json` for the complete open set. Done entries stay out.
`--session ID` selects whose brief to read, not who can change the tracker.

`damaged` counts open records that cannot be read. `inflight check` names
them. Commands suggested in a brief include `--file PATH` when a shell
without your settings would open another tracker. A missing or unreadable
tracker exits 2.

### Handoff mode

`brief --handoffs` includes open entries with a work ID and valid ownership
and lifecycle data. Work assigned to this session or its compression lineage
appears first, regardless of project. Within the current Git project it also
shows waiting, released and confirmed ended-owner work. Outside Git only
assignments appear. Legacy and automatic notes need adoption to qualify.
An idle or unknown owner is not a release.

Text leaves out entry bodies. `--json` explains each selection in `handoff`:
`owned`, `blocked`, `unowned` or `ended`, in priority order. Inspect `owner`
and `waiting` before acting: another live session may own a blocked entry.
Set `INFLIGHT_MODE=handoff` for this default on unscoped native `brief` and
[session-start hooks](hook-protocol.md#handoff-mode-native-cli). An explicit
scope such as `--all` still wins. Hooks in this mode do not update activity
or end times, so consult the host's inventory before a takeover.

### Cross-project inbox

```text
inflight inbox [TERM ...] [--history] [--repo PATH] [-n N] [--json]
```

Use `brief` for routine context. `inbox` is an on-demand search across
projects, independent of the working directory and `INFLIGHT_MODE`. No
checkout or session ID is required. It never claims, delivers or acknowledges
work. `--repo PATH` restricts results to one Git project, including linked
worktrees but excluding unscoped items.

- **Browse:** open work includes paused, legacy, unscoped and other owners'
  entries. Review issues come first, then pending corrections, unknown
  outcomes, waits, blocked checkboxes, your work, unowned work, ended
  owners and other items. Within a group, active precedes paused, then
  yours comes first, then newer updates. Check `issue` on a `review` row
  before relying on its data. Unknown or idle does not mean released.
- **Search:** `inflight inbox north invoice manifest` matches whole words
  in any order, ignoring case and repetition. More distinct matches rank
  higher, then current work, then more matches in the title, project path
  labels, wait, pending corrections, unknown operation names or next step.
  Queue order breaks remaining ties. Inspect the labeled matching passage
  and partial match count. Quote `'#a1b2c3'` for an exact ID.
- **History:** `--history` adds done and archived items. The tracker wins
  over archives, then newer copies win, before filtering. A past wait is
  not a current blocker. `superseded_by` names the direct replacement and
  `current_id` the unique live replacement, if found.

Text defaults to eight rows within 6,000 UTF-8 bytes. `pending (N):` shows
the newest correction, not the entire queue. JSON defaults to all matches
without the text byte cap and returns `entries`,
`omitted` and `ambiguous`. A tie for best term coverage and strong-field
coverage in the same current/history tier sets `ambiguous` **before** queue
ordering and `-n`, even for `-n 1`. Compare the candidates rather than
assuming the first is correct. Repeat the query with `-n 0 --json` for all
matches. An empty browse succeeds; a topic with no matches exits 1. Without
a tracker or an archived match, both exit 2.

Each row separates the reason for its rank from the facts: owner and
status, revision, wait, blocked count, pending texts (oldest first),
unknown operations and any matching excerpt. `next_step` is empty for
review, historical, pending-correction or unknown-outcome rows. A targeted
search can still quote a stored step as evidence, not a recommendation.
Credential-like content is withheld. Check `show ID --json`, then
`pending ID --json` for open managed work and verify the real files and
owner before acting.

Topic searches can build a private, disposable index under `inflight-state`
for the selected tracker. Only `--history` searches adjacent archives.
The index stores fingerprints, identities and lists of matching entry numbers,
not notes, queries or live status. Fingerprints are not encryption. The
Markdown remains authoritative. If the cache is unavailable the command
warns and searches the source. A changed snapshot exits 3: retry. An
unreadable or invalid UTF-8 source exits 2. No chat history, repository
contents or hook logs are searched.

### Automatic delivery

When the hooks deliver it (see also [modern integrations](integrations.md)):

| Harness | Session start | After compaction | Resume |
|---|---|---|---|
| Hermes (plugin, `pre_llm_call`) | first eligible turn and changes | first turn after the compaction markers change | compare the latest delivered brief and revisions after compaction |
| OMP and OpenCode | first prompt and changes | fresh read | fresh read for this session |
| Claude Code and hook-protocol harnesses (`session-start`) | `startup`, `new`, `clear` | `compact` | `resume` |

OMP, OpenCode and Hermes notify once when a previously nonempty brief
successfully becomes empty. An error or timeout does not clear the last
brief. This reports a change in scope or work, not proof of completion.
A tracker that exists but cannot be read sends one notice in every harness,
because it may hide assigned work.

Hermes subagents (`platform=subagent`) and cron runs get no brief.
`INFLIGHT_REINJECT=0` turns the Hermes delivery off.

### `inflight done <match> [--reopen] [--dry-run] [--if-revision N]`

Marks one entry done by adding a `status: done <date>` line. `trim` archives
it after `INFLIGHT_DONE_GRACE_DAYS`.

- `<match>` is the entry id (`a1b2c3`), or a substring of the head that
  matches exactly one entry: a session id, a date, or words from the headline.
- `--reopen` removes the status line, so the entry is active again.
- For an advisory check without closing, see [preflight](#corrections-and-receipts).
- `--dry-run` prints the change and writes nothing.
- An entry that is no longer in `## Right now` exits 1 and names the archive
  file it was moved to.

### `inflight wait <match> "<who or what>" | --clear [--dry-run]`

Records who or what one entry is waiting on, as a `waiting on: <text>` line
(one per entry; a new one replaces the old). Every session's brief shows it
after the headline: `(waiting on vendor support)`. Nothing polls it or clears
it automatically; whoever unblocks the work runs `--clear`. `<match>` works as
for `done`. Text that could forge an entry exits 4; credential-like text
exits 5.

### `inflight show <match> [--json]`

`--json` includes `id`, `creator`, `owner`, `revision`, `updated`, `repo`,
`project`, `summary`, `next_step`, `next_step_confirmed`, `evidence`, `continuity`, `state`, `waiting`, `invalid`,
`superseded_by` (direct successor), `entry` (original text) and `where`
(tracker or archive filename).

Prints one entry in full, from the tracker or the archive, after a line
naming the file it is in (`[tracker]` or `[inflight-<stamp>.md]`).
`<match>` is an entry id, or words from the entry's head or body. When an
entry appears in several files, the newest copy is shown. Exit 1 when nothing
matches, 2 when several entries match (they are listed).

### `inflight log [query] [-n N]`

Lists entries from the tracker and the archive, newest first, one line each:
id, file, state (`active`, `paused`, `done`, `archived`), head. With a query,
only entries whose id it is or whose text contains it (case-insensitive).
`-n` caps the lines (default 30; `0` for all). Exit 1 when nothing matches.

### `inflight sessions [--json] [--children] [--active-min N]`

Lists work by current owner, including released items. The creator stays
visible in the heading. For each owner it shows:

- the status;
- the harness;
- the time of the last activity;
- the end reason, for an ENDED session;
- progress, from the entry's checkbox lines;
- drill and resume commands, when the backend provides them.

| Status | Meaning | What to do |
|---|---|---|
| ACTIVE | Last activity less than `--active-min` minutes ago (default 15). | A live session owns this work. Don't edit the same files; coordinate through the tracker. |
| IDLE | Not ended, but quiet for longer than that. | Probably abandoned. Verify on disk before you take it over. |
| ENDED | The session ended. The end reason is shown. | Orphaned. Verify on disk, then take it over. |
| UNKNOWN | No backend knows this id. | Verify and confirm the owner with `claim --from`. |
| NO-BACKEND | No backend is available. | Same as UNKNOWN. |
| UNOWNED | Released or created without an owner. | Verify and claim before starting. |

- `--children` also lists the delegated subagent sessions of each entry's
  conversation. They are read from the backend and never stored in the file.
- `--json` emits the same data, including which backend answered for each
  session.

### `inflight trim [--apply] [--dry-run]`

Keeps the brief and the file bounded. Each run takes these steps, in order:

1. **Pause.** An active entry untouched for `INFLIGHT_STALE_DAYS` gets the
   line `status: paused (stale since <date>)`. "Touched" means the later of
   the entry's head date and its session's last activity. Session activity
   counts only for the owner's newest open entry. For 2.0 work, the last
   explicit update date replaces the original head date.
2. **Archive done entries.** Done entries older than `INFLIGHT_DONE_GRACE_DAYS`
   move to the archive. So do legacy entries paused for more than
   `INFLIGHT_PAUSED_DAYS` whose session has not been active since
   (`--paused-days`; 0 turns this off). `inflight log` and `inflight show`
   still find them.
3. **Archive old sections.** Other `## ` sections move to the archive unless
   their header (or their first 400 characters) carries a date within
   `INFLIGHT_DAYS`. A second `## Right now` section is a stale copy, and it is
   archived whole.
4. **Enforce legacy budgets.** Open items with 2.0 metadata stay in the
   tracker, even when paused or over budget. While legacy headlines take more
   than 5,000 bytes, the live section is over `INFLIGHT_MAX_BYTES`, or it
   is over `INFLIGHT_MAX_LINES`, entries move to the archive in this order:
   1. done entries, oldest first;
   2. paused entries, longest-paused first;
   3. active entries, oldest first.

   The newest `INFLIGHT_MIN_ENTRIES` entries that aren't done are never
   archived for budget.

The dry run (the default) lists every pause and archive. `--apply` writes the
changes; `--dry-run` is accepted and wins over `--apply`. A second `--apply`
over its own output changes nothing. Flags override the
environment: `--days`, `--stale-days`, `--done-grace-days`, `--max-bytes`,
`--max-lines`, `--min-entries`.

### `inflight check [--max-bytes N]`

Lints the tracker and exits 1 if it finds anything. It checks for:

- a duplicate `## Right now` section;
- duplicate IDs, damaged work metadata and invalid lifecycle dates;
- open legacy headlines over 5,000 bytes;
- a file over the byte budget;
- undated bold lines above the first entry;
- unexpanded `$VAR` tags, such as `[session $HERMES_SESSION_ID]`;
- text that looks like a credential (reported by entry id, never by value);
- a tracker readable by other users.

It also prints a note when `audit.ignore_branches` or `audit.ignore_repos` is set.

### `inflight audit [--apply] [--catch-up] [--json] [--stale-min N]`

Finds owed git work and attributes it to sessions.

**Which repos.** Two sources are scanned:

- repos that hooks recorded for each session;
- the scan roots in `inflight-state/config.json` (`audit.roots`, default
  `[{"path": "~/code", "depth": 3}]`).

`--catch-up` scans only recorded repos. That is the mode `session-start` and
the Hermes cron job use.

**What counts as owed.**

| Finding | Rule |
|---|---|
| Uncommitted | `git status` shows changes. Submodules are skipped; they are audited as their own repos. |
| Unpushed | Commits on no remote-tracking ref (`rev-list <branch> --not --remotes`). A branch with no upstream is flagged `(no upstream)`. |
| Stash | Any stash entry. |
| Already on the default branch | Either every unpushed commit has a patch-id twin on the remote default branch (a rebase or cherry-pick), or the branch was squash-merged: one commit on the default branch since the merge base makes exactly the branch's net change (same paths, same resulting file contents). This is listed in its own section and is not owed. A squash edited while landing, or a branch with work added after the squash, stays unpushed. The squash search looks at no more than 500 default-branch commits. A failed or timed-out check keeps the branch unpushed. |
| Note | A branch that is ahead of a stale upstream ref, with its commits already on another remote. This is a note, not owed work. |

Without remote-tracking refs the audit reports local-only commits rather
than treating them as published. A local merge with unpublished conflict
resolution cannot be cleared by a comparison that ignored merge commits.
The automatic startup scan targets 200 ms and rotates through recorded
repos. If it times out before checking any repo, the next startup resumes
without the usual ten-minute wait. Use `inflight audit --catch-up` for an
unrestricted preview. Local filesystem operations can exceed the startup target.

**Who owns it.** Each finding goes to the session that made it, never to
whoever recorded the repo last:

| Finding | Owner |
|---|---|
| Dirty file | The latest session that recorded writing it (the Hermes plugin records the files `write_file` and `patch` write). If no session recorded it: the one session that doesn't record writes (Claude Code: `tool_input` is never read) whose start to last activity spans the file's mtime. Hermes sessions never own a file by time alone. |
| Unpushed branch | The one recorder of the repo whose start to last activity spans the branch tip's commit time. |
| Stash entry | The same, by the stash entry's time. |

No candidate, or more than one, makes the finding **unattributed**: listed in
its own section, never written to the tracker.

- A recorded write counts only if it is no older than the file's last change
  minus 120 s; a stale write proves nothing about a newer edit. Failed write
  calls are not recorded.
- "Spans" means start to last activity plus 120 s. A Hermes session that
  spans the time is a rival (it may have edited through a shell, which is
  never parsed), so the finding is unattributed, not given to Claude Code.
- Untracked files are attributed individually, even inside a new directory.
  A deleted file has no modification time and stays unattributed. A compacted
  session's original interval is used for attribution; the continuation
  determines whether the owner is still active.
- While a repo holds unattributed work, open audit entries for it stay open.

- A session that owes work in a repo and is ENDED, or idle past `--stale-min`
  (default 120 minutes, env `INFLIGHT_STALE_MIN`), gets one entry per repo,
  listing only its own findings. The entry is tagged with that session, with
  the head `audit: <repo>: owed work`, and says whether the session ended or
  since when it has been idle. Re-runs update it in place.
- Repos are compared by their canonical path: symlinks resolved and, on
  macOS, the on-disk case, so `~/Code/x` and `~/code/x` are one repo.
- When Git work is resolved, audit closes an automatic item unless there
  is a separate human obligation. A claimed or managed item remains open
  for its owner to close. Changes in Git findings preserve notes, owner,
  waiting state, hand-written checklist items and the work ID.
- Repos that an ACTIVE session recorded get no new entry. A repo that already
  has an open audit entry is re-checked on every run anyway, so the entry
  never goes on claiming work that has since been committed or pushed: the
  automated findings are cleared when gone, and trimmed to what is left
  otherwise. Work still in the repo that can no longer be pinned on the
  entry's session (another session worked there since) stays listed, marked
  `(still in the repo; maker not provable)`. Only the `- [ ]` lines change;
  the head, `waiting on:`, `(took over ...)` and notes are kept.
- Scan-root repos that no session recorded are listed as **unowned** and never
  written to the tracker.

**Safety.** No network calls are made: refs are as of the last fetch. Every
git call goes through `safe_git()` (see [Guarantees](#guarantees)).

**Optional.** `audit.ignore_branches` takes a list of globs to hide matching
branches. `audit.ignore_repos` takes a list of path globs (`~` expands;
case-insensitive on macOS) for repos that are dirty on purpose, such as a
plugin checkout carrying live patches: they are never inspected, and open
audit entries for them close. Both are off by default; `inflight check`
prints them when set, and the audit lists the ignored repos.

`--dry-run` is accepted and wins over `--apply`.

### `inflight adapter install|uninstall|status claude-code [--apply]`

Use this alternative only for a manual Claude Code installation. Do not combine it with the Claude Code plugin.

Merges the hooks into the user-level `~/.claude/settings.json` (`--settings`
selects another file). The dry run prints the exact diff. `--apply` writes a
backup first, then merges, and never changes existing hooks.
`--allow-reformat` accepts rewriting a file that isn't in the standard
2-space JSON layout. Full behavior:
[adapters/claude-code](../adapters/claude-code/README.md).

### `inflight hook <event> [--harness <name>]`

Hook protocol v1: one JSON object on stdin, and the exit status is always 0.
See [hook-protocol.md](hook-protocol.md).

### `inflight codex-hook`

The [Codex adapter](../adapters/codex/README.md) takes one host event on stdin.
It forwards only protocol metadata to `inflight hook` on PATH. Like the hook,
it returns zero on errors and never makes a permission decision.
The Python host launcher forwards `codex-hook` to the native CLI.

### `inflight plugin list|enable|disable <name>` (Python host)

Manages the allowlist for [backend plugins](extending.md#2-backend-plugin-secondary).
Nothing is imported until a plugin is enabled. Every change is logged to
`hooks.log`.

### `inflight init`, `path`, `me`, `--version`

| Command | Does |
|---|---|
| `init` | Creates the tracker from the template if it's missing. Never overwrites. |
| `path` | Prints the resolved tracker path. |
| `me` | Prints this session's `[session <id>]` tag. |
| `--version` | Prints the version. |

## Exit codes

| Code | Meaning | Commands |
|---|---|---|
| 0 | Success, or nothing to do. | all |
| 1 | `check` found problems; `done`, `wait`, `show` or `log` matched no entry; `plugin enable` named a plugin that isn't installed. | `check`, `done`, `wait`, `show`, `log`, `plugin` |
| 2 | `done`, `wait` or `show` matched more than one entry (the candidates are listed); the tracker is missing or cannot be read; `ack` or `receipt` left a recorded step undecided; the settings file is unreadable or in a non-standard layout; the command is unknown. | all except `hook` |
| 3 | Retry if another writer held the lock or changed the file. If the native CLI cannot open the lock, check write access to the tracker directory and its `.lock` file. For `adapter install`, a managed setting blocks user hooks. | `init`, `add`, `update`, `handoff`, `release`, `claim`, `done`, `wait`, `trim`, `audit`, `adapter` |
| 4 | `add` or `wait` refused text that would forge or corrupt an entry. | `add`, `wait` |
| 5 | `add` or `wait` refused text that looks like a credential. | `add`, `wait` |

The ownership commands return 1 for rejected transitions, missing IDs or
stale revisions, 2 for usage errors or ambiguity, and 3 for write conflicts.
Invalid work fields and suspected credentials return 4 and 5 respectively.
`inflight hook` always exits 0.

## Entry format

```markdown
**2026-09-30 19:10 [session S #a1b2c3] — rollout: step 2 of 3.** What is not done, the next step, the handle.
inflight: {"owner":"T","revision":2,"updated":"2026-10-01","next_step":"Check the rollout"}
status: paused (stale since 2026-10-03)
waiting on: the owner's pick between A and C
- [x] step one
- [ ] step two
- [~] push (blocked: waiting on review)
```

- **Boundaries.** An entry starts at a line beginning `**YYYY-MM-DD` and runs
  until the next such line. Bold text inside an entry (`**Note:** ...`) stays
  part of it. Bold lines before the first dated entry are not entries;
  `check` reports them.
- **Head.** Date, tag, then `— <thing>: <state>.` Keep it to one line.
- **Status line.** Optional: `status: done <date>` or
  `status: paused (stale since <date>)`. No status line means the entry is
  active. `done` and `trim` write this line.
- **Waiting line.** Optional: `waiting on: <who or what>`, written by
  `inflight wait`. The brief shows it after the headline. It is a note for
  other sessions, not a gate: nothing polls it.
- **Progress.** Checkbox lines are counted on every read and never stored:
  `- [ ]` is open, `- [x]` is done, `- [~]` is blocked. The example shows as
  `progress 1/3 (1 blocked)` in `sessions`. Head lines and fenced code blocks
  are never counted.
- **Work metadata.** The reserved `inflight:` line immediately after the
  heading is one JSON object. Leave it in place when editing prose. An
  explicit `null` owner means unowned. Legacy items have no metadata, start
  at revision 0 and use the creator as owner. Claim or update them in place.
  Upgrade all writers together: 1.x does not understand ownership changes.
- **Continuity.** The optional `inflight-flow:` JSON line follows `inflight:`
  immediately. Both commit in one locked write. Older 2.x readers can still
  find the owner, but do not track acknowledgements. Upgrade all writers
  before using corrections. `check` flags damaged records.
- **Other sections.** Any other `## ` section survives `trim` only while its
  header carries a date newer than `INFLIGHT_DAYS`.

To compare entry counts under the old blank-line rule and the current one, run
`scripts/parser-parity.py FILE...`.

## Configuration

All settings are optional and read from the environment.

| Variable | Default | Meaning |
|---|---|---|
| `INFLIGHT_HOME` | `$HERMES_HOME`; otherwise prefer an existing tracker in `~/.hermes`, then `~/.agent-inflight`. For a new tracker use `~/.hermes` if present, else `~/.agent-inflight`. | Directory for the tracker, `inflight-archive/` and `inflight-state/` |
| `INFLIGHT_FILE` | `<home>/inflight.md` | Tracker path |
| `INFLIGHT_SESSION_ID` | `CODEX_SESSION_ID` or `CODEX_THREAD_ID`, then `HERMES_SESSION_ID` or `CLAUDE_CODE_SESSION_ID` (nearest ancestor), then `PI_SESSION_ID` | Explicit override for the acting session; use a unique ID per session |
| `INFLIGHT_MAX_BYTES` | `64000` | Soft byte cap for the whole file. Sessions read the brief, not the file |
| `INFLIGHT_MAX_LINES` | `200` | Line cap for `## Right now` |
| `INFLIGHT_MIN_ENTRIES` | `3` | Newest entries always kept, whatever the budget |
| `INFLIGHT_STALE_DAYS` | `3` | Days untouched before an active entry is paused |
| `INFLIGHT_DONE_GRACE_DAYS` | `1` | Days before a done entry is archived |
| `INFLIGHT_PAUSED_DAYS` | `7` | Days paused (owner inactive) before an entry is archived; `0` = never |
| `INFLIGHT_DAYS` | `7` | Age at which dated non-`Right now` sections are archived |
| `INFLIGHT_STALE_MIN` | `120` | `audit`: minutes idle before a session's owed work is caught up |
| `INFLIGHT_REINJECT` | `1` | Hermes plugin: `0` turns off delivery of the brief |
| `INFLIGHT_BIN_DIR` | `~/.local/bin` | Installation directory and adapter wrapper target; overrides `PREFIX/bin` |
| `INFLIGHT_MODE` | unset | Native: `handoff` for focused, read-only hook delivery |

Settings that live in `inflight-state/config.json`: `audit.roots`,
`audit.ignore_branches` and `audit.ignore_repos` (see [`audit`](#inflight-audit---apply---catch-up---json---stale-min-n)).

## Session status backends

`inflight sessions` asks backends in order. The first one that knows the id
answers.

1. **Hermes** reads `state.db` read-only across profiles and follows
   context-compression children, so a tag on a compacted session resolves to
   the session that continues the work.
2. **Heartbeat** reads the state files that `inflight hook` writes. It works
   for any harness that runs the hooks.

The Python host launcher's `plugin sessions` report also queries
[enabled backend plugins](extending.md). Those plugins do not decide
ownership or generate the native brief.

Without a backend, every tagged entry is still listed with status
`NO-BACKEND`. The tags and dates alone are enough to hand work between
sessions.

## Files

| Path (under home) | Mode | Content |
|---|---|---|
| `inflight.md` | 0600 | The tracker |
| `inflight.md.lock` | 0600 | `flock` target for every CLI writer |
| `inflight-archive/` | 0700 | Trimmed text, `inflight-<stamp>.md`, plus `hooks.log`. `show` and `log` read it; `add` never reuses an id found there. |
| `inflight-archive/hooks.log` | 0600 | One JSON line per hook action, plugin change or `--force`. Only whitelisted keys are written. |
| `inflight-state/` | 0700 | Everything below |
| `inflight-state/inbox-v1-<key>.json` | 0600 | Disposable topic index per tracker |
| `inflight-state/venv/` | | Private stdlib venv |
| `inflight-state/inflight` | | Launcher pinned to that venv; hooks call this |
| `inflight-state/sessions/<id>.json` | 0600 | Per-session hook state: heartbeat, repos touched, files written (Hermes), end time and reason, harness |
| `inflight-state/config.json` | 0600 | `audit.*` settings and the plugin allowlist |
| `inflight-state/last-catch-up` | 0600 | Startup scan time (zero for immediate retry) and resume position |

Only the Python installation creates the venv and links `inflight` to the launcher. Native installs copy one executable.

## Guarantees

A bug that breaks one of these is in scope for [SECURITY.md](../SECURITY.md).

- **Nothing is deleted.** Trimmed text goes to
  `inflight-archive/inflight-<stamp>.md`.
- **Open 2.0 work stays available.** Age can pause it but only closed
  items are archived. Legacy entries follow the older `trim` rules above.
- **Idempotent.** `trim --apply` over its own output writes nothing and
  creates no archive.
- **Race-safe writes.** Every writer (`add`, `done`, `trim`, `audit`, the
  Hermes plugin) holds an `flock` on `inflight.md.lock` and writes
  atomically. A plain editor save takes no lock. When an editor save races
  `add`, `add` retries; `done` and `trim` refuse with exit 3.
- **Private files.** Tracker and archive files are `0600`, and the archive
  directory is `0700`. `check` flags a tracker that others can read.
- **No forged entries.** `add` refuses (exit 4) a head that contains a
  newline or a session or entry tag. It also refuses a body line that starts
  a dated entry or a `## ` section. So one call can't write an entry tagged
  as another session.
- **No secrets.** `add` refuses (exit 5) text matching common credential
  shapes: API keys, GitHub, Slack and AWS tokens, private-key blocks, JWTs,
  and URLs with passwords. It names only the kind of match, never the value.
  `--force` accepts a false positive. `check` reports matching entries by id.
- **Hooks fail open.** `inflight hook` always exits 0 and never returns a
  permission decision. Tool arguments are never read, stored or logged.
- **Read-only session lookups.** `state.db` is opened with `mode=ro`.
- **Plugins are opt-in.** A backend plugin is never imported until it's on
  the allowlist.
- **Audit can't run repo code.** Every git call goes through `safe_git()`:
  - only read-only subcommands, with a 5 s timeout;
  - `core.fsmonitor=false` and `core.hooksPath=/dev/null`;
  - every filter driver the repo defines (in `.git/config` or through
    `include.path`) blanked on the command line, because a repo-local clean
    filter runs even during a plain `git status`.

  `status` never recurses into submodules (`--ignore-submodules=all`): git
  would run there with the submodule's own config, which these flags don't
  reach. Submodules are audited as their own repos.

  A hostile-repo fixture (fsmonitor, clean and process filters,
  `include.path`, hooks, a submodule with its own filter) proves that no
  marker file is written. A control arm proves that plain git would write
  them.
- **Catch-up never claims work.** Audit entries carry the dead session's tag.
  Taking one over (`inflight claim ID`) is always an explicit act.
