#!/usr/bin/env python3
"""Measure handoff outcomes, not just command success. No live tracker or network."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin" / "inflight-python"
# The same CLI without the 200 ms limit on the startup scan: the recovery
# must not depend on how fast this computer runs git.
ROOMY = """import sys
from functools import partial
sys.path.insert(0, sys.argv.pop(1))
from agent_inflight import audit, cli
audit.catch_up = partial(audit.catch_up, budget_s=10)
sys.exit(cli.main())"""


def evaluate(home: Path) -> dict:
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "INFLIGHT_HOME": str(home),
           "HERMES_ROOT": str(home), "GIT_CONFIG_NOSYSTEM": "1", "PYTHONUTF8": "1"}
    a, b = home / "team-a" / "api", home / "team-b" / "api"
    for repo in (a, b):
        subprocess.run(["git", "init", "-q", str(repo)], env=env, check=True)

    refused = []

    def cli(sid, *args, cwd=a, payload=None, expect=0, entry=(str(BIN),)):
        p = subprocess.run([sys.executable, *entry, *args], cwd=cwd, capture_output=True,
                           input=json.dumps(payload) if payload else "", env={**env, "INFLIGHT_SESSION_ID": sid},
                           text=True, timeout=15)
        if p.returncode != expect:
            raise RuntimeError(f"{args} returned {p.returncode}, expected {expect}: {p.stderr}")
        if expect:
            if "REFUSED" not in p.stderr:
                raise RuntimeError(f"expected ownership refusal for {args}, got {p.stderr}")
            refused.append(args[0])
        return p.stdout.strip()

    def hook(sid, event, source="startup"):
        return cli(sid, "hook", event, "--harness", "omp", payload={"session_id": sid, "cwd": str(a),
                   "source": source, "tool": "edit"})

    def ids(text):
        return set(re.findall(r"#([0-9a-f]{6,12})\b", text))

    def add(sid, title, repo):
        return json.loads(cli(sid, "add", title, "--json", cwd=repo))["id"]

    hook("writer", "session-start")
    key = add("writer", "api: release", a)
    cli("writer", "update", key, "--state", "built", "--next", "verify package", "--evidence", "build=42")
    hook("writer", "post-tool")
    hook("reader", "session-start")
    first = hook("reader", "pre-tool")
    second = hook("reader", "pre-tool")
    cli("reader", "claim", key, "--from", "writer", expect=1)
    cli("writer", "handoff", key, "--to", "reader")
    cli("writer", "done", key, expect=1)
    cli("reader", "update", key, "--if-revision", "2", "--state", "obsolete", expect=1)
    resumed = [hook("reader", "session-start", source) for source in ("compact", "resume")]
    row = json.loads(cli("reader", "show", key, "--json"))
    if (row["id"], row["creator"], row["owner"], row["revision"], row["evidence"]) != (
            key, "writer", "reader", 3, {"build": "42"}):
        raise RuntimeError("handoff changed identity or lost evidence")

    relevant, unrelated = {key}, set()
    for i in range(12):
        title = f"api: deploy {i}"
        unrelated.add(add("remote", title, b))
        if i % 3 == 0:
            relevant.add(add("local", title, a))
    global_text = cli("observer", "brief", "--all")
    scoped = cli("observer", "brief")
    if ids(global_text) != relevant | unrelated:
        raise RuntimeError("global control did not expose the full fixture")
    scoped_ids = ids(scoped)
    if scoped_ids != relevant or ids(cli("observer", "brief", "--repo", str(b))) != unrelated:
        raise RuntimeError("missed relevant work or included an unrelated checkout")
    cli("reader", "done", key)
    if key in ids(cli("reader", "brief")):
        raise RuntimeError("resolved work still in brief")

    # Abandon a file without adding a handoff. A fresh hook must recover it
    # from the ended session, not the new session opening the same checkout.
    def event(event_name, sid, **options):
        return cli(sid, "hook", event_name, "--harness", "codex", cwd=b, **options,
                   payload={"session_id": sid, "cwd": str(b), "source": "startup", "tool": "Edit"})

    event("session-start", "lost")
    (b / "README").write_text("unfinished\n")
    event("post-tool", "lost")
    event("session-end", "lost")
    recovered = event("session-start", "new", entry=("-c", ROOMY, str(BIN.parents[1] / "src")))
    audit_ids = ids(recovered) - unrelated
    if len(audit_ids) != 1:
        raise RuntimeError("expected one recovered item")
    audit = json.loads(cli("new", "show", audit_ids.pop(), "--json"))
    if audit["creator"] != "lost" or "untracked" not in audit["entry"]:
        raise RuntimeError("wrong attribution or missing Git evidence")
    cli("new", "claim", audit["id"])
    cli("new", "update", audit["id"], "--next", "review changes")
    (b / "README").unlink()
    cli("new", "audit", "--catch-up", "--apply")
    claimed = json.loads(cli("new", "show", audit["id"], "--json"))
    if claimed["owner"] != "new" or claimed["state"] != "active" or claimed["next_step"] != "review changes":
        raise RuntimeError("Git cleanup erased an explicit obligation")
    if not ("writer" in first and not second):
        raise RuntimeError("missing or repeated collision warning")
    if not all(key in ids(text) and "verify package" in text for text in resumed):
        raise RuntimeError("lost next action on resume or compaction")
    if len(scoped.encode()) >= len(global_text.encode()):
        raise RuntimeError("scoping did not reduce context")
    return {"relevant_found": len(scoped_ids & relevant), "relevant_total": len(relevant),
            "unrelated_shown": len(scoped_ids & unrelated), "unrelated_control": len(unrelated),
            "global_bytes": len(global_text.encode()), "scoped_bytes": len(scoped.encode()),
            "resume_next_action_hits": len(resumed), "conflicting_writes_refused": len(refused),
            "collision_warnings_for_two_attempts": sum(bool(s) for s in (first, second)),
            "abandoned_files_recovered": audit["entry"].count("1 untracked")}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(evaluate(Path(tmp).resolve()), indent=2))
