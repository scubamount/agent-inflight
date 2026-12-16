# agent-inflight

**Keep unfinished work across coding sessions.** A commit still needs a push, a service needs a restart, or someone needs to check a deployment. Record it once. A different session can pick it up under the same ID, even in another agent harness.

## Copy this prompt into your agent to install

```text
Set up https://github.com/scubamount/agent-inflight for the coding agents
I use on this machine. Reuse an existing checkout or clone to ~/agent-inflight.
Read the README and installer first. Preserve my tracker and settings.
Run ./install.sh --no-skill --no-plugin and make ~/.local/bin available.
From the checkout, use npx skills add . --skill inflight-tracker -g
for my installed agents. Don't duplicate a skill I already manage elsewhere.
Follow “Connect an agent” for each host. Show me proposed hook or config
changes before applying them. For hosts without hooks, use the skill alone.
Verify inflight check, path, me and brief inside each available agent.
Confirm a shared tracker and distinct session IDs. Report any hosts you
couldn't verify, which hooks are enabled and what needs a restart.
```

## Install

**Skill only** (Node.js 22.20+). Pick from the [supported agents](https://github.com/vercel-labs/skills/blob/main/docs/agents.md) for this project:

```sh
npx skills add scubamount/agent-inflight --skill inflight-tracker
```

For **all user-wide targets** without a picker, use the command below. It can create directories for agents you don't use. To limit it, replace `--agent '*'` with e.g. `--agent codex claude-code opencode hermes-agent pi`.

```sh
npx skills add scubamount/agent-inflight --skill inflight-tracker -g --agent '*' -y
```

Omit `-g` for project scope, where `skills` can skip agents whose project directories don't exist. OMP can read the shared `.agents/skills` directory with its Agents provider enabled. To install a local revision, substitute the checkout path for `scubamount/agent-inflight`.

**CLI and tracker** (Python 3.9+, Linux or macOS). The skill supplies instructions, not the executable or automatic hooks. Install the CLI once per machine:

```sh
git clone https://github.com/scubamount/agent-inflight.git ~/agent-inflight
~/agent-inflight/install.sh --no-skill --no-plugin
export PATH="$HOME/.local/bin:$PATH"
inflight check
inflight path
```

Keep the checkout. The offline installer creates a private environment and a launcher in `~/.local/bin`. The CLI uses one editable Markdown file, no server, network or model API. [Connect an agent](#connect-an-agent) for automatic briefs and activity tracking. For [Hermes](adapters/hermes/README.md), omit `--no-plugin` to link the plugin; omit `--no-skill` only if you want the offline skill copy instead of `npx skills`.

**Upgrading from 1.x:** update the checkout and rerun `install.sh` in every harness sharing this tracker. Existing IDs, notes and archives stay in place. There is no database migration. An old tag starts as both creator and owner. `claim` or `update` adds the new metadata when you need it. Don't mix 1.x and 2.x writers: old clients don't understand ownership transfers.

## Hand off a release

Inside a Git checkout, check `inflight me` first. The examples set a different ID in each shell to illustrate what a connected harness normally does.

```sh
# Session A
export INFLIGHT_SESSION_ID=build-7
inflight add 'Billing retry fix' 'Tests passed locally' --next 'Push the branch' --evidence branch=fix/retry
# Use the returned ID in place of a1b2c3.
inflight handoff a1b2c3 --to review-3
```

```sh
# Session B
export INFLIGHT_SESSION_ID=review-3
inflight brief
inflight show a1b2c3 --json
# Verify the branch and the remote before acting. Record what actually happened.
inflight update a1b2c3 --state 'Pushed' --next 'Review CI' --evidence pr=42
inflight wait a1b2c3 'CI'
# After checking the result:
inflight done a1b2c3
```

The original creator stays `build-7`. `review-3` owns the same work, including its notes and evidence. An old session cannot finish it after handing it off. For automation, `add --json` returns the ID and revision; pass `--if-revision N` to `update`, `handoff`, `release` or `claim` to reject stale decisions.

**No receiving session yet?** `inflight release ID` leaves work open. A later session runs `inflight claim ID`. A confirmed ended owner's work can also be claimed after checking disk. Idle does not mean abandoned: check `inflight sessions` and verify first. An active owner must hand off or release the work.

## What a session sees

- `inflight brief` shows your work first, then the current project and older unscoped entries. Linked worktrees share project context. Other projects are counted, not detailed. Outside a checkout the default is global.
- `brief --repo PATH` selects one project. `--all`, `--mine` and `--orphaned` offer other views. Use `--json` for automation. Text is limited to 6,000 bytes; use `show ID` for details that didn't fit.
- `sessions` resolves **current** owners and live status. Hooks can warn about overlapping activity. Warnings are advisory, not file locks.
- `audit` checks local Git state, including dirty files, unpushed branches and stashes. `audit --apply` records attributable work left behind. It does not push, fetch, commit or restart anything. An ambiguous finding is not a claim of ownership.
- `trim` previews stale and completed work. `trim --apply` archives completed items after a grace period. Open 2.0 work can pause but stays available until closed. `log` and `show` search the archive too.

## Connect an agent

| Harness | Setup |
|---|---|
| Claude Code | Preview `inflight adapter install claude-code`; add `--apply` to write. [Details](adapters/claude-code/README.md) |
| Hermes | [Plugin, skill and optional cron job](adapters/hermes/README.md) |
| OMP, Codex CLI, OpenCode | [Opt-in integrations](docs/integrations.md) |
| Other harnesses | [Instruction snippet](adapters/generic/AGENTS-snippet.md) or [hook protocol](docs/hook-protocol.md) |

## Boundaries

This is a local handoff tool, not a project planner, remote sync service or access-control system. The session ID is supplied by the caller. Check the actual files, service or PR before acting on a note. Git comparisons are only as current as your last fetch.

The tracker is private plaintext that can appear in model context. Keep secrets, customer information and personnel data out. Credential checks catch common patterns, not every sensitive value. Report vulnerabilities through [SECURITY.md](SECURITY.md).

Remove configured hooks first. For an `npx skills` install, run `npx skills remove inflight-tracker` in the project (add `-g` for a user-wide install). Then run `~/agent-inflight/uninstall.sh`. The tracker is kept.

## Further reading

- [CLI, format and guarantees](docs/reference.md) · [Why this exists](docs/why.md) · [Changelog](CHANGELOG.md)
- [Backend and adapter development](docs/extending.md) · [Tests and effectiveness evaluation](CONTRIBUTING.md)
- [Apache License 2.0](LICENSE) · [Notice](NOTICE)
