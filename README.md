![Agent Inflight. New session. Same task.](docs/banner.png)

# agent-inflight

**Open a new chat and ask “Where did we leave off?”** Once you enable the plugin, Claude Code, Codex or Hermes automatically gets a brief on open work when a session starts. You don’t need to paste the previous conversation or run a command to load it.

For example, you close Claude Code with a new file still uncommitted. Start Codex in the same repo. Even without a handoff note, its startup check can flag the unfinished Git work. Ask Codex to inspect the change. If the previous agent also saved “Review the diff,” the next session gets that step in its brief.

[Connect your agent](#connect-an-agent) · [Watch a handoff](https://scubamount.github.io/agent-inflight/#demo) · [Open the local walkthrough](docs/index.html)

**What runs automatically?** The plugins provide the brief. Claude Code and Codex also check recorded repos for Git work they can attribute to a past session. The check has a time limit and skips ambiguous changes. Hermes restores the brief after context compression; its Git audit is separate. Ask your agent to save decisions and next steps that Git can’t infer. A brief never transfers ownership by itself.

Both sessions need the same local Markdown tracker. There’s no server or background process. The tracker doesn’t copy code, back up chat history or sync machines.

## Install

For automatic pickup, install the CLI once and enable [one plugin per agent](#connect-an-agent). The CLI alone is manual. Use the **preview branch**, not `main`. You need Git and Python 3.9+ on Linux or macOS. Keep the checkout and add `~/.local/bin` to each agent’s PATH.

<details>
<summary>Prefer to ask your agent? Copy this setup prompt.</summary>

```text
Set up https://github.com/scubamount/agent-inflight for this agent only.
Use the feat/native-integrations-site preview branch, not main.
Inspect the checkout and existing integration first. Preserve my tracker,
settings and other plugins. Show me the install and removal steps before
making changes. Use this host's native plugin if supported. Do not duplicate
hooks. Tell me what to enable or trust and how to test the next session.
```

</details>

```sh
git clone --branch feat/native-integrations-site --single-branch https://github.com/scubamount/agent-inflight.git agent-inflight-preview
cd agent-inflight-preview
./install.sh
export PATH="$HOME/.local/bin:$PATH"
inflight doctor
inflight check
inflight path
```

## Connect an agent

| Agent | Enable one integration |
|---|---|
| Claude Code | [Install the plugin](adapters/claude-code/README.md) and start a fresh session. Don’t also install the legacy hooks. |
| Codex CLI | [Install the plugin](adapters/codex/README.md), review and trust its commands in `/hooks`, then start another session. |
| Hermes | [Enable the plugin](adapters/hermes/README.md) in the intended profile and start a fresh process. |
| OMP, OpenCode | [Opt-in integrations](docs/integrations.md) |
| Other harnesses | [Instruction snippet](adapters/generic/AGENTS-snippet.md) or [hook protocol](docs/hook-protocol.md) |

**Check the first brief.** Ask your agent to save a harmless task in inflight with a distinctive next step. Confirm the entry exists. Start a new chat in the same repo and ask, “Before using any tools, what next step did you get in your inflight brief?” Look for the step you saved without repeating it. An empty tracker can be silent.

If the task is missing, check `inflight path` and `inflight me` in each agent: expect one tracker and different session IDs. If `inflight brief` shows the task, check the plugin, hook trust and PATH. A manual read doesn’t prove the plugin ran.

**Already installed?** Read the [install and removal guide](docs/install.md) first. The installer refuses to replace a launcher or environment it cannot identify as its own. Older installs have no ownership manifest.

**Upgrading from 1.x:** stop all writers first. Back up the tracker and archive. Review the [legacy installation](docs/install.md#preview-and-remove) before changing any paths. Do not run old and new writers together: 1.x does not understand ownership transfers. Existing IDs and notes remain valid. An old tag starts as both creator and owner. `claim` or `update` adds the new metadata when needed.

## Hand off the review

This optional CLI example shows how an explicit transfer works. Inside a Git checkout, check `inflight me` first. The examples set a different ID in each shell to illustrate what a connected harness normally does.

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

## Optional skill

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
