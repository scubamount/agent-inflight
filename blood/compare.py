"""Paired process times and outcome checks on a synthetic tracker."""

import argparse
import csv
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
COMMANDS = [[sys.executable, HERE.parent / "tests/reference_cli.py"], [HERE / "inflight"]]


def compare(root):
    env = dict(
        PATH=os.environ["PATH"],
        HOME=root,
        HERMES_ROOT=root,
        HERMES_HOME=root,
        INFLIGHT_HOME=root,
        INFLIGHT_SESSION_ID="Atlas",
        PYTHONDONTWRITEBYTECODE="1",
    )
    tracker = Path(root) / "inflight.md"
    tracker.write_text(
        "## Right now\n\n"
        + "\n\n".join(
            f"**2026-01-01 [session Atlas #{i:06x}] Review item {i}.**\n"
            'inflight: {"owner":"Beacon","revision":2,"updated":"2026-01-02","next_step":"Run tests"}\n'
            "- [x] prepare\n- [ ] verify"
            for i in range(32)
        )
        + "\n"
    )
    tracker.chmod(0o600)
    original = tracker.read_bytes()

    def run(index, *args, expected=0):
        start = perf_counter_ns()
        result = subprocess.run([*COMMANDS[index], *args], env=env, cwd=root, capture_output=True, timeout=5)
        elapsed = perf_counter_ns() - start
        if result.returncode != expected:
            raise RuntimeError(f"{args}: expected exit {expected}, got {result.returncode}: {result.stderr!r}")
        return elapsed, result.stdout

    samples = []
    expected_rows = [(f"{i:06x}", "Beacon", 2, "Run tests") for i in range(32)]
    for work, args in [("version", ("--version",)), ("brief", ("brief", "--all", "--json"))]:
        times = [0, 0]
        for iteration in range(8):
            first = iteration % 2
            for index in (first, 1 - first):
                times[index], text = run(index, *args)
                if work == "brief":
                    rows = json.loads(text)["entries"]
                    if [(r["id"], r["owner"], r["revision"], r["next_step"]) for r in rows] != expected_rows:
                        raise RuntimeError("unexpected IDs, owners, revisions or next steps")
                if tracker.read_bytes() != original:
                    raise RuntimeError(f"{work} changed the tracker")
            if iteration:
                samples.append((work, iteration, ("python", "blood")[first], *times))
    for args, code in [
        (("done", "Review"), 2),
        (("release", "000001"), 1),
        (("add", "bad", "body\n## split"), 4),
        (("add", "ghp_" + "a1" * 14), 5),
    ]:
        for index in range(2):
            run(index, *args, expected=code)
            if tracker.read_bytes() != original:
                raise RuntimeError(f"{args[0]} changed the tracker on refusal")
    return samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="write paired wall times in nanoseconds to stdout")
    options = parser.parse_args()
    with TemporaryDirectory() as tmp:
        samples = compare(tmp)
    if options.csv:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(("work", "pair", "first", "python_ns", "blood_ns"))
        writer.writerows(samples)
    else:
        for work, command in [("version", "--version"), ("brief", "brief --all --json")]:
            rows = [s for s in samples if s[0] == work]
            print(command, *(f"{median(r[i] for r in rows) / 1e6:.2f} ms" for i in (3, 4)))
        print("Both: ambiguity 2, wrong owner 1, forged section 4, credential shape 5; tracker unchanged.")
