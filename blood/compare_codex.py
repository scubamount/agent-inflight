"""Compare both Codex bridges against the same native tracker in a temporary home."""

import argparse
import json
import os
from pathlib import Path
import random
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
BRIDGES = ([sys.executable, "-I", HERE.parent / "adapters/codex/inflight.py"], [HERE / "inflight", "codex-hook"])
EVENTS = ("SessionStart", "PreToolUse", "PostToolUse", "SessionEnd")


def snapshot(home: Path):
    files = {}
    for path in home.rglob("*"):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if path.suffix == ".json":
            record = json.loads(data)
            for key in ("started_at", "heartbeat_at", "ended_at"):
                if record.get(key) is not None:
                    assert isinstance(record[key], (int, float)) and record[key] > 0
                    record[key] = "clock"
            assert all(stamp > 0 for stamp in record["repos"].values())
            record["repos"] = sorted(record["repos"])
            data = record
        elif path.name == "last-catch-up":
            stamp, data = data.split(b" ", 1)
            assert float(stamp) > 0
        elif path.name == "hooks.log":
            rows = [json.loads(line) for line in data.splitlines()]
            for row in rows:
                assert row.pop("ts") > 0
            data = rows
        files[str(path.relative_to(home))] = (path.stat().st_mode, data)
    return files


def exercise(root: Path, times: bool):
    home = root / "state"
    cwd = root / "work space"
    (cwd / ".git").mkdir(parents=True)
    env: dict[str, str] = {key: str(home) for key in ("HOME", "INFLIGHT_HOME", "HERMES_HOME", "HERMES_ROOT")}
    env.update(PATH=str(HERE) + os.pathsep + os.defpath, INFLIGHT_SESSION_ID="outer")
    fixture = root / "fixture"
    fixture.mkdir()
    (fixture / "inflight.md").write_text("## Right now\n\n**2026-01-01 [session review-3 #aaaaaa] Review.** Café λ\n")
    rng = random.Random(781)
    calls = 0

    def invoke(bridge: int, raw: bytes):
        if home.exists():
            shutil.rmtree(home)
        shutil.copytree(fixture, home)
        start = time.perf_counter_ns()
        p = subprocess.run(BRIDGES[bridge], input=raw, cwd=cwd, env=env, capture_output=True, timeout=7)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        assert not p.returncode and not p.stderr, (bridge, p)
        return (p.returncode, p.stdout, p.stderr, snapshot(home)), elapsed

    def compare(data, first=0):
        nonlocal calls
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        before, a = invoke(first, raw)
        after, b = invoke(1 - first, raw)
        if before != after:
            raise AssertionError((data, before, after))
        calls += 1
        return before, ([b, a] if first else [a, b])

    payload: dict[str, object] = dict(
        session_id="review-3",
        cwd=str(cwd),
        source="resume",
        reason="other",
        tool_name="Bash",
        tool_use_id="op-3",
        tool_input={"command": "private input"},
        tool_response="private result",
    )
    samples = {}
    for event in EVENTS:
        data = dict(payload, hook_event_name=event)
        samples[event] = []
        for i in range(8 if times else 1):
            outcome, pair = compare(data, i % 2)
            assert "inflight-state/sessions/review-3.json" in outcome[3], outcome
            assert (b"Caf" in outcome[1]) == (event == "SessionStart"), outcome
            if i:
                samples[event].append(pair)
    if times:
        return samples
    for source in ("startup", "fork", "clear", "compact"):
        compare(dict(payload, hook_event_name="SessionStart", source=source))
    for raw in (b"[]", b"{", b"null", b"{} {}", b'{"session_id":"\xff"}', b"{}", b"1"):
        compare(raw)
    for _ in range(320):
        data = dict(payload, hook_event_name=rng.choice(EVENTS))
        field = rng.choice(list(data))
        if rng.randrange(4):
            data[field] = rng.choice([None, 0, True, [], {}, "", "alpha", "naïve", "a\nb", "x" * 130])
        else:
            del data[field]
        compare(data)
    other = dict(payload, session_id="other", hook_event_name="PostToolUse")
    compare(other)
    shutil.copytree(home / "inflight-state", fixture / "inflight-state")
    out, _ = compare(dict(payload, hook_event_name="PreToolUse"))
    assert b"another active session" in out[1]
    env["PATH"] = str(root)
    compare(dict(payload, hook_event_name="SessionStart"))
    launcher = root / "inflight"
    launcher.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "record = [sys.argv[1:], os.environ['INFLIGHT_SESSION_ID'], json.load(sys.stdin)]\n"
        "with open(os.path.join(os.environ['HOME'], 'forwarded'), 'w') as f:\n"
        "    json.dump(record, f, sort_keys=True)\n"
    )
    launcher.chmod(0o700)
    for event in EVENTS:
        outcome, _ = compare(dict(payload, hook_event_name=event, source="fork"))
        command, session, fields = json.loads(outcome[3]["forwarded"][1])
        assert command[0] == "hook" and command[-2:] == ["--harness", "codex"]
        assert session == "review-3" and fields["session_id"] == session
        assert set(fields) <= {"session_id", "cwd", "tool", "call_id", "source", "reason"}
        if event == "SessionStart":
            assert fields["source"] == "new"
    for script in ("printf 'not context'; exit 2", "printf '\\377'", "sleep 2; echo late"):
        launcher.write_text("#!/bin/sh\nPATH=/bin:/usr/bin\n" + script + "\n")
        launcher.chmod(0o700)
        outcome, _ = compare(dict(payload, hook_event_name="PreToolUse"))
        assert not outcome[1]
    print(f"{calls} equal Codex events, including 320 seeded mutations, clock fields excluded")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--times", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        load = os.getloadavg()[0]
        rows = exercise(Path(tmp).resolve(), args.times)
        if rows is not None:
            print(
                json.dumps(
                    dict(
                        load=[load, os.getloadavg()[0]],
                        python=sys.version,
                        pairs=rows,
                        medians={event: list(map(median, zip(*pairs))) for event, pairs in rows.items()},
                    )
                )
            )
