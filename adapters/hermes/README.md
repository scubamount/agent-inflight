# Hermes adapter

## Connect the native plugin

The Blood CLI reads Hermes session data but does not install hooks. This in-process plugin uses the [Python reference](../../docs/install.md#python-reference). Give its launcher a separate directory if the native CLI is already on PATH. Keep that directory setting for later Python installation checks and removal. Select the intended Hermes profile (`$HERMES_HOME` or `~/.hermes`), then review and enable the plugin from the checkout:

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
  (the only hook whose return reaches the model). No tool calls, no
  subprocesses; any error leaves the result unchanged.
  Also `pre_llm_call`: on a session's first turn, the first turn after a
  context compaction (hermes-lcm in-place summaries or the built-in
  compressor), and the first turn the process sees of a resumed or restarted
  session (skipped when its history already holds a brief since the last
  compaction), it injects the
  brief into the user turn: current ownership follows compression, not
  delegation. When session cwd is known, other work is scoped to the
  project and unscoped notes. Subagents and cron runs get
  nothing. `INFLIGHT_REINJECT=0` turns it off.
- status backend: `inflight sessions` reads `<hermes-home>/state.db` and
  `profiles/*/state.db` read-only, and follows compression children

## Optional instructions for every session

The skill loads on trigger. To make the start/end steps unconditional, add
two lines to `<hermes-home>/SOUL.md` (or the profile's SOUL.md):

```markdown
- **Session start** (repo/infra work): read the `[inflight brief]` block the plugin injects (no block: run `inflight brief`); run `inflight sessions`. ACTIVE sibling on the same files = coordinate, don't mutate. Read the full file only when an entry's detail matters.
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
