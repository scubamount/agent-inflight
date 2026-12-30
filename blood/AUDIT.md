# Owed Git work

Run these from `blood/` after building `inflight`:

```sh
./inflight audit
./inflight audit --catch-up --json
./inflight audit --apply --stale-min 180
```

The first two commands only report findings. `--apply` updates the tracker. `--dry-run` wins if both flags are present. `--file PATH` selects a tracker; session state and configuration still come from the configured Inflight home. A completed audit returns 0 even when there is work to do. Inspect `errors` in the JSON report for repositories Git could not read. Invalid arguments return 2. A locked, changed or unwritable tracker returns 3.

## What the report means

The audit reads recorded repositories and scans `~/code` to depth 3 by default. `--catch-up` skips the scan. Configure `inflight-state/config.json` to change the roots or exclude repositories and branches:

```json
{
  "audit": {
    "roots": [{"path": "~/code", "depth": 2}, "~/projects"],
    "ignore_repos": ["~/code/scratch/*"],
    "ignore_branches": ["scratch/*"]
  }
}
```

An empty `roots` array disables discovery. The scan stops at a checkout and does not follow directory symlinks below the root. An ignored repository is not inspected. Its automatic entries can close on apply. Neither ignore list has default patterns.

- `catch_up` lists the work of ended sessions and sessions idle for at least 120 minutes. Set `INFLIGHT_STALE_MIN` or use `--stale-min` to change that threshold. A session active within 15 minutes still counts as active.
- `in_use` lists repositories skipped because a session is active. An open audit entry triggers a recheck even then, but no new entry is added there. `waiting` names owners below the stale threshold; `pending` lists repositories skipped on the recorded-only path because no owner is stale.
- `unowned` means no session recorded the repository. `unattributed` means the evidence does not identify one maker. Neither creates an entry.
- `already_on_default` lists rebased or cherry-picked changes and exact squash matches. A squash must reproduce every resulting path, mode, status and blob in one commit. The search checks at most 500 non-merge commits after the merge base. Failed comparisons leave work visible. `notes` can identify a stale upstream when another remote already has the commits.

Git reads local tracking refs without fetching. With no tracking refs the report calls commits **local-only**. Stashes count separately. Status includes individual untracked files and skips submodule recursion. A recorded submodule can be inspected on its own. Git runs with a five-second command timeout, optional locks disabled, inherited Git variables removed, and repository hooks, filesystem monitors and repository-defined filters disabled. A filter configuration that cannot be read or safely overridden prevents inspection.

## Attribution and updates

A recent recorded write takes priority over file modification time. Tied writers, deleted files and conflicting session windows do not identify an owner. Without a recorded write, exactly one session must span the modification time and that session must not be a write-recording harness. For branch tips and stashes, exactly one recorder must span the commit time. The audit allows 120 seconds after the last activity. Compaction changes liveness, not the original interval.

`--apply` maintains one entry for each session and repository. It refreshes generated checkboxes and preserves hand-written tasks, ownership, waiting notes and takeovers. A previously listed finding whose maker is no longer clear is marked `still in the repo; maker not provable`. Resolved automatic entries are marked done, not deleted. A managed item or one with a separate human obligation stays open.

Session startup targets 200 ms, reserving the last 40 ms for writing. It rotates through recorded repositories, skips a busy tracker and does not leave a background writer. Filesystem operations can exceed the target. Starts within ten minutes reuse the previous scan unless a session ended in the meantime. If the scan timed out before checking any repository, the next startup resumes without waiting ten minutes. Run `./inflight audit --catch-up` for a full preview without the startup deadline.

## Reproduce the checks

```sh
blood test audit_tests.blood --engine native
blood build --dev -o ./inflight
bash audit_cli_tests.sh ./inflight
```

The CLI check creates a disposable home, tracker, Git object graph and local refs. It exercises hostile helper settings, squash detection, stashes, redaction, dry-run precedence, uncertain ownership, repeated writes, human notes and startup rotation. It does not use a remote or install a hook in an existing repository.
