# Connect a coding agent

Choose one integration per host. Start with the native [Claude Code](../adapters/claude-code/README.md), [Codex](../adapters/codex/README.md) or [Hermes](../adapters/hermes/README.md) plugin. The manual Codex setup below is an alternative, not an extra step.

[Install the native CLI](install.md#native-cli) first. Verify `inflight --version` reports Blood in the host's environment. The manual adapters below run `inflight` from PATH using the [hook protocol](hook-protocol.md). Keep the checkout intact: both TypeScript adapters use the same subprocess helper. Neither requires npm packages in the checkout. The [Hermes plugin](../adapters/hermes/README.md) uses Python to deliver the native brief.

OMP, OpenCode and Hermes send one notice when a previously nonempty brief becomes empty. Initial and repeated empty reads are silent. A timeout or error is not an empty result. A tracker that cannot be read sends a notice of its own. Use `inflight inbox` on request for other projects, not as a prompt hook.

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

By default the extension checks for changed work before a prompt. Start, switch, branch, clear and compaction reset delivery. Edit-capable tools check for collisions and record activity. Session shutdown signals an end. To disconnect, omit the extension and PATH prefix on the next launch.

### Handoffs without activity tracking

For a host with its own session inventory, launch from this checkout with the installed executable and the OMP shell wrapper:

```sh
INFLIGHT_BIN_DIR="$HOME/.local/bin" \
PATH="$PWD/adapters/omp:$HOME/.local/bin:$PATH" \
INFLIGHT_MODE=handoff omp --extension "$PWD/adapters/omp/index.ts"
```

Set both bin paths to your install directory if using a different prefix. `inflight me` in the new tab identifies the recipient. In another session, transfer a task with `inflight handoff ID --to SESSION --next 'Check the diff'`. OMP runs `inflight hook brief --harness omp` on each real prompt and injects changes only. It discards replies for a tab that switched during the read. A revive does not consume the brief. Delegated agents do not get an automatic brief. No tool or shutdown callback runs the CLI in this mode.

To bind one absolute binary path in a custom extension, import `handoffs` from `adapters/omp/index.ts` and call `handoffs(pi, absolutePath)` instead of loading the default extension. This sets handoff mode only for the hook child. Use the same binary for manual commands.

## Codex CLI

Use these steps only if you cannot use the plugin. Disconnect any plugin first to avoid duplicate handlers.

Use a Codex version supporting command hooks. Review the [native configuration](../adapters/codex/native.json) and [bridge](../blood/codex.blood) first.

1. Check that `inflight --help` lists `codex-hook` in the environment that starts Codex.
2. Merge the four event groups into `~/.codex/hooks.json`. Append handlers, don't replace an existing file. Remove any older Python bridge handlers before enabling the native ones. Enable hooks in your client and review any trust prompts.
3. Restart Codex. SessionStart returns additional context. PreToolUse and PostToolUse cover `Bash` and `apply_patch`. SessionEnd records the end if the client delivers it. An ordinary turn ending isn't session shutdown.

The CLI prefers `CODEX_SESSION_ID` when available, otherwise `CODEX_THREAD_ID`. To override a stale outer `INFLIGHT_SESSION_ID` for the duration of a nested launch, use `PATH="$HOME/agent-inflight/adapters/codex:$PATH" codex`. Remove only the example handlers to disconnect.

## OpenCode

Register the local [plugin](../adapters/opencode/index.ts) in the `plugin` list in your OpenCode configuration. Use the absolute file URL of your checkout, not a literal `$HOME` or `~`:

```json
{"plugin":["file:///absolute/path/to/agent-inflight/adapters/opencode/index.ts"]}
```

Restart OpenCode. The plugin provides both the `server` and `setup` interfaces. The former sets the shell ID via `shell.env`; the latter uses the [wrapper](../adapters/opencode/inflight) on the tool's PATH to pick up `OPENCODE_SESSION_ID` at command execution. Both read the brief when preparing model context, not when the tab opens. Each session remembers its own last brief. An idle session isn't an ended one. Delete the plugin entry and restart to disconnect.

## Limits and verification

- The wrappers call `~/.local/bin/inflight` unless you set `INFLIGHT_BIN_DIR` to the real installation directory. Never set it to an adapter directory.
- A tool's cwd identifies a checkout. Changing directories inside a shell script is not observable. Warnings are advisory and cannot undo a completed edit. Missing shutdown events leave work idle, not automatically available for takeover.
- `python3 tests/test_modern_adapters.py` exercises captured event shapes, concurrent IDs, missing launchers, failure paths and real CLI subprocesses. TypeScript callbacks need Bun or Node 22.6+. These tests do not start the upstream products. Confirm actual delivery after upgrading a host: create a harmless entry, start or resume a session, inspect its first brief, then close the test entry.
- After `make build`, run `python3 tests/e2e/prompt_hosts.py omp` or replace `omp` with `hermes`. The Hermes probe looks for `hermes-agent` under `HERMES_ROOT` (default `~/.hermes`). Set `INFLIGHT_TEST_HERMES_CHECKOUT` to use a specific checkout instead.
- For startup hooks, run `python3 tests/e2e/hook_hosts.py claude` or replace `claude` with `codex`. If Codex needs trust, run the Codex probe with `--review-hooks` in a terminal and review the command in `/hooks` first.
- Each probe uses the installed CLI, a temporary home and a local HTTP receiver. It looks for a unique next step in outgoing model context, then rejects the request before inference. It does not check the model's response.
