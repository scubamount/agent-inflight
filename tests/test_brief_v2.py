#!/usr/bin/env python3
"""Brief selection, current ownership and the UTF-8 delivery budget."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def managed(eid, creator, owner, repo, **fields):
    item = dict(owner=owner, repo=str(repo), revision=3, updated="2026-10-02", **fields)
    return f"**2026-10-01 [session {creator} #{eid}] — task {eid}.**\ninflight: {json.dumps(item)}\nbody {eid}"


class ProjectBrief(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.tracker = self.home / "inflight.md"
        self.project = self.home / "project"
        self.tree = self.home / "linked"
        self.other = self.home / "elsewhere"
        admin = self.project / ".git" / "worktrees" / "linked"
        admin.mkdir(parents=True)
        (self.tree / "src").mkdir(parents=True)
        (self.tree / ".git").write_text(f"gitdir: {admin}\n")
        (self.other / ".git").mkdir(parents=True)
        self.sessions = self.home / "inflight-state" / "sessions"
        self.sessions.mkdir(parents=True)
        for sid, record in {
            "ME": {"heartbeat_at": time.time()},
            "GONE": {"ended_at": 10},
            "IDLE": {"heartbeat_at": 1},
            "BROKEN": {"heartbeat_at": "bad"},
        }.items():
            (self.sessions / f"{sid}.json").write_text(json.dumps(record))
        self.text = "## Right now\n\n" + "\n\n".join(
            [
                "**2026-10-02 [session LEGACY #111111] — unscoped.**",
                managed("222222", "ME", "IDLE", self.project, summary="tests pass", next_step="request review"),
                managed("333333", "GONE", "ME", self.other, summary="ready", next_step="check logs"),
                managed("444444", "ME", "GONE", self.other, summary="elsewhere only"),
                f"**2026-10-01 [session OLD #555555] — audit: owed work.**\nrepo: {self.tree}",
                managed("666666", "OTHER", "OTHER", self.other) + "\nstatus: done 2026-10-02",
            ]
        )
        self.tracker.write_text(self.text, encoding="utf-8")

    def invoke(self, *args, rc=0, payload="", mode=""):
        env = {
            "HOME": str(self.home),
            "HERMES_ROOT": str(self.home),
            "INFLIGHT_FILE": str(self.tracker),
            "INFLIGHT_SESSION_ID": "ME",
            "INFLIGHT_MODE": mode,
            "INFLIGHT_NATIVE": str(ROOT / "blood" / "inflight"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }
        result = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "inflight-python"), *args],
            cwd=self.tree / "src",
            env=env,
            input=payload,
            capture_output=True,
            encoding="utf-8",
            timeout=8,
        )
        self.assertEqual(result.returncode, rc, result.stderr)
        return result.stdout

    def cli(self, *args, rc=0):
        return self.invoke("brief", *args, rc=rc)

    def refresh(self, sid, cwd=None, mode="", status="ok"):
        event = {"session_id": sid, "source": "compact"}
        if cwd is not None:
            event["cwd"] = str(cwd)
        reply = json.loads(self.invoke("hook", "brief", "--harness", "hermes", payload=json.dumps(event), mode=mode))
        self.assertEqual(reply["status"], status)
        return reply["context"]

    def test_default_uses_current_owner_and_shared_project(self):
        text = self.cli()
        self.assertLess(text.index("#333333"), text.index("#222222"))
        self.assertLess(text.index("#555555"), text.index("#111111"))
        for part in (
            "body 333333",
            "Owner: ME (ACTIVE)",
            "ready",
            "check logs",
            "#222222 r3 IDLE",
            "tests pass",
            "request review",
            "1 unrelated",
            "inflight brief --all",
        ):
            self.assertIn(part, text)
        for part in ("body 222222", "#444444", "elsewhere only", "#666666", "inflight: {"):
            self.assertNotIn(part, text)
        data = json.loads(self.cli("--json"))
        self.assertEqual(data["omitted"], 1)
        self.assertEqual([r["id"] for r in data["entries"]], ["333333", "222222", "555555", "111111"])
        row = data["entries"][0]
        self.assertEqual(
            (
                row["creator"],
                row["owner"],
                row["repo"],
                row["status"],
                row["revision"],
                row["summary"],
                row["next_step"],
                row["updated"],
                row["mine"],
            ),
            ("GONE", "ME", str(self.other), "ACTIVE", 3, "ready", "check logs", "2026-10-02", True),
        )

    def test_hook_build_lineage_across_projects_and_missing_cwd(self):
        (self.sessions / "ME.json").write_text(json.dumps({"ended_at": 10, "end_reason": "compression"}))
        (self.sessions / "TIP.json").write_text(json.dumps({"started_at": 11, "heartbeat_at": 11, "parent": "ME"}))
        text = self.refresh("TIP", self.project)
        self.assertIn("body 333333", text)
        self.assertIn("#555555", text)
        self.assertNotIn("#444444", text)
        self.assertIn("#444444", self.refresh("TIP"))
        handoff = self.refresh("TIP", mode="handoff")
        self.assertEqual(re.findall(r"#([0-9a-f]{6})", handoff), ["333333"])
        self.assertNotIn("body 333333", handoff)
        self.assertEqual(self.refresh("NEW", mode="handoff", status="empty"), "")
        self.assertEqual(self.refresh("NEW", self.tree, mode="handoff", status="empty"), "")
        hidden = "## Right now\n\n" + managed("aaaaaa", "OTHER", "OTHER", self.other)
        self.tracker.write_text(hidden, encoding="utf-8")
        out = self.refresh("TIP", self.project)
        self.assertIn("1 unrelated", out)
        self.assertIn("--all", out)
        self.assertNotIn("aaaaaa", out)

    def test_explicit_filters_do_not_mix(self):
        for args, ids in [
            (["--repo", str(self.project)], ["222222", "555555"]),
            (["--repo", str(self.other)], ["333333", "444444"]),
            (["--mine"], ["333333"]),
            (["--all"], ["333333", "111111", "222222", "444444", "555555"]),
        ]:
            with self.subTest(args=args):
                data = json.loads(self.cli(*args, "--json"))
                self.assertEqual([r["id"] for r in data["entries"]], ids)
                self.assertEqual(data["omitted"], 0)
        text = self.cli("--repo", str(self.project))
        self.assertEqual(re.findall(r"#([0-9a-f]{6})", text), ["222222", "555555"])
        self.assertNotIn("elsewhere only", text)
        self.assertEqual(self.cli("--repo", "", rc=2), "")
        self.cli("--mine", "--orphaned", rc=2)
        self.cli("--repo", str(self.project), "--all", rc=2)

    def test_only_release_or_confirmed_end_is_orphaned(self):
        self.tracker.write_text(
            self.text
            + "\n\n"
            + "\n\n".join(
                [
                    managed("777777", "ME", None, self.project),
                    managed("888888", "GONE", "BROKEN", self.project),
                    "**2026-10-01 [#999999] — untagged.**",
                ]
            ),
            encoding="utf-8",
        )
        rows = json.loads(self.cli("--orphaned", "--json"))["entries"]
        self.assertEqual(
            [(r["id"], r["owner"], r["status"]) for r in rows],
            [("444444", "GONE", "ENDED"), ("777777", None, "UNOWNED")],
        )
        self.assertIn("#777777 r3 UNOWNED", self.cli("--orphaned"))

    def test_more_ids_than_fit_have_exact_recovery_count(self):
        entries = [f"**2026-10-01 [session S{i} #{i:012x}] — title.**" for i in range(850)]
        entries.append("**2026-10-01 [session ME #aaaaaaaaaaaa] — mine.**")
        self.tracker.write_text("## Right now\n\n" + "\n\n".join(entries), encoding="utf-8")
        text = self.cli("--all")
        self.assertLessEqual(len(text.encode()), 6000)
        ids = re.findall(r"#([0-9a-f]{12})", text)
        self.assertEqual(ids[:2], ["aaaaaaaaaaaa", "000000000000"])
        self.assertEqual(len(ids), text.count("#"))
        self.assertIn(f"{len(entries) - len(ids)} omitted for size", text)
        self.assertIn("inflight brief --all --json", text)
        self.assertEqual(len(json.loads(self.cli("--all", "--json"))["entries"]), len(entries))

    def test_unicode_and_long_lineage_preserve_all_retrievable_ids(self):
        lineage = ["ME", *(f"ancestor-{i}" for i in range(40))]
        for i, sid in enumerate(lineage):
            record = {"session": sid, "started_at": i + 1, "parent": lineage[i - 1] if i else ""}
            if sid != lineage[-1]:
                record.update(ended_at=i + 2, end_reason="compression")
            (self.sessions / f"{sid}.json").write_text(json.dumps(record))
        text = "## Right now\n\n" + "\n\n".join(
            f"**2026-10-01 [session {'ME' if i >= 105 else f'S{i}'} #{i:06x}] — {'山' * 100}.** " + "界" * 3000
            for i in range(200)
        )
        self.tracker.write_text(text, encoding="utf-8")
        out = self.refresh(lineage[-1])
        self.assertLessEqual(len(out.encode()), 6000)
        ids = re.findall(r"#([0-9a-f]{6})", out)
        self.assertEqual(ids, [f"{i:06x}" for i in [*range(105, 200), *range(105)]])
        self.assertIn("山", out)
        self.assertNotIn("界", out)
        self.assertIn("inflight brief --all --json", out)


if __name__ == "__main__":
    unittest.main()
