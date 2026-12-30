"""Opt-in delivery receipts. Only the explicit review commands scan history."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
from collections import Counter
from contextlib import closing, contextmanager
from typing import Dict, Iterator, List, Optional, Tuple

from . import brief, core, paths, safety, state

BASE = "baseline"
RULE = "complete-next"
TRIAL = "trial"
EXTRA_BYTES = 256
RESULTS = ("continued", "redo", "missed", "stale", "replanned", "unknown")
SOURCES = ("agent", "check", "owner")
Receipts = Dict[Tuple[str, int], int]


def candidate(baseline: str, blocks: List[str], rows: List[brief._Row]) -> Tuple[str, Receipts]:
    """Use only spare bytes after folding. Never search or rewrite a task body."""
    room = min(EXTRA_BYTES, brief.BRIEF_MAX_BYTES - brief._size(baseline))
    counts = Counter(r.id for r in rows)
    visible = {r.id: r for r in rows if r.id and counts[r.id] == 1 and r.item.next_step and not r.item.invalid}
    receipts: Receipts = {}
    out = blocks.copy()
    for index, block in enumerate(blocks):
        match = re.match(r"- #([0-9a-f]{4,12}) ", block)
        key = match[1] if match else core.Entry(block).id if block.startswith("**") else None
        if not key or key not in visible:
            continue
        row = visible[key]
        action = row.item.next_step
        delta = 0
        if match and len(action) > brief.HEAD_CHARS and len(action) <= brief.HEAD_CHARS + room:
            short = row.headline()
            full = row.headline(complete_next=True)
            cost = brief._size(full) - brief._size(short)
            if (0 < cost <= room and block.startswith(short) and action.isprintable()
                    and not safety.secret_kinds(action)):
                out[index] = full + block[len(short):]
                room -= cost
                delta = cost
        receipts[key, row.item.revision] = delta
    return "\n".join(out).rstrip(), receipts


_SCHEMA = (
    "CREATE TABLE policy (name TEXT NOT NULL, epoch INTEGER NOT NULL)",
    "INSERT INTO policy VALUES ('baseline', 0)",
    """CREATE TABLE usage (day TEXT, arm TEXT, briefs INTEGER, baseline_bytes INTEGER,
       extra_bytes INTEGER, possible_bytes INTEGER, PRIMARY KEY(day, arm))""",
    """CREATE TABLE receipts (item TEXT, revision INTEGER, observer TEXT, day TEXT, arm TEXT,
       epoch INTEGER, delta INTEGER, mixed INTEGER DEFAULT 0, result TEXT, source TEXT,
       tokens INTEGER, review_seconds INTEGER, UNIQUE(item, revision, observer))""",
    "CREATE INDEX recent ON receipts(day, arm)",
    "PRAGMA user_version=1",
)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


@contextmanager
def _db(*, write: bool = False, create: bool = False, timeout: float = 1) -> Iterator[Optional[sqlite3.Connection]]:
    """Existing reports are read-only. Only delivery may create a private store."""
    parent = state.state_dir()
    folder = parent / "learning"
    path = folder / (_digest(paths.inflight_file().name) + ".sqlite3")
    if not create and not os.path.lexists(path):
        if write:
            raise ValueError("no observations for this tracker")
        yield None
        return
    for directory in (parent, folder):
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("unsafe learning directory")
    if create and not os.path.lexists(path):
        try:
            safety.create_private(path, "")
        except FileExistsError:
            pass
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
        raise ValueError("unsafe learning store")
    mode = "rw" if write else "ro"
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True, timeout=timeout)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and create and not info.st_size:
            for sql in _SCHEMA:
                db.execute(sql)
        elif version != 1:
            raise ValueError("unknown learning schema")
        yield db


def _policy(db: Optional[sqlite3.Connection]) -> Tuple[str, int]:
    if db is None:
        return BASE, 0
    rows = db.execute("SELECT name, epoch FROM policy LIMIT 2").fetchall()
    if len(rows) != 1 or rows[0][0] not in (BASE, RULE, TRIAL) or type(rows[0][1]) is not int:
        raise ValueError("invalid policy")
    return rows[0][0], rows[0][1]


def deliver(sid: str, baseline: str, blocks: List[str], rows: List[brief._Row], record: bool) -> str:
    """No lock wait on delivery. Count repeated context cost but not repeated votes."""
    if record and not state.valid_sid(sid):
        return baseline
    expanded, receipts = candidate(baseline, blocks, rows)
    with _db(write=record, create=record, timeout=0) as db:
        policy, epoch = _policy(db)
        observer = _digest(sid)
        arm = policy
        if policy == TRIAL:
            if not state.valid_sid(sid):
                return baseline
            arm = "trial:" + (RULE if int(observer[0], 16) < 8 else BASE)
        result = expanded if arm in (RULE, "trial:" + RULE) else baseline
        if record and db is not None:
            base = brief._size(baseline)
            db.execute("""INSERT INTO usage VALUES (date('now'), ?, 1, ?, ?, ?)
                          ON CONFLICT(day,arm) DO UPDATE SET briefs=briefs+1,
                          baseline_bytes=baseline_bytes+excluded.baseline_bytes,
                          extra_bytes=extra_bytes+excluded.extra_bytes,
                          possible_bytes=possible_bytes+excluded.possible_bytes""",
                       (arm, base, brief._size(result) - base, brief._size(expanded) - base))
            db.executemany("""INSERT INTO receipts(item,revision,observer,day,arm,epoch,delta)
                              VALUES (?,?,?,date('now'),?,?,?)
                              ON CONFLICT(item,revision,observer) DO UPDATE SET mixed=1
                              WHERE result IS NULL AND (arm != excluded.arm OR delta != excluded.delta)""",
                           ((key, rev, observer, arm, epoch, delta) for (key, rev), delta in receipts.items()))
        return result


def _number(n: object) -> bool:
    return type(n) is int and 0 <= n <= 2_147_483_647


def outcome(sid: str, fields: dict, timeout: float = 1) -> None:
    """Grade a delivery, not the work. A later edit or closure cannot relabel it."""
    key, rev = fields.get("id"), fields.get("revision")
    result, source = fields.get("result"), fields.get("source", "agent")
    costs = (fields.get("tokens"), fields.get("review_seconds"))
    if (not state.valid_sid(sid) or not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{4,12}", key)
            or not _number(rev) or not rev or result not in RESULTS or source not in SOURCES
            or any(c is not None and not _number(c) for c in costs)):
        raise ValueError("invalid outcome fields")
    with _db(write=True, timeout=timeout) as db:
        assert db is not None
        changed = db.execute("""UPDATE receipts SET result=?, source=?, tokens=?, review_seconds=?
                                WHERE item=? AND revision=? AND observer=? AND result IS NULL AND mixed=0""",
                             (result, source, *costs, key, rev, _digest(sid)))
        if changed.rowcount != 1:
            raise ValueError("no unique unrated receipt for this session, ID and revision")


def _stats(db: Optional[sqlite3.Connection], arm: str, since: str) -> dict:
    stats: dict = dict(briefs=0, baseline_bytes=0, extra_bytes=0, possible_bytes=0, receipts=0, mixed=0,
                       unrated=0, results={}, recoverable_receipts=0, recoverable_results={}, tokens=dict(reported=0, total=None),
                       review_seconds=dict(reported=0, total=None))
    if db is None:
        return stats
    args = (arm, since)
    usage = db.execute("""SELECT sum(briefs), sum(baseline_bytes), sum(extra_bytes), sum(possible_bytes)
                          FROM usage WHERE arm=? AND day >= date('now',?)""", args).fetchone()
    for name, amount in zip(("briefs", "baseline_bytes", "extra_bytes", "possible_bytes"), usage):
        stats[name] = amount or 0
    for source, result, affected, mixed, count, nt, tokens, nr, seconds in db.execute(
            """SELECT source,result,delta>0,mixed,count(*),count(tokens),sum(tokens),
                      count(review_seconds),sum(review_seconds) FROM receipts
               WHERE arm=? AND day >= date('now',?) GROUP BY source,result,delta>0,mixed""", args):
        stats["receipts"] += count
        if affected and not mixed:
            stats["recoverable_receipts"] += count
        if mixed:
            stats["mixed"] += count
        elif result is None:
            stats["unrated"] += count
        else:
            if source not in SOURCES or result not in RESULTS:
                raise ValueError("invalid observation")
            for bucket in ("results", "recoverable_results") if affected else ("results",):
                counts = stats[bucket].setdefault(source, {})
                counts[result] = counts.get(result, 0) + count
            for metric, n, total in (("tokens", nt, tokens), ("review_seconds", nr, seconds)):
                if n:
                    stats[metric]["reported"] += n
                    stats[metric]["total"] = (stats[metric]["total"] or 0) + total
    return stats


def reflect(days: int = 30) -> dict:
    with _db() as db:
        arm, epoch = _policy(db)
        since = f"-{days - 1} days"
        report = {"policy": arm, "days": days, "recoverable_items": len(_evidence(db, epoch, since)),
                  BASE: _stats(db, BASE, since), RULE: _stats(db, RULE, since)}
        trial = {name: _stats(db, "trial:" + name, since) for name in (BASE, RULE)}
        if arm == TRIAL or any(row["briefs"] for row in trial.values()):
            report[TRIAL] = trial
        return report


def _evidence(db: Optional[sqlite3.Connection], epoch: int, since: str = "-29 days") -> list:
    if db is None:
        return []
    # Each item votes once, with its first observer. New readers cannot turn
    # one unusually crowded brief into independent evidence.
    return db.execute("""SELECT item,observer,delta FROM receipts WHERE rowid IN (
                         SELECT min(rowid) FROM receipts WHERE day >= date('now',?)
                         AND arm='baseline' AND epoch=? AND delta>0 AND mixed=0 GROUP BY item)
                         ORDER BY item""", (since, epoch)).fetchall()


def _trial_review(db: sqlite3.Connection, epoch: int) -> Tuple[dict, bool]:
    # First eligible exposure per item, not the most favorable revision.
    trial: dict = {}
    for arm in (BASE, RULE):
        row = db.execute("""SELECT count(*),count(DISTINCT observer),sum(result='continued'),
                            count(tokens),sum(tokens),count(review_seconds),sum(review_seconds)
                            FROM receipts WHERE arm=? AND rowid IN (
                              SELECT min(rowid) FROM receipts WHERE epoch=? AND mixed=0 AND delta>0
                              AND day >= date('now','-29 days') AND source IN ('check','owner')
                              AND result IN ('continued','redo','missed','stale') GROUP BY item)""",
                         ("trial:" + arm, epoch)).fetchone()
        n, readers, good, nt, tokens, nr, seconds = row
        trial[arm] = dict(graded=n, sessions=readers, continued=good or 0,
                          tokens=tokens if n == nt else None, review_seconds=seconds if n == nr else None)
    if any(r["sessions"] < 3 or r["tokens"] is None or r["review_seconds"] is None for r in trial.values()):
        return trial, False
    before, after = trial[BASE], trial[RULE]
    better = after["continued"] * before["graded"] > before["continued"] * after["graded"]
    affordable = all(after[k] * before["graded"] <= before[k] * after["graded"] for k in ("tokens", "review_seconds"))
    return trial, better and affordable


def _proposal(db: Optional[sqlite3.Connection]) -> dict:
    arm, epoch = _policy(db)
    out: dict = {"policy": arm, "proposal": None}
    if arm == TRIAL and db is not None:
        out[TRIAL], eligible = _trial_review(db, epoch)
        if not eligible:
            return {**out, "blocked": "insufficient outcome or cost evidence for promotion"}
        reason = "Reported continuation improved without higher mean costs. Check coverage and selection bias."
    elif arm == BASE:
        evidence = _evidence(db, epoch)
        out["recoverable_items"] = len(evidence)
        if len(evidence) < 3 or len({r[1] for r in evidence}) < 2:
            return out
        out["sample_possible_bytes"] = sum(r[2] for r in evidence)
        out["sample_id"] = _digest(json.dumps(evidence))
        reason = "Clipped next steps fit in spare bytes. Action quality is unverified; prefer --trial."
    else:
        return out
    from . import replay
    report = replay.compare()
    if not report["passed"]:
        return {**out, "blocked": "replay failed"}
    token = _digest(json.dumps([str(paths.inflight_file().absolute()), epoch, out, report], sort_keys=True))
    return {**out, "proposal": {"id": token, "policy": RULE, "replay_passed": True,
            "max_extra_bytes_per_brief": EXTRA_BYTES,
            "replay_gain": report[RULE]["exact_next"] - report[BASE]["exact_next"],
            "reason": reason}}


def _adopt(token: str, apply: bool, trial: bool = False) -> dict:
    with _db(write=apply) as db:
        current, _ = _policy(db)
        target = BASE
        if token != BASE:
            if current == TRIAL and trial:
                raise ValueError("trial already active")
            proposal = _proposal(db)["proposal"]
            if not proposal or proposal["id"] != token:
                raise ValueError("unknown or stale proposal; run dream again")
            target = TRIAL if trial else proposal["policy"]
        elif trial:
            raise ValueError("a trial needs a current proposal ID")
        if apply and current != target:
            assert db is not None
            db.execute("UPDATE policy SET name=?, epoch=epoch+1", (target,))
        return {"from": current, "to": target, "applied": apply and current != target}


def main(cmd: str, argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="inflight " + cmd, description="Review local handoffs. No model calls.")
    ap.add_argument("--json", action="store_true", help="compact machine-readable output")
    if cmd == "outcome":
        ap.add_argument("id", type=core.normalize_id)
        ap.add_argument("result", choices=RESULTS)
        ap.add_argument("--if-revision", type=int, required=True, dest="revision")
        ap.add_argument("--source", choices=SOURCES, default="agent")
        ap.add_argument("--tokens", type=int)
        ap.add_argument("--review-seconds", type=int)
    elif cmd == "adopt":
        ap.add_argument("proposal", help="reviewed proposal ID or baseline to roll back")
        ap.add_argument("--trial", action="store_true", help="split sessions deterministically between both rules")
        ap.add_argument("--apply", action="store_true", help="change this tracker's opt-in policy")
    elif cmd == "reflect":
        ap.add_argument("--days", type=int, default=30, help="UTC days of cost and feedback, including today")
    args = ap.parse_args(argv)
    if cmd in ("outcome", "adopt") and os.environ.get("INFLIGHT_LEARNING") != "1":
        ap.error("requires INFLIGHT_LEARNING=1")
    try:
        if cmd == "outcome":
            if any(n is not None and not _number(n) for n in (args.tokens, args.review_seconds)):
                ap.error("costs must be nonnegative 32-bit integers")
            outcome(paths.session_id(), vars(args))
            data = {"recorded": True}
        elif cmd == "reflect":
            if not 1 <= args.days <= 3650:
                ap.error("--days must be between 1 and 3650")
            data = reflect(args.days)
        elif cmd == "dream":
            with _db() as db:
                data = _proposal(db)
        else:
            data = _adopt(args.proposal, args.apply, args.trial)
    except (OSError, sqlite3.Error, ValueError) as exc:
        msg = str(exc) if isinstance(exc, ValueError) else "learning store unavailable"
        print(f"REFUSED: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(data, indent=None if args.json else 2, sort_keys=True))
    return 0
