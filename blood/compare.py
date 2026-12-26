"""Paired process times and outcome checks on a synthetic tracker."""

import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
COMMANDS = [[sys.executable, HERE.parent / "bin/inflight"], [HERE / "inflight"]]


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
        elapsed = (perf_counter_ns() - start) / 1e6
        assert result.returncode == expected, (args, result.stderr)
        return elapsed, result.stdout

    for args in [("--version",), ("brief", "--all", "--json")]:
        times = [[], []]
        for iteration in range(8):
            for index in (iteration % 2, 1 - iteration % 2):
                elapsed, text = run(index, *args)
                if len(args) > 1:
                    rows = json.loads(text)["entries"]
                    assert [(r["id"], r["owner"], r["revision"], r["next_step"]) for r in rows] == [
                        (f"{i:06x}", "Beacon", 2, "Run tests") for i in range(32)
                    ]
                if iteration:
                    times[index].append(elapsed)
        print(" ".join(args), *(f"{median(t):.2f} ms" for t in times))
    for args, code in [
        (("done", "Review"), 2),
        (("release", "000001"), 1),
        (("add", "bad", "body\n## split"), 4),
        (("add", "ghp_" + "a1" * 14), 5),
    ]:
        for index in range(2):
            run(index, *args, expected=code)
            assert tracker.read_bytes() == original
    print("Both: ambiguity 2, wrong owner 1, forged section 4, credential shape 5; tracker unchanged.")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        compare(tmp)
