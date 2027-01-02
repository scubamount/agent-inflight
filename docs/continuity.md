# Continuity rules

A session can stop at any time. The agent crashes, its conversation is compacted, or the work moves to someone else. These rules say what the next session can rely on. They describe the `inflight` command and its files, so they hold for any agent, a script or a person. Each rule names the tests that prove it.

## 1. A recorded step stands only while nothing contradicts it

An open correction or an operation with an unknown outcome puts the recorded step in doubt. Only the owner can settle that, because a later reader can only guess.

| Event | The recorded step |
|---|---|
| `steer` | In doubt |
| `receipt --outcome unknown` | In doubt |
| `ack`, or `receipt --outcome verified`, with `--next STEP` | Replaced. Confirmed if nothing else is open |
| The same commands with `--keep-next` | Kept. Confirmed if nothing else is open |
| The same commands with neither | The command exits 2 and writes nothing |
| `update --next STEP` while something is open | Replaced, still in doubt |
| A new owner | In doubt if the item has corrections or unknown outcomes, because the new owner has not read them |

An item without a recorded step needs no decision.

Tests: `test_closing_a_doubt_decides_the_step`, `test_partial_acknowledgement_keeps_the_step_in_doubt`, `test_no_decision_when_nothing_was_in_doubt`, and the `acknowledged-step` simulation.

## 2. Every view agrees

`brief` and `sessions` label a step in doubt `recorded step (unconfirmed)`. `inbox` withholds it. `show`, `pending`, `sessions` and `brief` report `next_step_confirmed` in JSON: `true`, `false`, or `null` when no step is recorded.

Test: `test_every_view_agrees_about_a_doubtful_step`.

## 3. Not read is not empty

| Situation | Command | `hook brief` | The agent gets |
|---|---|---|---|
| The tracker was read and nothing matches | `brief`, `inbox` and `sessions` exit 0. `log`, a search and an unknown ID exit 1 | `empty` | Nothing, or one notice that an earlier brief no longer applies |
| No tracker exists | Exit 2 with the expected path. `trim` exits 0, because there is nothing to trim | `error`, `missing` | Nothing |
| The file is there, but it is not a tracker that can be read | Exit 2 with the path and the reason | `error`, `unreadable` | One notice with the path |
| A record is damaged | `brief` counts it, `check` names it | `ok` | The count |

Tests: `test_missing_and_unreadable_are_not_empty`, `test_damaged_record_is_counted_not_hidden`.

## 4. A suggested command opens the same tracker

A machine can hold several trackers. Commands that Inflight suggests include `--file PATH`, unless a shell without your variables would choose the same tracker.

Tests: `test_hints_open_the_tracker_they_came_from` and `test_repair_commands_work_as_printed` run the suggested commands in such a shell, also for a path with spaces and quotes.

## 5. Every adapter delivers the same text

[`brief-delivery.json`](../tests/brief-delivery.json) lists replies and the exact text an agent must get for each. The CLI and the OMP, OpenCode and Hermes adapters are tested against that one file. [The protocol](hook-protocol.md#prompt-time-refresh) explains it.

Tests: `test_every_host_follows_the_delivery_table`, `test_hermes_follows_the_delivery_table`.

## 6. Recovery needs only the command and the files

In the `continuity-across-agents` simulation, one session starts a release, records a dispatch with an unknown outcome and hands the work off. The second session receives a correction, replaces the step and disappears. The third takes over with `claim ID --from OWNER`. It must find the progress, the correction, the unknown outcome and the replaced step. The simulation repeats this for every session variable that the CLI reads, with no agent on the PATH, and expects the same record each time.

```sh
python3 scripts/simulate-handoffs.py --scenario continuity-across-agents
```

## Sharing a tracker with 3.0

- The file format is the same. 3.0 and 3.1 can read and write one tracker.
- A 3.0 CLI can still acknowledge a correction without deciding the step. Upgrade every writer.
- Adapters from 3.0 ignore every `error` reply. They stay silent about an unreadable tracker until you update them.

## Limits

- Inflight does not read conversations. Work that nobody recorded is not recovered.
- Adapters refresh at a prompt. An agent that continues by itself after a compaction gets no new brief until the next prompt.
- If an adapter cannot start the command in time, the agent is not told. When you expected a brief, run `inflight doctor`.
- A tracker belongs to one machine. Inflight does not synchronize it.
