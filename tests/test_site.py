"""Re-run the site example against a new local tracker, including the stale edit."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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
            process = subprocess.run(
                [ROOT / "blood" / "inflight", *args],
                cwd=home.name,
                env={
                    "PATH": os.environ["PATH"],
                    "HOME": home.name,
                    "INFLIGHT_HOME": home.name,
                    "HERMES_ROOT": home.name,
                    "INFLIGHT_SESSION_ID": sid,
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(process.returncode, expected, process.stderr or process.stdout)
            return (process.stderr if expected else process.stdout).strip()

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
        # Without its script the page shows the last step.
        last = example[-1]
        self.assertEqual(
            re.findall(r"<dt>([^<]+)</dt><dd[^>]*>([^<]+)</dd>", self.page),
            [
                ("Owner", last["owner"]),
                ("Revision", str(last["revision"])),
                ("Branch", last["evidence"]["branch"]),
                ("Next step", last["next_step"]),
            ],
        )

        def displayed(name):
            block = re.search(rf'<(?:pre|code) id="{name}">([^<]+)</', self.page)
            self.assertIsNotNone(block, name)
            return block[1].replace(old_id, new_id)

        cli(displayed("correction"))
        tracker = Path(home.name) / "inflight.md"
        before = tracker.read_bytes()
        found = json.loads(cli(displayed("search"), sid="reader"))
        self.assertFalse(found["ambiguous"])
        (hit,) = found["entries"]
        self.assertEqual(hit["id"], new_id)
        self.assertEqual(hit["reason"], "correction")
        self.assertFalse(hit["next_step"])
        self.assertFalse(hit["mine"])
        current = json.loads(cli(displayed("inspect"), sid="reader"))
        self.assertEqual(current["revision"], last["revision"] + 1)
        self.assertEqual(current["owner"], last["owner"])
        self.assertEqual(current["next_step"], last["next_step"])
        self.assertEqual(current["pending"], hit["pending"])
        self.assertEqual(current["continuity"]["receipts"], {})
        for name, row in (("match", hit), ("latest", current)):
            fields = json.loads(displayed(name))
            self.assertEqual(fields, {key: row[key] for key in fields})
        self.assertEqual(tracker.read_bytes(), before)

    def test_setup(self):
        clone = "git clone https://github.com/scubamount/agent-inflight.git"
        for source in (self.page, (ROOT / "README.md").read_text(encoding="utf-8")):
            self.assertIn(clone, source)
            self.assertRegex(source, r"\ncd agent-inflight\b(?!-)")
            self.assertNotRegex(source, r"native-integrations-site|--branch")
        self.assertEqual(
            re.findall(r'<article class="host" data-name="([^"]+)"', self.page),
            ["Claude Code", "Codex", "Hermes", "CLI"],
        )
        self.assertIn("/blob/main/docs/install.md", self.page)

    def test_destinations(self):
        for target in re.findall(r'href="([^"]+)"', self.page):
            if target.startswith("#"):
                self.assertIn(f'id="{target[1:]}"', self.page)
            elif "/blob/" in target:
                root = "https://github.com/scubamount/agent-inflight/blob/main/"
                self.assertTrue(target.startswith(root), target)
                self.assertTrue((ROOT / target[len(root) :]).is_file(), target)
            elif ":" not in target:
                self.assertTrue((ROOT / "docs" / target).is_file(), target)

    def test_identity(self):
        """Every finished asset matches its checksum and the page opens without a network."""
        docs = ROOT / "docs"
        record = json.loads((docs / "flame-carbon.json").read_text(encoding="utf-8"))
        self.assertEqual(record["project"], "agent-inflight")
        files = {
            path.relative_to(ROOT).as_posix()
            for path in docs.rglob("*")
            if path.suffix in {".html", ".css", ".js", ".png", ".svg", ".woff2", ".txt"}
        }
        self.assertEqual(files, set(record["sha256"]))
        for name, digest in record["sha256"].items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)

        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        for family, name in (("Host Grotesk", "host-grotesk"), ("Martian Mono", "martian-mono")):
            self.assertIn(f"@font-face{{font-family:{family};src:url(fonts/{name}.woff2)", self.page)
            self.assertIn(f"docs/fonts/{name}.woff2", files)
            self.assertIn(f"docs/fonts/{family.replace(' ', '')}-OFL.txt", files)
            self.assertIn(family, notice)

        for target in re.findall(r'(?:src="|url\("?)([^")]+)', self.page):
            if target.startswith("#"):
                self.assertIn(f'id="{target[1:]}"', self.page)
            else:
                self.assertTrue((ROOT / "docs" / target).is_file(), target)
        style = re.search(r"<style>(.*?)</style>", self.page, re.S)
        self.assertIsNotNone(style)
        # The last one is carbon: a print has it under words, and a flag has it for blue.
        tokens = {"#12181B", "#1B2327", "#232C31", "#EFEBDD", "#C3C0B5", "#FF7839", "#969488", "#50534F", "#3D474D"}
        self.assertEqual(set(re.findall(r":\s*(#[0-9A-F]{3,8})\b", style[1].upper())), tokens)
        self.assertNotRegex(self.page, r'(?:fill|stroke|color)="#')
        self.assertIn('<meta name="theme-color" content="#12181B">', self.page)

    def test_preview(self):
        """The picture of the link preview is named by its content, so a new picture has a new address."""
        site = r"https://scubamount\.github\.io/agent-inflight/"
        names = re.findall(rf'(?:og|twitter):image" content="{site}([^"]+)"', self.page)
        picture = (ROOT / "docs" / "share.png").read_bytes()
        self.assertEqual(names, [f"share-{hashlib.sha256(picture).hexdigest()[:12]}.png"] * 2)
        self.assertEqual((ROOT / "docs" / names[0]).read_bytes(), picture)

    def test_flags(self):
        """The first screen spells the name once in signal flags, drawn with the paths of the shared alphabet."""
        alphabet = json.loads((ROOT / "tests" / "flags.json").read_text(encoding="utf-8"))["flags"]
        hoist = re.findall(r'<p class="hoist" aria-hidden="true">(.*?)</p>', self.page)
        self.assertEqual(len(hoist), 1)
        letters = re.findall(r'<use href="#flag-(\w)"/>', hoist[0])
        self.assertEqual("".join(letters), "agentinflight")
        for letter in set(letters):
            symbol = re.search(rf'<symbol id="flag-{letter}" viewBox="0 0 8 8">(.*?)</symbol>', self.page)
            self.assertIsNotNone(symbol, letter)
            paths = [list(path) for path in re.findall(r'<path class="(\w)" d="([^"]+)"/>', symbol[1])]
            self.assertEqual(paths, alphabet[letter.upper()], letter)

    def test_mark(self):
        """The handoff sign identifies the current project in the footer."""
        self.assertRegex(self.page, r'aria-current="page"><img src="signs/agent-inflight\.svg"[^>]*>Agent Inflight</a>')

    def test_last_screen(self):
        """The page ends with the name and one sign for each project, and with no other words."""
        end = re.search(
            r'</section>\s*<section class="sc-end\b.*?</section>\s*</main>\s*<footer class="sc-stop">', self.page, re.S
        )
        self.assertIsNotNone(end)
        links = re.findall(r'<a href="([^"]+)"( aria-current="page")?><img src="signs/[^"]+"[^>]*>([^<]+)</a>', end[0])
        self.assertEqual(
            links,
            [
                ("https://scubaos.pages.dev/", "", "Scuba OS"),
                ("https://scubamount.github.io/scubadive/", "", "Scubadive"),
                ("https://scubamount.github.io/agent-inflight/", ' aria-current="page"', "Agent Inflight"),
                ("https://github.com/scubamount/scuba-replay", "", "Scuba Replay"),
                ("https://github.com/scubamount/scuba-filter", "", "Scuba Filter"),
                ("https://github.com/scubamount/model-mesh", "", "Model Mesh"),
            ],
        )
        words = re.sub(r"<[^>]+>|\s+", " ", end[0]).split()
        self.assertEqual(" ".join(words), "Agent Inflight " + " ".join(name for _, _, name in links))


if __name__ == "__main__":
    unittest.main()
