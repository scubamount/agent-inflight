# Handoff learning

A brief can show the right task but clip the end of the next step. In one fixture the missing sentence is “Stop before publishing.” This experiment asks two separate questions: can the brief preserve that sentence without displacing existing context, and does that help the next agent act correctly?

**Off by default.** No model calls, daemon, transcript analysis, automatic rollout or additional prompt instructions. Markdown remains the work record. The experiment can change only how much of an existing next step the brief shows. It cannot write tasks, change ownership, authorize an action or edit agent instructions.

## Compare delivery

Run `python3 bin/inflight replay` in the checkout. Add `--json` for each case. The `handoff-delivery-v1` suite uses ten synthetic cases, not your tracker. They cover current owners, compression lineage, other projects, unscoped work, closed work, pauses, waiting, Unicode, folding and byte pressure. The examples intentionally stress clipping. They are public regression cases, not a blind evaluation or a sample of normal sessions.

| Arm | What changes | Exact next steps | Missing guards | UTF-8 bytes | Reference tokens |
|---|---|---:|---:|---:|---:|
| `global` | No project filter | 5/14 | 0 | 9,774 | 1,838 |
| `baseline` | Current scoped brief | 5/14 | 0 | 9,754 | 1,826 |
| `wide-256` | Raise the next-step limit to 256 characters before layout | 14/14 | 1 | 5,243 | 1,405 |
| `complete-next` | Restore whole clipped actions only after layout | 11/14 | 0 | 10,160 | 1,910 |

Snapshot: December 23, 2026. Totals cover all cases. `global` also exposed one unrelated ID. `wide-256` looks cheapest because the tight case evicted an entire owner note, including “Approval required before upload.” It also added more than 256 bytes to individual briefs. `complete-next` kept that note. It left three actions clipped: one was too large, one exceeded the shared allowance and one would have displaced existing context. Use `show ID` for the full entry. A note never grants approval.

