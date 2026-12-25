# Connect a coding agent

Choose one integration per host. Start with the native [Claude Code](../adapters/claude-code/README.md), [Codex](../adapters/codex/README.md) or [Hermes](../adapters/hermes/README.md) plugin. The manual Codex setup below is an alternative, not an extra step.

Install the CLI first. The manual adapters below run `inflight` from the host's PATH and use the [hook protocol](hook-protocol.md). Keep the checkout intact: the two TypeScript adapters share a subprocess helper. Neither needs an npm install in this repository.

Start in a throwaway checkout. Run `inflight me` inside the agent's shell and compare it with the session reported by `inflight sessions` after an `add`. Check `inflight path` in both harnesses; it must be the same file for a handoff. Never set one global `INFLIGHT_SESSION_ID` for all agents.

## OMP

Load the [extension](../adapters/omp/index.ts) for one launch:

```sh
omp --extension "$HOME/agent-inflight/adapters/omp/index.ts"
```

OMP sets `PI_SESSION_ID` when each shell command starts. When running inside another harness that exports its own ID, use this command instead so the [shell wrapper](../adapters/omp/inflight) selects the inner session:

```sh
PATH="$HOME/agent-inflight/adapters/omp:$PATH" omp --extension "$HOME/agent-inflight/adapters/omp/index.ts"
```

The extension queues one brief for the next prompt after start, switch, branch, clear or compaction. Edit-capable tools check for collisions and record activity. Session shutdown signals an end. To disconnect, omit the extension and PATH prefix on the next launch.

## Codex CLI

Use these steps only if you cannot use the plugin. Disconnect any plugin first to avoid duplicate handlers.

Use a Codex version supporting command hooks. The [example configuration](../adapters/codex/hooks.json) assumes the default `~/.codex` location. Review it and the [bridge](../adapters/codex/inflight.py) first.

1. Create `~/.codex/hooks/` if necessary and link `adapters/codex/inflight.py` there as `inflight.py` using its absolute source path.
2. Merge the four event groups into `~/.codex/hooks.json`. Append handlers, don't replace an existing file. Adjust the command paths if using a custom Codex home. Enable hooks in your client and review any trust prompts.
3. Restart Codex. SessionStart returns additional context. PreToolUse and PostToolUse cover `Bash` and `apply_patch`. SessionEnd records the end if the client delivers it. An ordinary turn ending isn't session shutdown.

The CLI prefers `CODEX_SESSION_ID` when available, otherwise `CODEX_THREAD_ID`. To override a stale outer `INFLIGHT_SESSION_ID` for the duration of a nested launch, use `PATH="$HOME/agent-inflight/adapters/codex:$PATH" codex`. Remove only the example handlers and link to disconnect.

## OpenCode

Register the local [plugin](../adapters/opencode/index.ts) in the `plugin` list in your OpenCode configuration. Use the absolute file URL of your checkout, not a literal `$HOME` or `~`:

```json
{"plugin":["file:///absolute/path/to/agent-inflight/adapters/opencode/index.ts"]}
```

Restart OpenCode. The plugin provides both the `server` and `setup` interfaces. The former sets the shell ID via `shell.env`; the latter uses the [wrapper](../adapters/opencode/inflight) on the tool's PATH to pick up `OPENCODE_SESSION_ID` at command execution. Briefs and warnings are kept separately per session and delivered with model context. An idle session isn't an ended one. Delete the plugin entry and restart to disconnect.

## Limits and verification

- The wrappers call `~/.local/bin/inflight` unless you set `INFLIGHT_BIN_DIR` to the real installation directory. Never set it to an adapter directory.
- A tool's cwd identifies a checkout. Changing directories inside a shell script is not observable. Warnings are advisory and cannot undo a completed edit. Missing shutdown events leave work idle, not automatically available for takeover.
- `python3 tests/test_modern_adapters.py` exercises captured event shapes, concurrent IDs, missing launchers, failure paths and real CLI subprocesses. TypeScript callbacks need Bun or Node 22.6+. These tests do not start the upstream products. Confirm actual delivery after upgrading a host: create a harmless entry, start or resume a session, inspect its first brief, then close the test entry.
