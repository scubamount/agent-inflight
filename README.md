![agent-inflight: New session. Same task.](docs/banner.png)

# agent-inflight

**Pass a task from one coding session to another.** Record what you verified, the next step and the branch. A second agent can take ownership under the same task ID. The CLI keeps the record in a local Markdown file. It runs without a server, model or network connection.

| Task `4e0028` | Owner | Revision | Next step |
|---|---|---|---|
| Tests passed on `fix/rounding` | `build-7` | 1 | Review the diff |
| After `handoff` | `review-3` | 2 | Review the diff |
| Old session tries to update revision 1 | `review-3` | 2 | Unchanged. CLI refused the write. |

[Try the interactive handoff](https://scubamount.github.io/agent-inflight/#demo) or open [docs/index.html](docs/index.html) locally. **Both sessions must use the same tracker.** The handoff does not copy code, back up chat history or sync machines.

## Install

The native plugins and reversible installer are on this **preview branch**, not `main`. On Linux or macOS with Python 3.9+, install the CLI once. Keep the checkout. The offline installer uses a private Python environment. Add `~/.local/bin` to your PATH in each host.

```sh
git clone --branch feat/native-integrations-site --single-branch https://github.com/scubamount/agent-inflight.git agent-inflight-preview
cd agent-inflight-preview
./install.sh
export PATH="$HOME/.local/bin:$PATH"
inflight doctor
inflight check
inflight path
```

The CLI works on its own. [Connect an agent](#connect-an-agent) for session hooks. Check `inflight path` and `inflight me` in each agent: expect one tracker and different session IDs. Do not install two sets of hooks for the same host.

**Already installed?** Read the [install and removal guide](docs/install.md) first. The installer refuses to replace a launcher or environment it cannot identify as its own. Older installs have no ownership manifest.

<details>
<summary>Copy a setup prompt for your agent</summary>

```text
Set up https://github.com/scubamount/agent-inflight for this agent only.
Use the feat/native-integrations-site preview branch, not main.
Inspect the checkout and existing integration first. Preserve my tracker,
settings and other plugins. Show me the install and removal steps before
making changes. Use this host's native plugin if supported. Do not duplicate
hooks. Verify inflight path, me, check and brief in a new session. Report
what loaded, what is only installed and what still needs a restart.
```

</details>

**Upgrading from 1.x:** stop all writers first. Back up the tracker and archive. Review the [legacy installation](docs/install.md#preview-and-remove) before changing any paths. Do not run old and new writers together: 1.x does not understand ownership transfers. Existing IDs and notes remain valid. An old tag starts as both creator and owner. `claim` or `update` adds the new metadata when needed.

## Hand off the review

Inside a Git checkout, check `inflight me` first. The examples set a different ID in each shell to illustrate what a connected harness normally does.

```sh
# Session A
export INFLIGHT_SESSION_ID=build-7
inflight add 'Fix invoice rounding' 'Tests passed locally' --next 'Review the diff' --evidence branch=fix/rounding --json
# Replace 4e0028 with the ID returned above.
inflight handoff 4e0028 --to review-3 --if-revision 1
```

```sh
# Session B
export INFLIGHT_SESSION_ID=review-3
inflight brief
inflight show 4e0028 --json
# Check the branch and review the diff. Only then close the task.
inflight done 4e0028
```

The original creator stays `build-7`. `review-3` owns the same work, including its notes and evidence. An old session cannot finish it after handing it off. For automation, `add --json` returns the ID and revision; pass `--if-revision N` to `update`, `handoff`, `release` or `claim` to reject stale decisions.

**No receiving session yet?** `inflight release ID` leaves work open. A later session runs `inflight claim ID`. A confirmed ended owner's work can also be claimed after checking disk. Idle does not mean abandoned: check `inflight sessions` and verify first. An active owner must hand off or release the work.

## What a session sees

- `inflight brief` shows your work first, then the current project and older unscoped entries. Linked worktrees share project context. Other projects are counted, not detailed. Outside a checkout the default is global.
- `brief --repo PATH` selects one project. `--all`, `--mine` and `--orphaned` offer other views. Use `--json` for automation. Text is limited to 6,000 bytes; use `show ID` for details that didn't fit.
- `sessions` resolves **current** owners and live status. Hooks can warn about overlapping activity. Warnings are advisory, not file locks.
- `audit` checks local Git state, including dirty files, unpushed branches and stashes. `audit --apply` records attributable work left behind. It does not push, fetch, commit or restart anything. An ambiguous finding is not a claim of ownership.
- `trim` previews stale and completed work. `trim --apply` archives completed items after a grace period. Open 2.0 work can pause but stays available until closed. `log` and `show` search the archive too.

## Measure a handoff

`inflight replay` compares four ways to deliver the same synthetic handoffs. It checks complete next steps, ownership, scope, constraints and bytes. It does not read your tracker or call a model.

The [optional learning loop](docs/handoff-learning.md) can measure where real briefs clip a next step, propose a bounded change and compare results across sessions. It is off by default. No background job, automatic adoption or extra instructions in the brief.

## Connect an agent

| Harness | Setup |
|---|---|
| Claude Code | [Claude Code plugin](adapters/claude-code/README.md) or the legacy settings adapter, not both |
| Codex CLI | [Codex plugin](adapters/codex/README.md) or [manual hooks](docs/integrations.md#codex-cli) |
| Hermes | [Native plugin](adapters/hermes/README.md). Enable it in the intended profile. |
| OMP, OpenCode | [Opt-in integrations](docs/integrations.md) |
| Other harnesses | [Instruction snippet](adapters/generic/AGENTS-snippet.md) or [hook protocol](docs/hook-protocol.md) |

For instructions without hooks, run `npx skills add . --skill inflight-tracker` from the checkout with Node.js 22.20+. Pick your project targets. Add `-g` for user scope. The skill does not install the CLI.

## Disconnect or remove

Disconnect the plugin through its host first. If you installed a separate skill, run `npx skills remove inflight-tracker` in the project (add `-g` for user scope). To remove the CLI, run `./uninstall.sh` from the checkout to **preview** the changes. Review the plan before running `./uninstall.sh --apply`. The tracker and archive stay on disk.

## Boundaries

This is a local handoff tool, not a project planner, remote sync service or access-control system. The session ID is supplied by the caller. Check the actual files, service or PR before acting on a note. Git comparisons are only as current as your last fetch.

The tracker is private plaintext that can appear in model context. Keep secrets, customer information and personnel data out. Credential checks catch common patterns, not every sensitive value. Report vulnerabilities through [SECURITY.md](SECURITY.md).

## Further reading

- [CLI, format and guarantees](docs/reference.md) · [Why this exists](docs/why.md) · [Changelog](CHANGELOG.md)
- [Backend and adapter development](docs/extending.md) · [Tests and effectiveness evaluation](CONTRIBUTING.md)
- [Apache License 2.0](LICENSE) · [Notice](NOTICE)
