# Hook protocol (version 1)

For an existing host, use its [integration](integrations.md) instead of registering a second set of handlers. Host plugins connect session events. They are separate from [status backends](extending.md) and do not synchronize files across machines.

`HOOK_PROTOCOL_VERSION = 1` (`src/agent_inflight/hook.py`). This is the main public interface. Any harness that can run a command on lifecycle events can use agent-inflight, with no Python plugin needed. How to wire a new harness, and when a backend plugin is worth writing: [extending.md](extending.md).

```text
inflight hook <event>   < one JSON object on stdin
```

## Rules every event follows

- **Exit status is always 0.** In Claude Code, exit 2 from a `PreToolUse` hook blocks the tool. Invalid lifecycle events fail open without context. A read-only `brief` request instead returns a delivery status.
- **Unknown fields are ignored.** Fields may be added in later versions without bumping the protocol version. Removing or changing a field bumps it.
- **Lifecycle stdout is context or nothing.** Only `session-start` (the brief when anything is open, or a notice when the tracker cannot be read) and `pre-tool` (on a collision) emit context. `brief` returns JSON for the adapter, not the model.
- **`args` (tool arguments) is accepted and never read, stored or logged.**
- **`session_id`** should be the actual harness session. If omitted, the CLI uses its [environment lookup](reference.md#configuration). It must match `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`, with no `..`. Invalid IDs are refused and never used as file names.

## Harness flag

`inflight hook <event> --harness <name>` records the harness name in the session state. With `claude-code`:

- Claude Code's own field names are read: `tool_name`, and `new_cwd` on `CwdChanged`.
- Text meant for the model is printed as `{"hookSpecificOutput": {"hookEventName": ..., "additionalContext": ...}}`. Claude Code passes plain stdout to the model only on `SessionStart`.
- No permission decision is ever emitted.

## Codex bridge

`inflight codex-hook` maps `SessionStart`, `PreToolUse`, `PostToolUse` and `SessionEnd` to protocol v1. It sends only the session ID, working directory and event metadata to `inflight hook EVENT --harness codex`. A fork starts a new session. The child gets 4.5 seconds on start and 1.2 seconds otherwise. Only a successful brief or warning returns `hookSpecificOutput.additionalContext`. An invalid event or failed child gives silence and exit 0.

## Prompt-time refresh

Send `{"session_id":"reader","cwd":"/work/project","source":"refresh"}` to `inflight hook brief --harness NAME` just before delivery. It reads the tracker without changing activity or running an audit. The reply is one JSON object with `status` and `context`. From 3.1, an `error` also has a `reason`.

| Reply | Meaning | Give the agent |
|---|---|---|
| `ok` | `context` is the brief. | `context`, if it differs from the last text you gave |
| `empty` | The tracker was read. It has nothing for this session. | One notice that the earlier brief no longer applies, if you gave one |
| `error`, `unreadable` | The tracker exists but cannot be read, so it may hide assigned work. `context` is a notice. | `context`, like a brief |
| `error`, `missing` | No tracker exists yet. | Nothing |
| `error`, `request` | The event was not valid JSON or had no valid session ID. | Nothing |
| `error`, `unavailable` | The launcher found no native CLI. | Nothing |
| Any other reply, a failed command or a timeout | Unknown | Nothing |

When you give nothing, keep the last text and try again at the next prompt. Compare per session, not across tabs. Forget the last text when the host compacts the conversation. A rendered reply is not proof that the host delivered it or that the owner acknowledged it.

[`tests/brief-delivery.json`](../tests/brief-delivery.json) holds these rules as a list of replies with the exact text for the agent. The CLI and the OMP, OpenCode and Hermes adapters are tested against it. To test your own adapter, run the steps in order in one session, or add a host to [`tests/brief_delivery.mjs`](../tests/brief_delivery.mjs).

## Handoff mode (native CLI)

With `INFLIGHT_MODE=handoff`, send a `session-start` event carrying the stable recipient ID and absolute checkout path. The CLI returns the [handoff view](reference.md#handoff-mode) in the usual host envelope, or emits nothing if no item qualifies. Use `brief` for a read-only refresh. Other lifecycle events do nothing. The host remains responsible for determining who is active. The events table below describes normal tracking mode.

```sh
printf '%s\n' '{"session_id":"reader","cwd":"/work/project","source":"resume"}' \
  | INFLIGHT_MODE=handoff inflight hook session-start --harness omp
```

## Events

| Event | Payload | Effect | stdout |
|---|---|---|---|
| `session-start` | `session_id, cwd, source` (`new`, `startup`, `resume`, `compact` or `clear`), optional `harness` | Clears the ended flag. Uses `cwd` to select the project without attributing any writes. `new`, `startup` and `clear` also request bounded audit catch-up for recorded repos. | Project-aware brief (6,000 bytes maximum before wrapping). No checkout means global scope. Nothing when no work is open. |
| `pre-tool` | `session_id, cwd, tool, call_id` | Heartbeat | A collision warning, once per (session, repo), when another session with a heartbeat in the last 15 min touched the same repo. A Hermes session's own subagents, its parent, and its siblings under the same root are not "another session", and neither is a Hermes session that recorded no file written in the repo (it only read there). The Hermes plugin warns only on tools that can change files (`write_file`, `patch`, `terminal`, `execute_code`). |
| `post-tool` | `session_id, cwd, tool, call_id` | Heartbeat. Records `cwd`'s repo as touched | none |
| `cwd-changed` | `session_id, cwd` | Heartbeat. Records the repo | none |
| `session-end` | `session_id, cwd, reason` | Sets `ended_at` and `end_reason`. Nothing else: harnesses give this hook about 1.5 s and crashes skip it, so the owed-work audit runs later as catch-up | none |
| `heartbeat` | `session_id` | Heartbeat | none |

The Hermes plugin gives Hermes sessions the same warning (same text, same once-per-(session, repo) rule). Hermes discards `pre_tool_call` return values, so the plugin appends the warning to the tool result in `transform_tool_result`: the call has already run, and the model reads the warning before it continues.

A "repo" is the nearest ancestor of `cwd` containing `.git`. It is found by checking the filesystem only, with no git process, so a hostile repo config can't run anything here.

## Files

| Path | Mode | Content |
|---|---|---|
| `<tracker dir>/inflight-state/` | 0700 | |
| `…/sessions/<id>.json` | 0600 | `session, started_at, heartbeat_at, ended_at, end_reason, repos{path: ts}, writes{file: ts}, warned[], harness` (`writes`: Hermes plugin only, newest 2000) |
| `<tracker dir>/inflight-archive/hooks.log` | 0600 | One JSON line per action. Only these keys are written: `ts, action, event, session, entry_id, kinds, plugin, error` |

`hooks.log` also records every `inflight add --force` that overrides the credential check (`action: secret-force`, entry id and pattern kinds only), as an audit trail.

`<tracker dir>/sessions/` is deliberately not used: under Hermes that folder holds the harness's own transcripts.

## Status from heartbeats

The `heartbeat` backend reads these files. `ended_at` set means ENDED. A heartbeat within `--active-min` (default 15) means ACTIVE. Anything else is IDLE. Native session lookup checks Hermes before heartbeat. Python backend plugins participate only in `inflight plugin sessions`.
