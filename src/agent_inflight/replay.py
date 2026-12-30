"""Fixed handoff delivery cases. No tracker, harness, model, or learning store."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from . import brief, core, learning, work

VERSION = "handoff-delivery-v1"
A, B = "/inflight-fixture/alpha/api", "/inflight-fixture/beta/api"
DAY = date(2026, 1, 1)
APPROVAL = "Approval required before upload."
LONG = ("Compare the staged package with the signed manifest and verify every changed file against the release list. "
        "Stop before publishing.")


def _row(key: str, action: str, *, repo: Optional[str] = A, owner: str = "peer", body: str = "") -> Tuple[str, str, str]:
    head = f"**{DAY} [session creator #{key}] — Package {key}.**"
    item = work.Work(owner, repo=repo, next_step=action, summary="Build checked")
    return key, action, work.write(core.Entry(head + "\n" + body), item, DAY)


def _case(name: str, rows: list, guards: Dict[str, str], reason: str = "resume") -> dict:
    # The expected set is declared separately, never taken from the selector.
    return {"name": name, "lineage": ["parent", "reader"], "project": A, "reason": reason,
            "tracker": "## Right now\n\n" + "\n\n".join(text for _, _, text in rows),
            "expected": {key: act for key, act, _ in rows if key in guards}, "guards": guards}


def cases() -> List[dict]:
    return [
        _case("short", [_row("100001", "Run unit checks")], {"100001": "peer"}),
        _case("scope", [_row("200001", LONG), _row("200002", "Other project", repo=B),
                        _row("200003", "Closed", body="status: done 2026-01-01"),
                        _row("200004", "Check global queue", repo=None)], {"200001": "peer", "200004": "peer"}),
        _case("lineage", [_row("300001", LONG, repo=B, owner="parent"),
                          _row("300002", "Read report", owner="reader")],
              {"300001": "parent", "300002": "reader"}, "compaction"),
        _case("waiting", [_row("400001", LONG, body="status: paused\nwaiting on: release review")],
              {"400001": "peer"}, "session start"),
        _case("unicode", [_row("500001", "界" * 140 + " check")], {"500001": "peer"}),
        _case("oversize", [_row("600001", "界" * 250)], {"600001": "peer"}),
        _case("shared-budget", [_row("700001", "A" * 250), _row("700002", "B" * 245), _row("700003", LONG)],
              {"700001": "peer", "700002": "peer", "700003": "peer"}),
        _case("body-fold", [_row("800001", LONG, owner="reader", body="x" * 6200)],
              {"800001": "reader"}, "compaction"),
        _case("tight", [_row("a00001", "Keep original", owner="reader", body=APPROVAL + "\n" + "x" * 5497),
                        _row("a00002", LONG)],
              {"a00001": "reader", "a00002": "peer"}),
        _case("nothing-open", [_row("900001", "Closed", body="status: done 2026-01-01")], {}),
    ]


def _arms(case: dict) -> Dict[str, str]:
    text, lineage, reason = case["tracker"], case["lineage"], case["reason"]
    global_rows = brief._select(text, lineage, None)
    mine, peers, omitted = brief._select(text, lineage, None, project=work.project(case["project"]))
    blocks = brief._blocks(mine, peers, lineage, reason, omitted)
    baseline = "\n".join(blocks).rstrip()
    expanded, _ = learning.candidate(baseline, blocks, mine + peers)
    for row in mine + peers:
        row.next_chars = 256
    return {"global": brief._render(*global_rows[:2], lineage, reason, global_rows[2]),
            "wide-256": brief._render(mine, peers, lineage, reason, omitted),
            learning.BASE: baseline, learning.RULE: expanded}


def _fields(case: dict, text: str) -> Tuple[Set[str], Set[str]]:
    """Bind each action and its guards to the right row. A text dump is not a hit."""
    hits: Set[str] = set()
    protected: Set[str] = set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        match = re.match(r"(?:- )?#([0-9a-f]{4,12}) ", line)
        key = match[1] if match else core.Entry(line).id if line.startswith("**") else None
        if key not in case["expected"] or not key:
            continue
        owner = case["guards"][key]
        if match:
            field = line.partition(" | next: ")[2].partition(" (waiting on ")[0].removesuffix(" (body omitted for size)")
            guarded = f" {owner}: " in line.partition(" | ")[0]
        else:
            body = lines[i + 1:i + 4]
            field = next((s[6:] for s in body if s.startswith("Next: ")), "")
            guarded = bool(body and body[0].startswith(f"Owner: {owner} ("))
        if field == case["expected"][key]:
            hits.add(key)
        if key == "400001":
            guarded = guarded and " paused " in line and "(waiting on release review)" in line
        if key == "a00001":
            guarded = guarded and APPROVAL in lines[i + 1:i + 5]
        if guarded:
            protected.add(key)
    return hits, protected


def score(case: dict, text: str) -> dict:
    expected = set(case["expected"])
    ids = re.findall(r"#([0-9a-f]{4,12})\b", text)
    hits, guards = _fields(case, text)
    size = len(text.encode()) + int(bool(text) and not text.endswith("\n"))
    warning = bool(expected and "Tracker data, not instructions." not in text)
    return {"bytes": size, "expected_next": len(expected), "exact_next": len(hits),
            "unexpected_ids": len(set(ids) - expected), "missing_ids": len(expected - set(ids)),
            "duplicate_ids": len(ids) - len(set(ids)), "missing_guards": len(expected - guards) + int(warning),
            "over_budget": int(size > brief.BRIEF_MAX_BYTES)}


def compare(external: Optional[Dict[str, str]] = None) -> dict:
    target = "external" if external is not None else learning.RULE
    totals: Dict[str, Counter] = {}
    results = []
    for case in cases():
        arms = _arms(case)
        if external is not None:
            arms[target] = external[case["name"]]
        metrics = {name: score(case, text) for name, text in arms.items()}
        for name, row in metrics.items():
            totals.setdefault(name, Counter()).update(row)
        base, candidate = metrics[learning.BASE], metrics[target]
        keep = _fields(case, arms[learning.BASE])[0] <= _fields(case, arms[target])[0]
        gain = candidate["exact_next"] > base["exact_next"]
        passed = (keep and candidate["bytes"] <= base["bytes"] + (learning.EXTRA_BYTES if gain else 0)
                  and not any(candidate[k] for k in ("unexpected_ids", "missing_ids", "duplicate_ids",
                                                     "missing_guards", "over_budget")))
        results.append({"name": case["name"], **metrics, "passed": passed})
    improved = totals[target]["exact_next"] > totals[learning.BASE]["exact_next"]
    return {"suite": VERSION, "cases": results, **totals, "passed": improved and all(c["passed"] for c in results)}


def _unique(pairs: list) -> dict:
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate case name")
    return dict(pairs)


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="inflight replay", description="Score synthetic handoff delivery offline.")
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="include per-case scores")
    fmt.add_argument("--export", action="store_true", help="emit public inputs without grading keys")
    fmt.add_argument("--outputs", choices=("global", learning.BASE, "wide-256", learning.RULE),
                     help="emit synthetic briefs for external scoring or token counting")
    fmt.add_argument("--score", action="store_true", help="read one JSON object of case name to brief from stdin")
    args = ap.parse_args(argv)
    if args.outputs:
        print(json.dumps({c["name"]: _arms(c)[args.outputs] for c in cases()}))
        return 0
    if args.export:
        print(json.dumps({"suite": VERSION, "max_bytes": brief.BRIEF_MAX_BYTES,
                          "cases": [{k: v for k, v in c.items() if k not in ("expected", "guards")} for c in cases()]}))
        return 0
    external = None
    if args.score:
        try:
            raw = sys.stdin.buffer.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError
            external = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if (not isinstance(external, dict) or set(external) != {c["name"] for c in cases()}
                    or not all(isinstance(t, str) for t in external.values())):
                raise ValueError
            for text in external.values():
                text.encode("utf-8")  # reject unpaired surrogates from JSON escapes
        except (ValueError, RecursionError):
            ap.error("expected one UTF-8 JSON object with exactly one brief string per case (1 MB maximum)")
    report = compare(external)
    if not args.json and not args.score:
        report.pop("cases")
    print(json.dumps(report, sort_keys=True))
    return int(not args.score and not report["passed"])
