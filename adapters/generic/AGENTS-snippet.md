# Paste into your agent's instruction file

For harnesses without [native integrations](../../docs/integrations.md), put
this block in the user-level rules file. Export a unique, stable
`INFLIGHT_SESSION_ID` per session. Without an ID, new work starts unowned.

```markdown
## In-flight work tracker

A shared file lists what is open across all my agent sessions. Run
`inflight path` to find it.

- Start with `inflight brief` and `inflight sessions`. Confirm files, branches
  and services before acting. A warning is not a lock.
- On request, use `inflight inbox TERMS` across projects or add `--history`
  for past work. Resolve tied matches and check `inflight show ID --json`.
  A search result is not an assignment.
- Coordinate with an active owner. For unowned or ended work, verify first
  and `inflight claim ID`. Idle or unknown is not consent to take over.
- Record new unfinished work with `inflight add "thing" --next "action"`.
  Update existing work with `inflight update ID --state "state" --next "action"`.
  Use `inflight handoff ID --to SESSION` or `inflight release ID` for transfer.
  `inflight wait ID "reason"` notes a blocker. `inflight done ID` closes it.
- Read `inflight pending ID --json` before acting. Acknowledge only the corrections
  read with `inflight ack ID --through K --if-revision N --next "action"`, or use
  `--keep-next` if the recorded step still stands. Verify an unknown operation
  at its source before retrying it.
- Before closing, read `inflight done ID --preflight --if-revision N`.
  It writes nothing. Exit 0 can still include unresolved work.
- Never put secrets, customer data, or HR data in an entry.
- Don't recite the tracker to me; use it.
```

## Keeping it bounded

Run `inflight trim --apply` on a schedule (cron, launchd, or your update
script). Example crontab line, daily at 09:00:

```text
0 9 * * * $HOME/.local/bin/inflight trim --apply >/dev/null 2>&1
```
