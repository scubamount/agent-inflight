# Codex local plugin

When [upgrading to 3.0.0](../../docs/install.md#upgrading-to-300), update the cached plugin as well as the CLI. Review and trust the current hooks after reinstalling.

Install the [CLI](../../README.md#install) first. In the shell that launches Codex, check that `inflight --version` reports Blood and `inflight --help` lists `codex-hook`. The plugin supplies a handoff skill and hooks, not the CLI. Use one hook source: if you already installed the standalone adapter, disable its entries in `/hooks` before trusting the plugin. Matching hooks from different sources can run twice.

## Install and verify

Run these commands from the checkout root. Keep the checkout for future installs.

```sh
codex plugin marketplace add "$PWD"
codex plugin marketplace list
codex plugin add agent-inflight@inflight-local --json
codex plugin list --marketplace inflight-local --json
```

Look for `installed: true` and `enabled: true`. Start a fresh Codex session, open `/hooks`, and review and trust the four commands from `agent-inflight@inflight-local`. Installation alone does not grant trust. Start another session to get the startup brief. Ask Codex to use `agent-inflight:inflight-handoff` to check ownership or transfer unfinished work. Run `inflight me` in the agent shell to verify session detection.

- `SessionStart` records the session and can inject a brief. `SessionEnd` records the end when delivered.
- `PreToolUse` warns about concurrent work and `PostToolUse` records the working repository for `Bash` and `apply_patch`. These are advisory, not permission decisions. The adapter does not forward tool arguments or results to `inflight`.
- Codex runs a cached [plugin](../../plugins/codex), not files in the checkout. It uses the [native commands](native.json) on your PATH and does not write `~/.codex/hooks.json`. Reinstall after local changes and review changed hooks again. The Python [bridge](inflight.py) and [configuration](hooks.json) remain available for comparison.

## Remove

Run outside the checkout so repo-local marketplace discovery does not mask removal. This leaves the CLI and tracker intact.

```sh
codex plugin remove agent-inflight@inflight-local
codex plugin list --marketplace inflight-local --json
codex plugin marketplace remove inflight-local
codex plugin marketplace list
```

## Verification and limits

The original Python plugin was tested on macOS with `codex-cli 0.178.0`, temporary `HOME`, `CODEX_HOME` and `INFLIGHT_HOME`, and no credentials. The commands above installed and removed the plugin and marketplace. `codex app-server --stdio` reported the namespaced skill via `skills/list` and all four hooks via `hooks/list`.

From the checkout, `make build && python3 tests/test_codex_plugin.py` exercises all four packaged commands with fixture events and the real CLI without requiring Codex. `python3 blood/compare_codex.py` compares the two bridges against the same native tracker. Add `--times` for seven alternating pairs. These checks do not test interactive trust, a model turn or the desktop client. For a live check, review hooks in `/hooks` and compare the new thread's `inflight me` output with `inflight sessions`.

See OpenAI's [plugin packaging](https://developers.openai.com/plugins/build/plugins) and [hook trust and events](https://learn.chatgpt.com/docs/hooks). This marketplace is for local use, not public directory submission.
