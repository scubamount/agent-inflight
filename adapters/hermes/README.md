# Hermes adapter

`install.sh` does the Hermes wiring when it finds a Hermes home
(`$HERMES_HOME` or `~/.hermes`):

- tracker file: normally `<hermes-home>/inflight.md`. Compare `inflight path`
  in each agent; if they differ, set `INFLIGHT_HOME` to the directory of
  the tracker you want to share in all of them.
- skill: `<hermes-home>/skills/agent/inflight-tracker` (loaded on trigger).
  If using `npx skills add . -g --skill inflight-tracker -a hermes-agent`
  from the checkout, run `./install.sh --no-skill` to link just the plugin
  alongside the CLI. A top-level `skills/inflight-tracker` installation
  takes precedence over creating the offline copy.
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

## Make the agent read it every session

The skill loads on trigger. To make the start/end steps unconditional, add
two lines to `<hermes-home>/SOUL.md` (or the profile's SOUL.md):

```markdown
- **Session start** (repo/infra work): read the `[inflight brief]` block the plugin injects (no block: run `inflight brief`); run `inflight sessions`. ACTIVE sibling on the same files = coordinate, don't mutate. Read the full file only when an entry's detail matters.
- **Session close:** use `inflight update ID --state "..." --next "..."` for existing work, `add` for new work, `handoff ID --to SESSION` to transfer it and `done ID` when resolved.
```

## Keep it trimmed

Pick one:

- **Hermes cron** (`./install.sh --hermes-cron` copies the job script to
  `<hermes-home>/scripts/inflight-trim.sh`), then register it once:
  `hermes cron create "0 9 * * *" --name inflight-trim --script inflight-trim.sh --no-agent --deliver local`
  Silent on success; prints the error on failure.
- **Your update script:** call `inflight trim --apply` after updating.
- **crontab:** see `adapters/generic/AGENTS-snippet.md`.

## Updating

`git -C <checkout> pull --ff-only && <checkout>/install.sh`. The CLI is a
symlink into the checkout, so the pull alone updates it; re-running
`install.sh` refreshes the offline skill copy. For `npx skills`, update
through the same tool instead.
