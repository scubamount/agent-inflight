# Hermes adapter

## Connect the native plugin

Build or install the [native CLI](../../docs/install.md#native-cli) first. Keep the checkout: the Python plugin runs inside Hermes and uses `bin/inflight` to request briefs from Blood. The launcher uses `INFLIGHT_NATIVE` if set, then the checkout's `blood/inflight` or the installed `inflight` on PATH. Set the override in the environment that starts Hermes if it needs a different executable.

Select the intended Hermes profile (`$HERMES_HOME` or `~/.hermes`), then review and enable the plugin from the checkout. The [Python installer](../../docs/install.md#python-reference) creates the plugin link; keep its separate bin directory for later checks and removal.

```sh
hermes plugins validate adapters/hermes/plugin
INFLIGHT_BIN_DIR="$HOME/.local/agent-inflight-python/bin" ./install-python.sh --hermes
hermes plugins enable agent-inflight --no-allow-tool-override
hermes plugins show agent-inflight
```

Look for `Status: enabled`. Start a fresh Hermes process for that profile. Check `inflight me`, `inflight path` and `inflight brief` there. The validator flags two optional Hermes internal imports for working-directory lookup. If those APIs disappear, project scoping may be unavailable. The plugin does not need to override built-in tools.

## What changes

- tracker file: normally `<hermes-home>/inflight.md`. Compare `inflight path`
  in each agent; if they differ, set `INFLIGHT_HOME` to the directory of
  the tracker you want to share in all of them.
- skill: optional and separate. To install instructions on trigger, run
  `npx skills add . -g --skill inflight-tracker -a hermes-agent` from the checkout.
- session tags: `HERMES_SESSION_ID` is in every Hermes terminal's
  environment, so `inflight add` tags entries automatically
- plugin: `<hermes-home>/plugins/agent-inflight` -> `adapters/hermes/plugin`
  (symlink). Hermes loads it once `plugins.enabled` lists `agent-inflight`.
  When a tool call hand-edits the tracker and writes a literal
  `[session $HERMES_SESSION_ID]`, the plugin replaces it with the session id
  the runtime passed to the hook, and appends any NEW `inflight check`
  findings to that tool's result. It only claims entries the call's own text
  contains (a concurrent session's entry is reported, not claimed). Hooks:
  `pre_tool_call` (observe only, never blocks) + `transform_tool_result`
  (the hook that can amend the tool result). In full mode the plugin also
  records touched repositories and writes, and warns about concurrent edits.
- brief: `pre_llm_call` runs `inflight hook brief --harness hermes` with
  only the session ID, session cwd and trigger. Tool inputs and history stay
  in Hermes. Before the first terminal command, the local CLI uses the directory
  Hermes sets from `terminal.cwd`. Gateway sessions never use the daemon's directory.
  The first eligible turn gets the brief. A new assignment or
  revision can arrive on any subsequent turn. Compaction restores the brief;
  after a restart, a matching brief in the latest user delivery since
  compaction prevents a duplicate. Ownership follows compression, not
  delegation. Subagents and cron jobs get no brief. `INFLIGHT_REINJECT=0`
  disables delivery. A missing tracker, invalid reply or two-second timeout
  leaves the turn unchanged and the next turn retries.
  A tracker that exists but cannot be read sends one notice.
  A successful transition from a nonempty brief to an empty one sends
  one notice. An initially empty brief or another empty read stays silent.
- **Read-only handoffs:** start Hermes with `INFLIGHT_MODE=handoff` to see
  owned work and relevant project handoffs without retagging, recording
  writes, changing collision warnings or modifying tracker state. Rendering
  a brief does not acknowledge corrections or record a delivery receipt.
- status backend: `inflight sessions` reads `<hermes-home>/state.db` and
  `profiles/*/state.db` read-only, and follows compression children

## Optional instructions for every session

The skill loads on trigger. To make the start/end steps unconditional, add
two lines to `<hermes-home>/SOUL.md` (or the profile's SOUL.md):

```markdown
- **Session start** (repo/infra work): read the injected brief (no block: run `inflight brief`); run `inflight sessions`. ACTIVE sibling on the same files = coordinate, don't mutate. Read the full file only when an entry's detail matters.
- **Session close:** use `inflight update ID --state "..." --next "..."` for existing work, `add` for new work, `handoff ID --to SESSION` to transfer it and `done ID` when resolved.
```

## Keep it trimmed

Pick one:

- **Hermes cron** (`./install-python.sh --hermes-cron` copies the job script to
  `<hermes-home>/scripts/inflight-trim.sh`), then register it once:
  `hermes cron create "0 9 * * *" --name inflight-trim --script inflight-trim.sh --no-agent --deliver local`
  Silent on success; prints the error on failure.
- **Your update script:** call `inflight trim --apply` after updating.
- **crontab:** see `adapters/generic/AGENTS-snippet.md`.

## Disconnect

Run `hermes plugins disable agent-inflight` in the same profile. Verify `Status: disabled` with `hermes plugins show agent-inflight`, then start a fresh process. This keeps the CLI for other agents. If you added instructions, a cron job or an external skill, undo those separately. When you no longer need the CLI, [preview removal](../../docs/install.md#preview-and-remove). The installer tracks the plugin link, not your profile settings.
