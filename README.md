![Agent Inflight: New session. Same task. A glass arrow passes between two brackets.](docs/banner.png)
# agent-inflight

**Open a new chat and ask “Where did we leave off?”** With the plugin enabled, Claude Code, Codex or Hermes starts each session with a brief from one local Markdown file. You don’t have to paste the previous conversation or run a command to load it.

Close Claude Code with an uncommitted file. Start Codex in the same repo. It can flag the unfinished change, but Git can’t tell it you wanted a review. Save “Review the diff” as the next step and it appears in the brief. [Hand off the review](#hand-off-the-review) to transfer ownership too.

[Connect your agent](#connect-an-agent) · [Watch a handoff](https://scubamount.github.io/agent-inflight/#demo) · [Open the local walkthrough](docs/index.html)

**What runs automatically?** The plugins provide the brief. Claude Code and Codex also check recorded repos for Git work they can attribute to a past session. The check has a time limit and skips ambiguous changes. Hermes restores the brief after context compression; its Git audit is separate. A brief never transfers ownership by itself.

Both sessions need the same local Markdown tracker. There’s no server or background process. The tracker doesn’t copy code, back up chat history or sync machines.

## Install

These instructions cover **Agent Inflight 3.0**. Coming from Python 2.1.0 or a 2.1.1 source checkout? [Stop old writers and migrate first](docs/install.md#upgrading-to-300). There is no automatic Python fallback.

On Linux or macOS, install Git, [Blood 0.0.30](https://github.com/anomalyco/blood), Clang 18+ (Apple Clang 17+), Make and SQLite development headers with JSON support. The installer builds the native CLI. Keep the checkout if you use its host integrations. Python 3.9+ with `venv` is needed only for the optional Python host tools.

For a fresh install, get the source and check the version:

```sh
git clone https://github.com/scubamount/agent-inflight.git &&
cd agent-inflight &&
cat VERSION
```

If the checkout reports 2.x, follow its own installation guide. From a 3.0 checkout:

```sh
./install.sh &&
export PATH="$HOME/.local/bin:$PATH" &&
inflight --version &&
inflight path
```

Confirm that the command points to your intended tracker before initializing it:

```sh
inflight init &&
inflight doctor &&
inflight check
```

`inflight --version` says `Blood` for a native build. `init` creates a missing tracker and leaves an existing one alone. Neither installer enables hooks or replaces an unrelated command. [Choose a separate prefix or migrate an existing install](docs/install.md) before changing your PATH.

For a disposable example, try the [native handoff walkthrough](blood/README.md#reproduce-a-handoff). For packaging, `make install DESTDIR="$stage" PREFIX=/usr/local` places the executable at `$stage/usr/local/bin/inflight`. Run `make check-blood` for the native tests, including staged adapter checks. [Native guide and comparisons](blood/README.md) · [Git audit](blood/AUDIT.md)

## Connect an agent

| Agent | Enable one integration |
|---|---|
| Claude Code | [Install the plugin](adapters/claude-code/README.md) and start a fresh session. Don’t also install the `settings.json` hooks. |
| Codex CLI | Check that `inflight --help` lists `codex-hook`. [Install the plugin](adapters/codex/README.md), review and trust its commands in `/hooks`, then start another session. The native hooks need no Python. |
| Hermes | The [in-process Python plugin](adapters/hermes/README.md) requests briefs from the native CLI. The CLI can read Hermes session databases without it. |
| OMP, OpenCode | [Opt-in integrations](docs/integrations.md) |
| Other harnesses | [Instruction snippet](adapters/generic/AGENTS-snippet.md) or [hook protocol](docs/hook-protocol.md) |

**Check the first brief.** Ask your agent to save a harmless task in inflight with a distinctive next step. Confirm the entry exists. Start a new chat in the same repo and ask, “Before using any tools, what next step did you get in your inflight brief?” Look for the step you saved without repeating it. An empty tracker can be silent.

If the task is missing, check `inflight path` and `inflight me` in each agent: expect one tracker and different session IDs. If `inflight brief` shows the task, check the plugin, hook trust and PATH. A manual read doesn’t prove the plugin ran.

**If your host tracks live sessions,** launch it with `INFLIGHT_MODE=handoff` to request handoffs without recording activity. [OMP, OpenCode](docs/integrations.md) and [Hermes](adapters/hermes/README.md) refresh at prompt time, including when work changes after the first prompt.

**Upgrading from 1.x:** stop all writers first. Back up the tracker and archive. Review the [old installation](docs/install.md#preview-and-remove) before changing any paths. Do not mix writers: 1.x does not understand ownership transfers. Existing IDs and notes remain valid. A 1.x tag starts as both creator and owner. `claim` or `update` adds the new metadata when needed.

## Hand off the review

You can also transfer a task from the CLI. Inside a Git checkout, check `inflight me` first. Here each shell sets its own ID. A connected harness normally does that for you.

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
inflight brief --mine
inflight show 4e0028 --json
inflight pending 4e0028 --json
# Check the branch, review the diff and inspect outstanding obligations.
inflight done 4e0028 --preflight --if-revision 2
# Only after resolving the findings, use the revision you verified.
inflight done 4e0028 --if-revision 2
```

The original creator stays `build-7`. `review-3` owns the same work, including its notes and evidence. An old session cannot finish it after handing it off. For automation, `add --json` returns the ID and revision; pass `--if-revision N` to `update`, `handoff`, `release` or `claim` to reject stale decisions.

**If no session can take it yet,** `inflight release ID` leaves the work open. A later session runs `inflight claim ID`. A confirmed ended owner's work can also be claimed after checking disk. Idle does not mean abandoned: check `inflight sessions` and verify first. An active owner must hand off or release the work.

### Correct a handoff

The creator can send a correction after transfer: `inflight steer ID 'Verify only. Do not publish.'`. Until the owner answers it, every view marks the recorded next step as unconfirmed. The owner reads `inflight pending ID --json`, then acknowledges the sequence they actually read and replaces the step: `inflight ack ID --through SEQUENCE --if-revision N --next 'Verify only'`. Use `--keep-next` if the recorded step still stands. A transfer starts a new acknowledgement period. A brief does not count as an acknowledgement. The [continuity rules](docs/continuity.md) list what the next session can rely on.

If a tool timed out, check the external operation before retrying. [Record a reference](docs/reference.md#corrections-and-receipts) with `--outcome unknown` until evidence confirms its result.

Before closing, run `inflight done ID --preflight --if-revision N` with the current revision. Read the findings: success means the check ran, not that the work is finished. Preflight writes nothing. A normal `done` can close with a warning.

## Find work from another project

Start with `inflight brief` for the current session. If you remember the topic but not the checkout, try:

```sh
inflight inbox
inflight inbox invoice manifest
inflight inbox --history invoice manifest --json
```

The [inbox](docs/reference.md#cross-project-inbox) searches saved work, not chats or source files. It needs no session ID and transfers nothing. Compare matching passages when the best results tie. Check `inflight show ID --json` and the live owner. For open managed work, read `inflight pending ID --json` before following a recorded next step.

## What a session sees

- `inflight brief` shows your work first, then the current project and older unscoped entries. Linked worktrees share project context. Other projects show only as a count. Outside a checkout the default is global.
- `brief --repo PATH` selects one project. `--all`, `--mine` and `--orphaned` offer other views. Use `--json` for automation. Text is limited to 6,000 bytes; use `show ID` for details that didn't fit.
- In the native CLI, `brief --handoffs` shows assigned work across projects and released, ended-owner or waiting items in this project. An idle owner alone does not qualify. Use `show ID` for the full notes.
- `sessions` resolves **current** owners and live status. Hooks can warn about overlapping activity. Warnings don’t lock files.
- `audit` checks local Git state, including dirty files, unpushed branches and stashes. `audit --apply` records attributable work left behind. It does not push, fetch, commit or restart anything. What it can’t attribute stays out of the tracker.
- `trim` previews stale and completed work. `trim --apply` archives completed items after a grace period. Open 2.0 work can pause but stays available until closed. `log` and `show` search the archive too.

## Optional skill

For instructions without hooks, run `npx skills add . --skill inflight-tracker` from the checkout with Node.js 22.20+. Pick your project targets. Add `-g` for user scope. The skill does not install the CLI.

## Disconnect or remove

Disconnect the plugin through its host first. If you installed a separate skill, run `npx skills remove inflight-tracker` in the project (add `-g` for user scope). To remove the CLI, run `./uninstall.sh` from the checkout to **preview** the changes. Review the plan before running `./uninstall.sh --apply`. The tracker and archive stay on disk.

## Python reference

The [optional Python launcher](docs/install.md#python-reference) adds host management commands for Hermes, Claude settings and backend plugins. It uses the same Blood executable for work, recovery and briefs. Run `make simulate` for deterministic handoff failures in temporary trackers, without a host or model.

## Limits

agent-inflight doesn’t plan projects, sync machines or control access. The session ID is supplied by the caller. Check the actual files, service or PR before acting on a note. Git comparisons are only as current as your last fetch.

The tracker is private plaintext that can appear in model context. Keep secrets, customer information and personnel data out. Credential checks catch common patterns and can miss a secret. Report vulnerabilities through [SECURITY.md](SECURITY.md).

## Further reading

- [CLI, format and guarantees](docs/reference.md) · [Why this exists](docs/why.md) · [Changelog](CHANGELOG.md)
- [Backend and adapter development](docs/extending.md) · [Contributing and tests](CONTRIBUTING.md)
- [Notice](NOTICE)

The code is open under the [Apache License 2.0](LICENSE).
The Scuba Labs name, signs, pictures, films and design are not part of that license.
