"""Re-run the site example against a new local tracker, including the stale edit."""
import json
import re
import shlex
import tempfile
import unittest
from pathlib import Path

from test_derived import ROOT, run


class Site(unittest.TestCase):
    def setUp(self):
        page = ROOT / "docs" / "index.html"
        self.assertTrue(page.is_file(), "missing handoff page")
        self.page = page.read_text(encoding="utf-8")

    def test_replay(self):
        match = re.search(r'<script id="replay" type="application/json">(.*?)</script>', self.page, re.S)
        self.assertIsNotNone(match)
        example = json.loads(match[1])
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)

        def cli(command, expected=0, sid="build-7"):
            binary, *args = shlex.split(command)
            self.assertEqual(binary, "inflight")
            code, text = run(Path(home.name), *args, sid=sid)
            self.assertEqual(code, expected, text)
            return text.strip()

        cli("inflight init")
        created = json.loads(cli(example[0]["command"]))
        new_id = created["id"]
        old_id = example[0]["id"]
        self.assertEqual(created, json.loads(example[0]["result"].replace(old_id, new_id)))
        for index, step in enumerate(example):
            if index:
                actual = cli(step["command"].replace(old_id, new_id), 1 if index == 2 else 0)
                self.assertEqual(actual, step["result"].replace(old_id, new_id))
            entry = json.loads(cli(f"inflight show {new_id} --json", sid="review-3"))
            self.assertEqual(entry["id"], new_id)
            for key in ("revision", "owner", "creator", "next_step", "evidence"):
                self.assertEqual(entry[key], step[key])
        self.assertEqual(len(example), 3)

    def test_preview_setup(self):
        branch = "feat/native-integrations-site"
        clone = f"git clone --branch {branch} --single-branch https://github.com/scubamount/agent-inflight.git agent-inflight-preview"
        for source in (self.page, (ROOT / "README.md").read_text(encoding="utf-8")):
            self.assertIn(clone, source)
            self.assertIn("cd agent-inflight-preview", source)
        self.assertEqual(re.findall(r'<article class="host" data-name="([^"]+)"', self.page),
                         ["CLI", "Claude Code", "Codex", "Hermes"])
        self.assertNotIn("/blob/main/", self.page)
        self.assertIn(f"/blob/{branch}/docs/install.md", self.page)

    def test_destinations(self):
        for target in re.findall(r'href="([^"]+)"', self.page):
            if target.startswith("#"):
                self.assertIn(f'id="{target[1:]}"', self.page)
            elif "/blob/" in target:
                root = "https://github.com/scubamount/agent-inflight/blob/feat/native-integrations-site/"
                self.assertTrue(target.startswith(root), target)
                self.assertTrue((ROOT / target[len(root):]).is_file(), target)
            elif ":" not in target:
                self.assertTrue((ROOT / "docs" / target).is_file(), target)


if __name__ == "__main__":
    unittest.main()
