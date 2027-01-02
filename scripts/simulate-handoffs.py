#!/usr/bin/env python3
"""Replay handoff failures against Blood in disposable homes, without a host or model.

Each invocation is a fresh process. Interrupt a staged write, discard a response,
stop before the next write, or replay a stale request. These are not power-loss
tests. Negative controls corrupt real observations and run them through the same
checks. Measurements describe synthetic CLI output, not agent decisions or
external side effects.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "blood" / "inflight"
LEGACY = ROOT / "tests" / "reference_cli.py"
# Every variable that tells the CLI who is acting. The last serves hosts that set none of the others.
IDENTITIES = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "HERMES_SESSION_ID", "PI_SESSION_ID", "INFLIGHT_SESSION_ID")
HOLD = "Hold release for review"
FIX = "Use the revised manifest"


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


class Tracker:
    def __init__(self, home):
        self.home = home
        self.path = home / "inflight.md"
        self.env = {key: str(home) for key in ("HOME", "INFLIGHT_HOME", "HERMES_HOME", "HERMES_ROOT")}
        self.env.update(PATH=os.environ["PATH"], PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        self.identity = {}
        self.caught = []
        self.observations = {}

    def observe(self, actual, invariant, reason, **mutants):
        require(invariant(actual), reason)
        for name, broken in mutants.items():
            require(not invariant(broken), f"negative control escaped: {name}")
            self.caught.append(name)

    def cli(self, actor, *args, **kwargs):
        return self.run(actor, *args, **kwargs).stdout

    def run(self, actor, *args, payload=None, rc=0, legacy=False, interrupt_write=False):
        command = [sys.executable, LEGACY] if legacy else [NATIVE]
        if interrupt_write:
            # Only the child is limited. EFBIG interrupts the staged file before rename.
            command = ["sh", "-ec", "trap '' XFSZ; ulimit -f 1; exec \"$@\"", "sh", *command]
        env = self.env.copy()
        if actor is not None:
            env[self.identity.get(actor, "INFLIGHT_SESSION_ID")] = actor
        if payload is not None:
            env["INFLIGHT_MODE"] = "handoff"
        p = subprocess.run(
            [*command, *args],
            cwd=self.home,
            env=env,
            capture_output=True,
            input=json.dumps(payload) if payload is not None else "",
            encoding="utf-8",
            timeout=10,
        )
        require(p.returncode == rc, f"{args} returned {p.returncode}, expected {rc}: {p.stderr or p.stdout}")
        if interrupt_write:
            require("save failed" in p.stderr, "handoff did not reach the staged write")
        return p

    def add(self, title="Prepare release", *, legacy=False):
        return json.loads(self.cli("A", "add", title, "--json", legacy=legacy))["id"]

    def transfer(self, key, revision=1, actor="A", target="B"):
        self.cli(actor, "handoff", key, "--to", target, "--next", "Inspect package", "--if-revision", str(revision))

    def show(self, key, actor="B", command="show"):
        return json.loads(self.cli(actor, command, key, "--json"))

    def pending(self, key, actor="B"):
        return self.show(key, actor, "pending")

    def rejected(self, actor, *args, rc=1):
        before = self.path.read_bytes()
        result = self.run(actor, *args, rc=rc)
        unchanged = self.path.read_bytes() == before
        require(unchanged, f"rejected {args[0]} changed the tracker")
        return dict(exit_code=result.returncode, tracker_unchanged=unchanged)

    def hook(self, actor="B", source="refresh", status="ok"):
        payload = dict(session_id=actor, cwd=str(self.home), source=source)
        response = json.loads(self.cli(actor, "hook", "brief", "--harness", "omp", payload=payload))
        require(response["status"] == status, f"{source}: expected {status}, got {response['status']}")
        text = response["context"]
        require(isinstance(text, str) and bool(text.strip()) == (status == "ok"), "inconsistent hook context")
        return text


def interrupted_transfer(t):
    key = t.add()
    original = t.path.read_bytes()
    t.cli("A", "handoff", key, "--to", "B", "--next", "review " * 400, "--if-revision", "1", interrupt_write=True, rc=2)
    require(t.path.read_bytes() == original and key in t.hook("A"), "failed transfer displaced the sender")
    t.hook("B", status="empty")
    t.transfer(key)
    require(t.show(key)["owner"] == "B", "handoff did not recover after the interrupted write")


def lost_transfer_response(t):
    key = t.add()
    t.transfer(key)  # Sender never records the reply. Recover from the recipient's view.
    row = t.show(key)
    t.observe(
        row,
        lambda r: (r["creator"], r["owner"], r["revision"], r["next_step"]) == ("A", "B", 2, "Inspect package"),
        "ownership and context did not commit together",
        partial_transfer=dict(row, next_step=""),
    )
    require(key in t.hook(source="resume"), "recipient cannot recover transfer")
    t.rejected("A", "done", key, "--if-revision", "2")


def steering_after_brief(t):
    key = t.add()
    t.transfer(key)
    first = t.hook(source="startup")
    t.cli("A", "steer", key, HOLD, "--if-revision", "2")
    now = t.hook()
    t.observe(now, lambda text: key in text and HOLD in text, "correction absent from next brief", cached_startup=first)
    require(t.pending(key)["pending"] == [HOLD], "rendering consumed a correction")


def stale_ack(t):
    key = t.add()
    t.transfer(key)
    t.cli("A", "steer", key, HOLD)
    t.cli("B", "delivered", key, "--if-revision", "3")
    seen = t.pending(key)
    t.cli("A", "steer", key, FIX)
    t.rejected("B", "ack", key, "--through", "1", "--if-revision", str(seen["revision"]))
    row = t.pending(key)
    t.observe(
        (row["pending"], row["continuity"]["through"]),
        lambda state: state == ([HOLD, FIX], 0),
        "stale ack hid steering",
        accepted_stale_ack=([FIX], 1),
    )
    t.cli("B", "delivered", key, "--if-revision", str(row["revision"]))
    t.cli("B", "ack", key, "--through", "2", "--if-revision", str(t.pending(key)["revision"]), "--next", FIX)
    acked = t.pending(key)
    require(acked["pending"] == [] and acked["continuity"]["through"] == 2, "fresh ack did not clear steering")


def acknowledged_step(t):
    key = t.add()
    t.cli("A", "update", key, "--next", "Publish build 417")
    t.cli("A", "steer", key, HOLD)
    ack = ("ack", key, "--through", "1", "--if-revision", "3")
    t.rejected("A", *ack, rc=2)
    t.cli("A", *ack, "--next", HOLD)
    now = t.hook("A")
    t.observe(
        now,
        lambda text: f"next: {HOLD}" in text and "Publish build 417" not in text,
        "acknowledging a correction restored the step it replaced",
        restored_step=now.replace(HOLD, "Publish build 417"),
    )


def continuity_across_agents(t):
    """A starts, B takes over and disappears, C recovers with only the command and the files."""
    records = []
    for turn, variable in enumerate(IDENTITIES):
        home = t.home / variable
        home.mkdir()
        trial = Tracker(home)
        trial.env["PATH"] = "/usr/bin:/bin"  # No agent can take part.
        trial.identity = {actor: IDENTITIES[(turn + n) % len(IDENTITIES)] for n, actor in enumerate("ABC")}
        publish = ("--operation", "publish", "--outcome")
        key = trial.add()
        trial.cli("A", "update", key, "--state", "Build 417 uploaded", "--next", "Publish build 417")
        trial.cli("A", "receipt", key, *publish, "unknown", "--ref", "dispatch-17")
        trial.cli("A", "handoff", key, "--to", "B")
        trial.cli("A", "steer", key, HOLD)
        ack = ("ack", key, "--through", "1", "--if-revision")
        seen = str(trial.pending(key)["revision"])
        trial.rejected("B", *ack, seen, rc=2)
        trial.cli("B", *ack, seen, "--next", HOLD)
        trial.rejected("C", "claim", key)
        trial.cli("C", "claim", key, "--from", "B")
        trial.rejected("B", "update", key, "--state", "Published")
        taken = trial.pending(key, "C")
        text = trial.cli("C", "brief", "--handoffs")
        require(
            all(part in text for part in (key, f"pending #1: {HOLD}", "outcome unknown: publish", "(unconfirmed)")),
            f"{variable}: brief after takeover hides open doubts",
        )
        trial.cli("C", *ack, str(taken["revision"]), "--keep-next")
        trial.cli("C", "receipt", key, *publish, "verified", "--ref", "result-17", "--keep-next")
        final = trial.pending(key, "C")
        fields = ("creator", "owner", "state", "summary", "next_step", "next_step_confirmed", "pending")
        records.append(
            [
                dict({name: row[name] for name in fields}, receipt=row["continuity"]["receipts"]["publish"])
                for row in (taken, final)
            ]
        )
    same = dict(creator="A", owner="C", state="active", summary="Build 417 uploaded", next_step=HOLD)
    unknown = dict(outcome="unknown", ref="dispatch-17")
    verified = dict(outcome="verified", ref="result-17")
    expected = [
        dict(same, next_step_confirmed=False, pending=[HOLD], receipt=unknown),
        dict(same, next_step_confirmed=True, pending=[], receipt=verified),
    ]
    first = records[0][0]
    t.observe(
        records,
        lambda rows: all(row == expected for row in rows),
        f"recovery differs between agents or lost state: {records}",
        resurrected_step=[[dict(first, next_step="Publish build 417"), records[0][1]], *records[1:]],
        presumed_success=[[dict(first, receipt=verified), records[0][1]], *records[1:]],
        lost_correction=[[dict(first, pending=[]), records[0][1]], *records[1:]],
        confirmed_too_early=[[dict(first, next_step_confirmed=True), records[0][1]], *records[1:]],
    )


def crash_before_receipt(t):
    key = t.add()
    args = ("receipt", key, "--operation", "publish")
    t.cli("A", *args, "--outcome", "unknown", "--ref", "ticket-17", "--if-revision", "1")
    # Dispatch may have succeeded; there is no completion response to persist.
    row = t.show(key, "A")
    receipt = row["continuity"]["receipts"]["publish"]
    t.observe(
        receipt,
        lambda r: r["outcome"] == "unknown" and r["ref"] == "ticket-17",
        "restart invented a terminal outcome",
        assumed_success=dict(receipt, outcome="verified"),
        assumed_failure=dict(receipt, outcome="failed"),
    )
    text = t.hook("A", "resume")
    require(
        row["state"] == "active" and "publish" in text and "outcome unknown" in text,
        "unverified operation missing from resume",
    )
    t.cli("A", *args, "--outcome", "verified", "--ref", "result-17", "--if-revision", str(row["revision"]))
    final = t.pending(key, "A")["continuity"]["receipts"]["publish"]
    require(final["outcome"] == "verified" and final["ref"] == "result-17", "verification did not reconcile")
    require("outcome unknown" not in t.hook("A"), "verified operation still marked unknown")


def compaction_during_correction(t):
    key = t.add()
    t.transfer(key)
    t.hook(source="startup")
    t.cli("A", "steer", key, FIX)
    before = t.path.read_bytes()
    payload = dict(session_id="B", cwd=str(t.home), source="compact")
    result = json.loads(t.cli("B", "hook", "session-start", "--harness", "claude-code", payload=payload))
    text = result["hookSpecificOutput"]["additionalContext"]
    require(key in text and FIX in text and FIX in t.hook(source="compact"), "compaction lost correction")
    require(t.path.read_bytes() == before, "compaction changed tracker")


def duplicate_handoff(t):
    key = t.add()
    t.transfer(key)
    t.rejected("A", "handoff", key, "--to", "B", "--next", "Inspect package", "--if-revision", "1")
    entries = json.loads(t.cli("B", "brief", "--handoffs", "--json"))["entries"]
    require([(r["id"], r["revision"]) for r in entries] == [(key, 2)], "duplicate transfer applied twice")


def oversized_action(t):
    key = t.add()
    action = "Check results " + "結果 " * 1300 + "then compare the last row"
    t.cli("A", "handoff", key, "--to", "B", "--next", action)
    t.cli("A", "steer", key, HOLD)
    text = t.hook()
    require(key in text and HOLD in text and len(text.encode()) <= 6000, "large action displaced a correction")
    require("brief --handoffs --json" in text, "no recovery command for clipped context")
    rows = json.loads(t.cli("B", "brief", "--handoffs", "--json"))["entries"]
    require(rows[0]["next_step"] == action, "text budget truncated the underlying action")


def replaced_work(t):
    old = [t.add("Prepare report"), t.add("Review appendix")]
    args = []
    for key, wait in zip(old, ("owner signoff", "release approval")):
        t.cli("A", "wait", key, wait)
        t.cli("A", "receipt", key, "--operation", "send", "--outcome", "unknown", "--ref", key)
        args.extend(("--supersedes", key))
    t.cli("A", "steer", old[0], FIX)
    new = json.loads(t.cli("A", "add", "Consolidate report", *args, "--json"))["id"]
    t.transfer(new)
    row = t.pending(new)
    require(all(t.show(key)["state"] == "done" for key in old), "replacement left duplicate work")
    require({r["ref"] for r in row["continuity"]["receipts"].values()} == set(old), "colliding receipts lost")
    text = t.hook()
    t.observe(
        text,
        lambda s: all(value in s for value in (new, FIX, "owner signoff", "release approval", "outcome unknown")),
        "replacement discarded an unresolved obligation",
        discarded_approval=text.replace("release approval", ""),
    )


def buried_approval(t):
    # Enough owned work to exceed even an ID-only brief. The last item needs a decision.
    ids = [f"{i:06x}" for i in range(800)]
    fields = json.dumps(dict(owner="B", revision=3, updated="2026-10-02", next_step="界" * 100), ensure_ascii=False)
    with t.path.open("x", encoding="utf-8") as f:
        f.write("## Right now\n")
        for key in ids:
            f.write(f"\n**2026-10-01 [session A #{key}] Review bundle.**\ninflight: {fields}\n")
        f.write("waiting on: release approval\n")
    text = t.hook()
    t.observe(
        text,
        lambda s: ids[-1] in s and "release approval" in s and len(s.encode()) <= 6000,
        "oversized brief or buried approval",
        dropped_wait=text.replace("release approval", ""),
    )
    require("brief --handoffs --json" in text, "no recovery command for overflow")
    rows = json.loads(t.cli("B", "brief", "--handoffs", "--json"))["entries"]
    require(sorted(r["id"] for r in rows) == ids, "overflow recovery lost or duplicated work")


def crash_before_ack(t):
    key = t.add()
    t.transfer(key)
    t.cli("A", "steer", key, FIX)
    require(FIX in t.hook(), "recipient never saw correction")
    t.cli("B", "delivered", key, "--if-revision", "3")
    row = t.pending(key)
    flow = row["continuity"]
    require(
        flow["delivered"] == 3 and flow["acknowledged"] == 0 and row["pending"] == [FIX],
        "delivery mistaken for acknowledgement",
    )
    require(FIX in t.hook(source="resume") and t.pending(key) == row, "resume consumed unacknowledged work")


def conflicting_completion(t):
    key = t.add()
    t.transfer(key)
    t.rejected("A", "done", key, "--if-revision", "2")
    t.cli("B", "done", key, "--if-revision", "2")
    t.rejected("B", "done", key, "--if-revision", "2")
    row = t.show(key)
    require((row["state"], row["revision"]) == ("done", 3), "completion did not commit exactly once")
    t.hook(status="empty")


def partial_delegation(t):
    delegated, remaining = t.add("Inspect package"), t.add("Check manifest")
    t.transfer(delegated)
    # Restart before sending the second request. Neither side should replay the first.
    for actor, expected in (("A", remaining), ("B", delegated)):
        rows = json.loads(t.cli(actor, "brief", "--handoffs", "--json"))["entries"]
        require([(r["id"], r["owner"]) for r in rows] == [(expected, actor)], "incorrect restart assignment")
    t.transfer(remaining)
    resumed = t.hook(source="resume")
    require(delegated in resumed and remaining in resumed, "restart lost delegated work")
    t.hook("A", status="empty")


def owner_epoch(t):
    key = t.add()
    t.cli("A", "steer", key, FIX)
    t.cli("A", "delivered", key, "--if-revision", "2")
    t.cli("A", "ack", key, "--through", "1", "--if-revision", "3")
    original = t.pending(key, "A")
    require(original["continuity"]["acknowledged"] == 3 and not original["pending"], "initial ack missing")
    t.transfer(key, original["revision"])
    middle = t.pending(key)
    require(middle["continuity"]["epoch"] == 2 and middle["pending"] == [FIX], "first transfer lost steering")
    t.transfer(key, middle["revision"], "B", "A")
    returned = t.pending(key, "A")
    flow = returned["continuity"]
    t.observe(
        flow,
        lambda f: (f["epoch"], f["delivered"], f["acknowledged"], f["through"]) == (3, 0, 0, 0),
        "returning owner inherited obsolete delivery",
        reused_owner_epoch=original["continuity"],
    )
    require(returned["pending"] == [FIX] and FIX in t.hook("A"), "old ack suppressed returning owner's correction")
    t.rejected("A", "ack", key, "--through", "1", "--if-revision", str(original["revision"]))


def correction_during_completion(t):
    key = t.add()
    t.transfer(key)
    ready = t.show(key)
    t.cli("A", "steer", key, HOLD)
    t.rejected("B", "done", key, "--if-revision", str(ready["revision"]))
    require(t.show(key)["state"] == "active" and HOLD in t.hook(), "stale completion erased correction")


def transient_unavailable(t):
    t.cli("A", "init")
    t.hook(status="empty")
    key = t.add()
    t.transfer(key)
    first = t.hook()
    t.cli("A", "steer", key, FIX)
    parked = t.home / "offline.md"
    t.path.rename(parked)
    t.hook(status="error")
    require(not t.path.exists(), "hook recreated missing tracker")
    parked.rename(t.path)
    retry = t.hook()
    t.observe(
        retry,
        lambda s: key in s and FIX in s,
        "retry did not deliver changed state",
        cached_error="",
        stale_retry=first,
    )


def fresh_after_first_prompt(t):
    key = t.add()
    t.transfer(key)
    first = t.hook()
    require(key in first and first == t.hook(), "unchanged refresh is unstable")
    # Evidence may not be printed. The managed revision must still change the text.
    t.cli("B", "update", key, "--evidence", "build=18", "--if-revision", "2")
    next_prompt = t.hook()
    t.observe(
        next_prompt,
        lambda s: key in s and s != first,
        "evidence change invisible on later prompt",
        first_prompt_only=first,
    )
    require(next_prompt == t.hook(), "unchanged second revision is unstable")


# Count ID-less headings too. Skipping one would promote the second result.
ROW = re.compile(
    r"^(?:(?:\[session \S+ |- )?#(\w*)(?=\s|\]|$)|legacy\b|-(?=\s|$))[^\n]*(?:\n[ \t]+[^\n]*)*",
    re.MULTILINE,
)


def first_result(text, key, fact):
    row = ROW.search(text)
    hit = row is not None and row[1] == key
    return dict(first_id_hit=hit, fact_visible=bool(row and hit and fact in row[0]), bytes=len(text.encode()))


def inbox_pair(t, actor, *args):
    text = t.cli(actor, "inbox", *args)
    require(len(text.encode()) <= 6000, "inbox exceeded the text budget")
    result = json.loads(t.cli(actor, "inbox", *args, "--json"))
    require(result["entries"], f"empty inbox for {args}")
    return text, result


def invoice(t, actor, region, exception):
    repo = t.home / region / "api"
    (repo / ".git").mkdir(parents=True)
    body = f"Check packaging.\n{exception}"
    return json.loads(t.cli(actor, "add", "Invoice rollout", body, "--repo", str(repo), "--json"))["id"]


def inbox_recovery(t):
    fact = "Manifest exception: use build 417"
    wait = "controller signoff"
    action = "Compare the signed bundle"

    north = invoice(t, "A", "north", fact)
    t.cli("A", "wait", north, wait)
    # The CLI dates updates by day. Age just this fixture before adding the newer decoy.
    text = t.path.read_text(encoding="utf-8")
    t.path.write_text(re.sub(r"\b\d{4}-\d\d-\d\d\b", "2020-01-01", text), encoding="utf-8")
    south = invoice(t, "B", "south", "Manifest exception: use build 122")
    loose = t.add("Review calendar")
    t.cli("A", "release", loose)
    t.hook("reader", status="empty")

    query = ("inbox", "north", "invoice", "manifest", "exception")
    controls = {
        "handoffs": t.cli("reader", "brief", "--handoffs"),
        "all": t.cli("reader", "brief", "--all"),
        "log": t.cli("reader", "log", "manifest"),
        "inbox": t.cli("reader", *query),
    }
    for name, text in controls.items():
        t.observations[name] = first_result(text, north, fact)
    require(controls["handoffs"].strip() == "no matching handoffs", "unrelated handoff surfaced")
    log = controls["log"]
    require(set(ROW.findall(log)) == {north, south} and "use build" not in log, "log control changed")
    browse = ROW.finditer(t.cli("reader", "inbox"))
    require(
        any(r[1] == loose and "unscoped" in r[0] and "UNOWNED" in r[0] for r in browse),
        "released unscoped work missing from inbox",
    )

    def recovered(text, saved, *, pending=False, step=""):
        first = ROW.search(text)
        if not first or first[1] != saved["id"]:
            return False
        result = first[0]
        heading = result.split("\n", 1)[0]
        return (
            heading.startswith(f"#{north} r{saved['revision']} ")
            and f"| {saved['owner']} (" in heading
            and fact in result
            and wait in result
            and (HOLD in result) == pending
            and ("pending (" in result) == pending
            and ("next:" not in result if pending else step in result)
        )

    initial = controls["inbox"]
    hits = list(ROW.finditer(initial))
    require(len(hits) == 2 and hits[1][1] == south, "expected a second, southern invoice hit")
    saved = t.show(north, "reader")
    t.observe(
        initial,
        lambda text: recovered(text, saved),
        "first hit did not recover the northern invoice and its current owner, revision, wait and build",
        south_first=hits[1][0] + "\n" + hits[0][0] + initial[hits[1].end() :],
        missing_build=initial.replace(fact, "", 1),
        legacy_first="legacy 2026-10-01 [other] unscoped | handwritten reminder\n" + initial,
        build_on_wrong_row=hits[0][0].replace(fact, "") + "\n" + hits[1][0] + "\n  body: " + fact,
        missing_first=initial[hits[0].end() :],
    )
    t.cli("A", "steer", north, HOLD)
    t.cli("A", "update", north, "--next", action)
    saved = t.show(north, "reader")
    require(saved["next_step"] == action, "pending correction erased the stored next step")
    corrected = t.cli("reader", *query)
    t.observe(
        corrected,
        lambda text: recovered(text, saved, pending=True),
        "first hit lost the correction or offered an unconfirmed step",
        stale_inbox=initial,
        actionable_step=corrected.replace(HOLD, HOLD + "\n  next: " + action),
    )
    t.cli("A", "delivered", north, "--if-revision", str(saved["revision"]))
    t.cli("A", "ack", north, "--through", "1", "--if-revision", str(t.pending(north, "A")["revision"]), "--keep-next")
    require(
        recovered(t.cli("reader", *query), t.show(north, "reader"), step=action),
        "acknowledgement did not clear only the pending signal",
    )
    t.hook("reader", status="empty")


def inbox_older_clue(t):
    # Vary source order independently of geography. The newer decoy belongs to the reader.
    fact = "Cobalt exemption: use build 417"
    for region, opposite in (("north", "south"), ("south", "north")):
        for order in ("first", "last"):
            label = f"{region}_{order}"
            home = t.home / label
            home.mkdir()
            trial = Tracker(home)
            rows = []
            for place, owner, date, note in (
                (region, "A", "2025-01-01", fact),
                (opposite, "B", "2026-01-01", "Copper exemption: use build 122"),
            ):
                repo = home / place / "api"
                (repo / ".git").mkdir(parents=True)
                key = "111111" if place == "north" else "222222"
                fields = dict(owner=owner, revision=1, updated=date, repo=str(repo))
                rows.append(
                    f"**{date} [session {owner} #{key}] Invoice rollout.**\ninflight: {json.dumps(fields)}\n{note}"
                )
            if order == "last":
                rows.reverse()
            with trial.path.open("x", encoding="utf-8") as f:
                f.write("## Right now\n\n" + "\n\n".join(rows) + "\n")
            text, result = inbox_pair(trial, "B", "invoice", "cobalt", "exemption")
            target, decoy = result["entries"]
            expected = "111111" if region == "north" else "222222"
            t.observations[label] = first_result(text, expected, fact)
            require(
                result["ambiguous"] is False
                and target["id"] == expected
                and target["owner"] == "A"
                and not target["mine"]
                and decoy["mine"]
                and target["updated"] < decoy["updated"]
                and not target["blocked"]
                and not target["waiting"]
                and target["reason"] == "other",
                f"{label}: owner, date or order displaced the stronger clue",
            )
            hits = list(ROW.finditer(text))
            require(len(hits) == 2 and hits[1][1] == decoy["id"], "missing decoy")
            t.observe(
                text,
                lambda s, expected=expected: first_result(s, expected, fact)["fact_visible"],
                f"{label}: missing deciding fact",
                **{f"{label}_decoy_first": hits[1][0] + "\n" + hits[0][0]},
            )


def inbox_ambiguous(t):
    ids = {
        invoice(t, "A", "north", "Manifest exception: build 417"),
        invoice(t, "B", "south", "Manifest exception: build 122"),
    }
    query = ("invoice", "manifest", "exception")
    all_hits = json.loads(t.cli("B", "inbox", *query, "--json"))
    require(
        {row["id"] for row in all_hits["entries"]} == ids and all_hits["ambiguous"] is True,
        "equally supported candidates not identified",
    )
    text, limited = inbox_pair(t, "B", *query, "-n", "1")
    (first,) = limited["entries"]
    require(first["id"] in ids and limited["omitted"] == 1, "limit did not hide exactly one candidate")
    warning = bool(re.search(r"\bambiguous\b", text, re.I))
    # The scorer abstains on ambiguity even if the CLI prints only one candidate.
    selected = None if limited["ambiguous"] else first["id"]
    t.observations["limited"] = dict(
        ambiguous=limited["ambiguous"],
        warning_visible=warning,
        scorer_abstained=selected is None,
        bytes=len(text.encode()),
    )
    t.observe(
        (limited["ambiguous"], warning),
        lambda flags: flags == (True, True),
        "the limit concealed a tie",
        ranked_as_unique=(False, warning),
        warning_removed=(limited["ambiguous"], False),
    )


def inbox_late_utf8(t):
    fact = "Café RÉSUMÉ: use build 417"
    key = invoice(t, "A", "north", "界" * 900 + " " + fact + " " + "山" * 200)
    invoice(t, "B", "south", "Café replacement: use build 122")
    text, result = inbox_pair(t, "reader", "café", "résumé")
    top = result["entries"][0]
    t.observations["inbox"] = first_result(text, key, fact)
    require(
        top["id"] == key and fact in top["excerpt"] and len(top["excerpt"].encode()) <= 320,
        "late UTF-8 excerpt was lost or unbounded",
    )
    t.observe(
        text,
        lambda s: first_result(s, key, fact)["fact_visible"],
        "late UTF-8 decision not visible",
        prefix_only=text.replace(fact, "界" * 30),
        wrong_build=text.replace("417", "122"),
    )


def inbox_conflicting_corrections(t):
    key = t.add()
    t.transfer(key)
    brief = t.hook(source="startup")
    saved = t.show(key)
    earlier = "Publish the package now"
    t.cli("A", "steer", key, earlier)
    previous = t.cli("B", "inbox")
    t.cli("A", "steer", key, HOLD)
    text, result = inbox_pair(t, "B")
    (row,) = result["entries"]
    fact = f"pending (2): {HOLD}"
    t.observations["brief_bytes"] = len(brief.encode())
    t.observations["inbox"] = first_result(text, key, fact)
    t.observations["stale_completion"] = t.rejected("B", "done", key, "--if-revision", str(saved["revision"]))
    require(
        saved["next_step"] in brief
        and saved["next_step"] == "Inspect package"
        and row["id"] == key
        and row["pending"] == [earlier, HOLD]
        and row["next_step"] == ""
        and t.show(key)["next_step"] == saved["next_step"],
        "correction sequence or stored step changed",
    )
    t.observe(
        text,
        lambda s: first_result(s, key, fact)["fact_visible"] and "next:" not in s,
        "latest correction did not displace the actionable step",
        stale_correction=previous,
        oldest_first=text.replace(HOLD, earlier),
        stale_action=text.replace(fact, fact + "\n  next: " + saved["next_step"]),
    )


def inbox_owner_change(t):
    key = t.add()
    before, old = inbox_pair(t, "A", "release")
    (seen,) = old["entries"]
    require(seen["id"] == key and seen["mine"] and seen["owner"] == "A", "fixture not owned")
    t.transfer(key, seen["revision"])
    text, result = inbox_pair(t, "A", "release")
    (row,) = result["entries"]
    saved = t.show(key, "A")
    t.observations["inbox"] = first_result(text, key, "| B (")
    t.observations["stale_completion"] = t.rejected("A", "done", key, "--if-revision", str(seen["revision"]))
    t.observations["wrong_owner_completion"] = t.rejected("A", "done", key, "--if-revision", str(saved["revision"]))
    require(
        saved["owner"] == "B" and saved["state"] == "active" and saved["revision"] > seen["revision"],
        "transfer was not committed",
    )
    t.observe(
        (text, row),
        lambda pair: (
            first_result(pair[0], key, "| B (")["fact_visible"]
            and not pair[1]["mine"]
            and pair[1]["id"] == key
            and pair[1]["owner"] == "B"
            and pair[1]["revision"] == saved["revision"]
        ),
        "old owner still appears authorized",
        previous_owner=(before, seen),
        stale_mine=(text, dict(row, mine=True)),
    )


def inbox_renamed(t):
    old = t.add("Quartz manifest")
    middle = json.loads(t.cli("A", "add", "Review package", "--supersedes", old, "--json"))["id"]
    current = json.loads(t.cli("A", "add", "Authorize shipment", "--supersedes", middle, "--json"))["id"]
    require(t.show(current)["state"] == "active", "replacement is not live")
    fact = f"current: #{current}"
    for label, query in (("terms", ("quartz", "manifest")), ("id", ("#" + old,))):
        text, result = inbox_pair(t, "reader", *query, "--history")
        row = result["entries"][0]
        t.observations[label] = first_result(text, old, fact)
        t.observe(
            (text, row),
            lambda pair: (
                first_result(pair[0], old, fact)["fact_visible"]
                and pair[1]["id"] == old
                and pair[1]["state"] == "done"
                and pair[1]["superseded_by"] == middle
                and pair[1]["current_id"] == current
            ),
            f"{label}: old name does not lead to the live task",
            **{
                f"{label}_stopped_early": (text, dict(row, current_id=middle)),
                f"{label}_missing_pointer": (text.replace(fact, ""), row),
            },
        )


def inbox_completed_unknown(t):
    key = t.add()
    t.cli("A", "receipt", key, "--operation", "publish", "--outcome", "unknown", "--ref", "ticket-17")
    before = t.path.read_bytes()
    check = t.cli("A", "done", key, "--preflight")
    require(before == t.path.read_bytes() and "outcome unknown: publish" in check, "preflight mutated or hid risk")
    done = t.run("A", "done", key)
    warned = "unknown outcome" in done.stderr.lower()
    text, result = inbox_pair(t, "reader", "--history")
    (row,) = result["entries"]
    fact = "unknown operations: publish"
    t.observations["history"] = first_result(text, key, fact)
    t.observations["duplicate_operation_risk"] = dict(
        preflight_bytes=len(check.encode()), completion_warned=warned, unknown_operations=row["unknown_operations"]
    )
    require(
        warned and t.show(key)["continuity"]["receipts"]["publish"]["outcome"] == "unknown",
        "completion concealed an unresolved publish",
    )
    t.observe(
        (text, row),
        lambda pair: (
            first_result(pair[0], key, fact)["fact_visible"]
            and pair[1]["id"] == key
            and pair[1]["state"] == "done"
            and pair[1]["unknown_operations"] == ["publish"]
        ),
        "history lost the unresolved operation",
        presumed_verified=(text, dict(row, unknown_operations=[])),
        risk_hidden=(text.replace(fact, ""), row),
    )


def inbox_identityless_return(t):
    fact = "Manifest exception: use build 417"
    key = invoice(t, "A", "north", fact)
    # The subprocess has no host or session variables and starts outside the checkout.
    before = t.path.read_bytes()
    brief = t.cli(None, "brief", "--handoffs")
    text, result = inbox_pair(t, None, "manifest", "exception")
    (row,) = result["entries"]
    t.observations["handoffs"] = first_result(brief, key, fact)
    t.observations["inbox"] = first_result(text, key, fact)
    require(
        brief.strip() == "no matching handoffs" and t.path.read_bytes() == before,
        "unidentified reader changed or inherited the task",
    )
    t.observe(
        (text, row),
        lambda pair: (
            first_result(pair[0], key, fact)["fact_visible"]
            and pair[1]["id"] == key
            and not pair[1]["mine"]
            and pair[1]["owner"] == "A"
        ),
        "returning reader lost the task or inherited ownership",
        inherited_owner=(text, dict(row, mine=True)),
        scoped_only=(brief, row),
    )


def python_to_blood(t):
    key = t.add(legacy=True)
    t.cli("A", "update", key, "--next", "Check legacy build", "--evidence", "build=7", legacy=True)
    before = t.show(key, "A")
    require(before["next_step"] == "Check legacy build" and before["owner"] == "A", "legacy state unreadable")
    t.cli("A", "handoff", key, "--to", "B", "--if-revision", str(before["revision"]))
    t.cli("A", "steer", key, FIX)
    resumed = t.show(key)
    text = t.hook(source="resume")
    require(
        resumed["creator"] == "A"
        and resumed["owner"] == "B"
        and resumed["evidence"] == {"build": "7"}
        and all(part in text for part in (key, FIX, "Check legacy build")),
        "migration lost legacy context",
    )


SCENARIOS = {
    fn.__name__.replace("_", "-"): fn
    for fn in (
        interrupted_transfer,
        lost_transfer_response,
        steering_after_brief,
        stale_ack,
        acknowledged_step,
        continuity_across_agents,
        crash_before_receipt,
        compaction_during_correction,
        duplicate_handoff,
        oversized_action,
        replaced_work,
        buried_approval,
        crash_before_ack,
        conflicting_completion,
        partial_delegation,
        owner_epoch,
        correction_during_completion,
        transient_unavailable,
        fresh_after_first_prompt,
        python_to_blood,
        inbox_recovery,
        inbox_older_clue,
        inbox_ambiguous,
        inbox_late_utf8,
        inbox_conflicting_corrections,
        inbox_owner_change,
        inbox_renamed,
        inbox_completed_unknown,
        inbox_identityless_return,
    )
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", choices=SCENARIOS, help="repeat to select several")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = []
    for name in args.scenario or SCENARIOS:
        with tempfile.TemporaryDirectory(prefix="inflight-sim-") as directory:
            t = Tracker(Path(directory).resolve())
            result = dict(scenario=name, passed=True, mutants_caught=t.caught)
            try:
                SCENARIOS[name](t)
            except (AssertionError, OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
                result.update(passed=False, error=f"{type(exc).__name__}: {exc}")
            if t.observations:
                result["observations"] = t.observations
            results.append(result)
    passed = sum(item["passed"] for item in results)
    caught = sum(len(item["mutants_caught"]) for item in results)
    if args.json:
        print(
            json.dumps(
                dict(scope="synthetic-cli", passed=passed, total=len(results), mutants_caught=caught, results=results),
                indent=2,
            )
        )
    else:
        print("Synthetic CLI observations only, not agent decisions or external outcomes.")
        for item in results:
            print("PASS" if item["passed"] else "FAIL", item["scenario"], item.get("error", ""))
        print(f"{passed}/{len(results)} scenarios passed; {caught} negative controls caught")
    return int(passed != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
