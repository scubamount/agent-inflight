# Claude Code adapter

Choose **one** installation method. The native plugin and the
`settings.json` merge register the same five hooks. Uninstall the old method
before switching to avoid duplicate hooks.

## Native plugin (local marketplace)

Keep this checkout in place. The plugin supplies hooks and a handoff skill,
not the CLI. Check that `inflight --version` on the `PATH` Claude Code
inherits reports the matching Blood build. [Migrate old launchers](../../docs/install.md#upgrading-to-300)
before updating the plugin.
From the repository root, validate and install at user scope:

```bash
command -v inflight
claude plugin validate .claude-plugin/marketplace.json --strict
claude plugin validate ./plugins/claude-code --strict
claude plugin marketplace add "$PWD"
claude plugin install agent-inflight@inflight-local
```

Verify with Claude Code's plugin manager (tested with 2.1.348):

```bash
claude plugin marketplace list
claude plugin list --json
claude plugin details agent-inflight@inflight-local
```

Look for `inflight-local`, an enabled `agent-inflight@inflight-local` entry,
and an inventory of five hooks and one skill (`handoff`). Start a new Claude
Code session to use `/agent-inflight:handoff`. The hooks run
`inflight hook <event> --harness claude-code` and silently return success if
the CLI is missing or fails. The inventory verifies discovery, not execution.

To uninstall and check that both entries are gone:

```bash
claude plugin uninstall agent-inflight@inflight-local
claude plugin marketplace remove inflight-local
claude plugin list --json
claude plugin marketplace list
```

## `settings.json` merge

This alternative requires the [Python reference installation](../../docs/install.md#python-reference). For the native Blood CLI, use the marketplace plugin above.

Adds agent-inflight's hooks to your **user-level** `~/.claude/settings.json`.
It never touches project `.claude/settings.json` files or managed settings.

```bash
inflight adapter install claude-code            # dry run: prints the exact diff
inflight adapter install claude-code --apply    # backup, then merge
inflight adapter status claude-code
inflight adapter uninstall claude-code --apply  # removes only inflight's handlers
```

Each handler runs the pinned launcher (`<tracker dir>/inflight-state/inflight`)
as `"<launcher>" hook <event> --harness claude-code`. That command string is
the marker `uninstall` uses to find inflight's handlers. These adapter commands
do not manage or report the native plugin.

## Hooks in both methods

| Claude Code event | Matcher | inflight event | Mode |
|---|---|---|---|
| `SessionStart` | `startup\|resume\|clear\|compact` | `session-start` | sync, 10 s timeout |
| `PreToolUse` | `^(Edit\|Write\|NotebookEdit\|Bash)$` (anchored: matchers are unanchored regexes) | `pre-tool` | sync, 5 s timeout |
| `PostToolUse` | same | `post-tool` | `async` |
| `CwdChanged` | none (the event has no matcher support) | `cwd-changed` | `async` |
| `SessionEnd` | none | `session-end` | sync, inside the default 1.5 s budget |

- The hook command **always exits 0** and **never** returns a
  `permissionDecision`, so it can't block or approve a tool.
- On `SessionStart` (the brief, every source) and `PreToolUse` (collision warning), the
  text for the model is returned as `hookSpecificOutput.additionalContext`
  JSON. Plain stdout is delivered to the model only on `SessionStart`.
- `SessionStart` with `startup` or `clear` also runs the audit catch-up: owed
  git work of ended sessions becomes tracker entries tagged with the ended
  session. The scan targets 200 ms and rotates across repos. It normally
  runs at most once every 10 minutes, unless another session has ended.

Facts verified against code.claude.com/docs/en/hooks (Claude Code 2.1.284).

## How the `settings.json` merge works

- Existing hook groups are never changed, reordered or removed. inflight's
  groups go at the end of each event's list.
- A timestamped backup is written first:
  `settings.json.inflight-bak-<stamp>` (0600, never overwritten).
- The file's mode is kept. A new file is created 0600.
- `uninstall` leaves unrelated hooks byte-for-byte the same, provided the file
  is in the standard 2-space JSON layout. Other layouts are refused unless you
  pass `--allow-reformat`. The settings file itself is never deleted.
- Running install again changes nothing (`no change`).

## Managed settings for the `settings.json` merge

If a managed source sets `allowManagedHooksOnly`, `strictPluginOnlyCustomization`
covering hooks, or `disableAllHooks`, user hooks would never run. `install`
prints the diff, says which setting blocks it, and writes nothing (exit 3).
The fix is for IT to deploy the hooks through managed settings, or to allow
user hooks. inflight never edits managed settings and never works around
them. Until then, use `inflight add` by hand.

Sources checked: `/Library/Application Support/ClaudeCode/managed-settings.json`
(macOS) or `/etc/claude-code/managed-settings.json` (Linux), their
`managed-settings.d/*.json`, the `com.anthropic.claudecode` managed-preferences
plist (macOS), and `~/.claude/remote-settings.json`. That last path is the
server-managed cache as observed on one machine; it is not documented.

## What the hooks read and write

- **Read:** `session_id`, `cwd` (`new_cwd` on `CwdChanged`), `tool_name`, `source`,
  `reason`. `tool_input` (the tool's arguments) is never read, stored or logged.
- **Write:** `<tracker dir>/inflight-state/sessions/<id>.json` (0600): heartbeat,
  repos touched, ended time and reason, harness. Also one line per action in
  `inflight-archive/hooks.log` (0600, whitelisted keys only). The tracker
  itself is written only by catch-up.

## Latency

Measured with `scripts/bench-hooks.py`: 100 cold runs per event through the
pinned launcher, macOS arm64, Python 3.13. Budget: p95 < 100 ms.

| Event | p50 | p95 | max |
|---|---|---|---|
| `pre-tool` | 35.6 ms | 39.2 ms | 40.9 ms |
| `post-tool` | 35.9 ms | 40.8 ms | 47.5 ms |
