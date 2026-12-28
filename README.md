![Agent Inflight. New session. Same task.](docs/banner.png)

# agent-inflight

**Open a new chat and ask “Where did we leave off?”** Once you enable the plugin, Claude Code, Codex or Hermes automatically gets a brief on open work when a session starts. You don’t need to paste the previous conversation or run a command to load it.

For example, you close Claude Code with a new file still uncommitted. Start Codex in the same repo. Even without a handoff note, its startup check can flag the unfinished Git work. Ask Codex to inspect the change. If the previous agent also saved “Review the diff,” the next session gets that step in its brief.

[Connect your agent](#connect-an-agent) · [Watch a handoff](https://scubamount.github.io/agent-inflight/#demo) · [Open the local walkthrough](docs/index.html)

**What runs automatically?** The plugins provide the brief. Claude Code and Codex also check recorded repos for Git work they can attribute to a past session. The check has a time limit and skips ambiguous changes. Hermes restores the brief after context compression; its Git audit is separate. Ask your agent to save decisions and next steps that Git can’t infer. A brief never transfers ownership by itself.

Both sessions need the same local Markdown tracker. There’s no server or background process. The tracker doesn’t copy code, back up chat history or sync machines.

## Install

The default `inflight` command is a native Blood executable. Build with [Blood 0.0.23](https://github.com/anomalyco/blood), Clang 16+, Make and SQLite development headers with JSON support. Git is needed for audits. The CLI itself does not need Python, a plugin or a running service.

```sh
git clone https://github.com/scubamount/agent-inflight.git
cd agent-inflight
make
./bin/inflight --version
make install PREFIX="$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
inflight path
inflight init
inflight doctor
inflight check
```

`./install.sh` is the same native install with the default `~/.local` prefix. Neither installer changes a tracker, host settings or hooks. `init` creates a missing tracker and leaves an existing one alone. Installation refuses to replace an existing command, including a Python launcher. [Choose a separate prefix or migrate an existing install](docs/install.md) before changing your PATH.

For a disposable example, try the [native handoff walkthrough](blood/README.md#reproduce-a-handoff). For packaging, `make install DESTDIR="$stage" PREFIX=/usr/local` places the executable at `$stage/usr/local/bin/inflight`. Run `make check-blood` for the native tests, including staged adapter checks. [Native guide and comparisons](blood/README.md) · [Git audit](blood/AUDIT.md)

## Connect an agent

| Agent | Enable one integration |
|---|---|
| Claude Code | [Install the plugin](adapters/claude-code/README.md) and start a fresh session. Don’t also install the `settings.json` hooks. |
| Codex CLI | [Install the plugin](adapters/codex/README.md), review and trust its commands in `/hooks`, then start another session. |
| Hermes | The [in-process plugin](adapters/hermes/README.md) uses the separate Python distribution. The native CLI can read Hermes session databases without it. |
| OMP, OpenCode | [Opt-in integrations](docs/integrations.md) |
| Other harnesses | [Instruction snippet](adapters/generic/AGENTS-snippet.md) or [hook protocol](docs/hook-protocol.md) |

**Check the first brief.** Ask your agent to save a harmless task in inflight with a distinctive next step. Confirm the entry exists. Start a new chat in the same repo and ask, “Before using any tools, what next step did you get in your inflight brief?” Look for the step you saved without repeating it. An empty tracker can be silent.

If the task is missing, check `inflight path` and `inflight me` in each agent: expect one tracker and different session IDs. If `inflight brief` shows the task, check the plugin, hook trust and PATH. A manual read doesn’t prove the plugin ran.

**If your host tracks live sessions,** launch it with `INFLIGHT_MODE=handoff` to request only handoffs instead of recording activity. [OMP](docs/integrations.md#omp) reads the tracker on the first real prompt, so a transfer made while the tab was idle can still reach the recipient.

**Upgrading from 1.x:** stop all writers first. Back up the tracker and archive. Review the [1.x installation](docs/install.md#preview-and-remove) before changing any paths. Do not run 1.x and 2.x writers together: 1.x does not understand ownership transfers. Existing IDs and notes remain valid. A 1.x tag starts as both creator and owner. `claim` or `update` adds the new metadata when needed.

## Hand off the review

You can also transfer a task from the CLI. Inside a Git checkout, check `inflight me` first. Here each shell sets its own ID. A connected harness normally does that for you.

```sh
# Session A
export INFLIGHT_SESSION_ID=build-7
inflight add 'Fix invoice rounding' 'Tests passed locally' --next 'Review the diff' --evidence branch=fix/rounding --json
# Replace 4e0028 with the ID returned above.
inflight handoff 4e0028 --to review-3 --state 'Tests passed' --next 'Review the diff' --if-revision 1
```

```sh
# Session B
export INFLIGHT_SESSION_ID=review-3
inflight brief --handoffs
inflight show 4e0028 --json
# Check the branch and review the diff. Only then close the task.
inflight done 4e0028
```

The original creator stays `build-7`. `review-3` owns the same work, including its notes and evidence. An old session cannot finish it after handing it off. For automation, `add --json` returns the ID and revision; pass `--if-revision N` to `update`, `handoff`, `release` or `claim` to reject stale decisions.

**If no session can take it yet,** `inflight release ID` leaves the work open. A later session runs `inflight claim ID`. A confirmed ended owner's work can also be claimed after checking disk. Idle does not mean abandoned: check `inflight sessions` and verify first. An active owner must hand off or release the work.

## What a session sees

- `inflight brief` shows your work first, then the current project and older unscoped entries. Linked worktrees share project context. Other projects show only as a count. Outside a checkout the default is global.
- `brief --repo PATH` selects one project. `--all`, `--mine` and `--orphaned` offer other views. Use `--json` for automation. Text is limited to 6,000 bytes; use `show ID` for details that didn't fit.
- `brief --handoffs` shows assigned work across projects and released, ended-owner or waiting items in this project. An idle owner alone does not qualify. Use `show ID` for the full notes.
- `sessions` resolves **current** owners and live status. Hooks can warn about overlapping activity. Warnings don’t lock files.
- `audit` checks local Git state, including dirty files, unpushed branches and stashes. `audit --apply` records attributable work left behind. It does not push, fetch, commit or restart anything. What it can’t attribute stays out of the tracker.
- `trim` previews stale and completed work. `trim --apply` archives completed items after a grace period. Open 2.0 work can pause but stays available until closed. `log` and `show` search the archive too.

## Optional skill

For instructions without hooks, run `npx skills add . --skill inflight-tracker` from the checkout with Node.js 22.20+. Pick your project targets. Add `-g` for user scope. The skill does not install the CLI.

## Disconnect or remove

Disconnect the plugin through its host first. If you installed a separate skill, run `npx skills remove inflight-tracker` in the project (add `-g` for user scope). To remove the CLI, run `./uninstall.sh` from the checkout to **preview** the changes. Review the plan before running `./uninstall.sh --apply`. The tracker and archive stay on disk.

## Python reference

From the checkout, run `./bin/inflight-python --help` with Python 3.9+ or use `make check-python` for the original release checks. [Install the reference separately](docs/install.md#python-reference) for Python backend plugins, the Hermes integration or the Claude settings merger. These do not run inside the Blood binary. No native command falls back to Python.

## Limits

agent-inflight doesn’t plan projects, sync machines or control access. The session ID is supplied by the caller. Check the actual files, service or PR before acting on a note. Git comparisons are only as current as your last fetch.

The tracker is private plaintext that can appear in model context. Keep secrets, customer information and personnel data out. Credential checks catch common patterns and can miss a secret. Report vulnerabilities through [SECURITY.md](SECURITY.md).

## Further reading

- [CLI, format and guarantees](docs/reference.md) · [Why this exists](docs/why.md) · [Changelog](CHANGELOG.md)
- [Backend and adapter development](docs/extending.md) · [Contributing and tests](CONTRIBUTING.md)
- [Notice](NOTICE)

The code is open under the [Apache License 2.0](LICENSE).
The Scuba Labs name, signs, pictures, films and design are not part of that license.