The byte counts include one final newline on nonempty briefs. Reference tokens use [tiktoken](https://github.com/openai/tiktoken) 0.12.0 with `o200k_base`, counted separately per nonempty brief with that newline. This is an external measurement, not a dependency or a billing estimate. It excludes harness wrappers, cached input, subsequent `show` calls, tool output and model responses. The extra 84 reference tokens do not establish a net saving.

### Compare another system

- `inflight replay --export` emits the suite name, byte cap and inputs: case name, tracker Markdown, logical project, lineage and delivery reason. The grading keys are not in this export.
- Give the same inputs to the other implementation. Return a single UTF-8 JSON object mapping **every case name** to one brief string. Use `""` for no brief. The input limit is 1 MB. Missing, duplicate and extra keys are errors.
- `inflight replay --outputs baseline` shows the exact transport format. Replace `baseline` with any arm in the table. Count the decoded brief strings, not the JSON envelope.
- `inflight replay --score` reads that object from stdin. For a local round trip: `python3 bin/inflight replay --outputs complete-next | python3 bin/inflight replay --score`. Check `passed` in the JSON. A valid submission can score poorly and still exit 0. External submissions never influence adoption.

The scorer checks this brief format, not semantic equivalence. Use `#ID` with the current owner and ` | next: TEXT` on the same headline, or an entry heading followed by `Owner: NAME (STATUS)` and `Next: TEXT` as in the sample. It checks the data warning, pause and wait labels, and the approval line in the tight case. A sentence elsewhere is not a correct action for this ID. Compare systems only when the adapter preserves the original information and costs. Do not add missing context in the adapter.

To pass, preserve every previously complete action for its ID and improve the total. Each case must retain the expected IDs and guards without duplicates, unrelated IDs or closed tasks. Stay within 6,000 bytes and add at most 256 bytes, only on cases that gain complete actions. `make eval` runs this check and the separate [CLI handoff exercise](../CONTRIBUTING.md#develop).

## Observe without changing the brief

Set `INFLIGHT_LEARNING=1` in the intended harness and CLI environment only after approving a study. Use the same tracker path for both. A new study starts on `baseline`. The [session-start hook](hook-protocol.md) and Hermes delivery path record the cost of each nonempty brief and calculate what would fit. Ordinary tool calls do not run learning. `brief` reads the selected policy without creating observations. Explicit filters, `--file`, `--session` and JSON keep their original behavior.

`complete-next` uses spare bytes in display order. It never shortens another field to make space. It skips ambiguous IDs, nonprintable actions and detected credential shapes. The allowance is shared across the whole brief. It is **not** a token limit.

- `inflight reflect --days 30 --json` reports observed brief counts, baseline bytes, actual extra bytes and possible extra bytes, including repeated deliveries. It separates trial arms from ordinary traffic. Costs without reports are `null`, not zero. `--days` selects UTC calendar days including today, by delivery date.
- `inflight dream` considers only the current policy period and the last 30 UTC days. Three distinct work IDs with a recoverable action, first seen across at least two sessions, can trigger a proposal. Repeated reads, grades and revisions of the same work do not add votes. Only a passing built-in replay can produce a proposal ID. This threshold triggers review, not a claim of statistical significance.
- `inflight adopt ID --trial` previews a trial. After review, `inflight adopt ID --trial --apply` assigns sessions deterministically by session ID digest, approximately half to each arm. Use a distinct stable session ID per conversation. A new ID after compression can change arms. `adopt` rechecks the proposal under a transaction. A stale ID is refused.

## Check the first action

Grades are optional. A receipt ties a visible next step to a work ID, revision and receiving session. A full owner block or headline qualifies. An ID-only mention does not. Use the observed revision, not a later revision. Verify the task and current state before acting. For example, an independent check that measured the first action can report:

```sh
inflight outcome abc123 continued --if-revision 2 --source check --tokens 740 --review-seconds 0
```

Use `continued` for a correct continuation, `redo` for repeated finished work, `missed` for a missed obligation, `stale` for acting on superseded state, `replanned` for a justified change, and `unknown` for insufficient evidence. Never infer a result from a read, a clean checkout or `done`. Each receipt accepts one grade. A change of arm or recoverability before grading marks that exposure mixed and ineligible. A later edit cannot move a grade to another revision.

Use `--source agent` for self-reports (default), `check` for a separate check or `owner` for a human judgment. These are caller claims, not authenticated identities. For automation, use the [handoff-outcome event](hook-protocol.md#events). Use a fixed measurement window, from delivery through the first checked action. Include input and output tokens and actual human review seconds. Do not charge the same window to multiple items. Omit costs you cannot measure.

During a trial, `dream` compares the first qualifying receipt per distinct affected work item. Only `owner` or `check` grades of `continued`, `redo`, `missed` or `stale` qualify. Both arms need at least three distinct graded sessions and complete token and review costs for those grades. A proposal requires a higher continuation fraction with no increase in either mean cost, plus a passing replay. The filter is conservative about cost, not proof of causality. Inspect missing grades, severity, task mix and repeated sessions. Hold the model, harness, budget and grading rule fixed. Include any study administration costs in the final decision.

`inflight adopt ID --apply` selects the reviewed rule for all opted-in sessions. This also supports direct adoption after the initial proposal, without outcome evidence. Prefer the trial. No command schedules a review or automatically changes the rule. `inflight adopt baseline --apply` rolls back and starts a new evidence period. Unset `INFLIGHT_LEARNING` to bypass the experiment entirely. This preserves existing observations and the stored policy.

## Data boundary

The local store is `inflight-state/learning/<tracker-name-digest>.sqlite3` beside the tracker. The directory is private (0700), the file 0600. It stores IDs, revisions, session digests, UTC days, policy periods, byte counts, optional grades and costs. It stores no tracker prose, file paths, prompts, model responses or tool arguments. Digests are pseudonymous, not anonymous. Keep the store private. Records persist; the reporting window is not a deletion schedule.

The delivery path does not wait for a busy database or scan history. If learning is unavailable, the hook returns the baseline brief. An observation can therefore be lost. Check `inflight-archive/hooks.log` for `learning-error` and `hook-error` before interpreting a quiet study. The opt-in store is local to a tracker, not shared across machines by this tool.
