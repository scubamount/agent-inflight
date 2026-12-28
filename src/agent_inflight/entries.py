"""Tracker commands. All ownership decisions are made under the writer lock."""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import brief, core, paths, progress, safety, sessions, state, trim, work

TEMPLATE = (Path(__file__).resolve().parent / "template.md")


def init_main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="inflight init", description="Create the inflight file if missing.")
    ap.add_argument("--file", type=Path, default=None)
    args = ap.parse_args(argv)
    path = (args.file or paths.inflight_file()).expanduser()
    print(f"created {path}" if _init(path) else f"{path} exists, left alone")
    return 0


def _init(path: Path) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        safety.create_private(path, TEMPLATE.read_text(encoding="utf-8"))
    except FileExistsError:
        return False
    return True


def _work_options(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--repo", help="path inside the Git checkout (add defaults to cwd)")
    ap.add_argument("--next", dest="next_step", help="next concrete action; empty clears")
    ap.add_argument("--evidence", action="append", default=[], metavar="NAME=VALUE",
                    help="record a reference, e.g. commit=abc1234; NAME= clears it")


def _fields(args: argparse.Namespace, ap: argparse.ArgumentParser, *, adding: bool = False) -> dict:
    values: dict = {}
    if adding or args.repo is not None:
        repo = state.repo_root(os.getcwd() if args.repo is None else args.repo)
        if args.repo is not None and not repo:
            ap.error("--repo must name a Git checkout")
        values["repo"] = repo
    if args.next_step is not None:
        values["next_step"] = args.next_step.strip()
    if not adding and args.summary is not None:
        values["summary"] = args.summary.strip()
    evidence = {}
    for pair in args.evidence:
        key, sep, value = pair.partition("=")
        if not sep or not work.KEY.fullmatch(key):
            ap.error("use --evidence name=value (lowercase name)")
        evidence[key] = value.strip()
    if evidence:
        values["evidence"] = evidence
    if not values:
        ap.error("provide --state, --next, --repo or --evidence")
    for text in [v for v in values.values() if isinstance(v, str)] + list(evidence.values()):
        if "\n" in text or "\r" in text or "\0" in text:
            ap.exit(4, "REFUSED: work fields must fit on one line\n")
        if safety.secret_kinds(text):
            ap.exit(5, "REFUSED: credential-like work field\n")
    return values


def _amend(item: work.Work, fields: dict) -> work.Work:
    evidence = {**item.evidence, **fields.get("evidence", {})}
    return replace(item, **{**fields, "evidence": {k: v for k, v in evidence.items() if v}})


def add_main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="inflight add",
        description="Prepend a dated, session-tagged entry to `## Right now`. "
                    "Text from args, or stdin when no args.")
    ap.add_argument("headline", nargs="?", help="bolded one-line state, e.g. 'foo: committed, NOT pushed'")
    ap.add_argument("body", nargs="?", default="", help="optional detail after the headline")
    ap.add_argument("--file", type=Path, default=None)
    ap.add_argument("--session", default=None, help="override the session id")
    ap.add_argument("--json", action="store_true", help="print the new work handle as JSON")
    _work_options(ap)
    ap.add_argument("--force", action="store_true",
                    help="write even if the text looks like a credential (false positive)")
    ap.add_argument("--supersedes", action="append", default=[], metavar="ID",
                    help="this session's open entry that the new one replaces: marked done in the same "
                         "write (repeatable). Update state this way instead of piling up entries.")
    args = ap.parse_args(argv)

    headline = args.headline
    body = args.body
    if headline is None:
        raw = sys.stdin.read().strip()
        if not raw:
            ap.error("no headline given")
        headline, _, body = raw.partition("\n")
    headline = headline.strip().strip("*").strip()
    if not headline:
        ap.error("no headline given")
    if not headline.endswith((".", "!", "?")):
        headline += "."
    problems = safety.headline_problems(headline) + safety.body_problems(body or "")
    if any(ln.startswith(work.PREFIX) for ln in body.splitlines()):
        problems.append("reserved work metadata in body")
    if problems:
        print("REFUSED: " + "; ".join(problems) + " (would forge or corrupt an entry)", file=sys.stderr)
        return 4
    kinds = safety.secret_kinds(f"{headline}\n{body or ''}")
    if kinds and not args.force:
        print(f"REFUSED: text looks like a credential ({', '.join(kinds)}). Never put secrets in the "
              "tracker; rotate it if real. False positive: re-run with --force.", file=sys.stderr)
        return 5

    sid = args.session if args.session is not None else paths.session_id()
    if sid and (not state.valid_sid(sid) or safety.secret_kinds(sid)):
        ap.exit(4, "REFUSED: invalid session id\n")
    item = _amend(work.Work(sid or None), _fields(args, ap, adding=True))
    path = (args.file or paths.inflight_file()).expanduser()
    now_local = datetime.now()
    stamp = now_local.strftime("%Y-%m-%d %H:%M")
    old_ids = [core.normalize_id(x) for x in args.supersedes]
    if old_ids and not sid:
        print("REFUSED: --supersedes needs a session id (it only closes this session's own entries)", file=sys.stderr)
        return 4

    from . import history
    backend = sessions.backend(plugins=False) if old_ids else None

    path.parent.mkdir(parents=True, exist_ok=True)
    # Prepending doesn't depend on what's below, so a write that races us
    # (an editor that ignores the lock) is retried, not refused.
    try:
        with safety.locked(path):
            _init(path)
            archived_ids = history.ids(path)
            for _attempt in range(3):
                before = path.stat()
                sections = core.parse(path.read_text(encoding="utf-8"))
                taken = {e.id for s in sections for e in s.entries if e.id} | archived_ids
                eid = core.new_id(taken)
                tag = f" [session {sid} #{eid}]" if sid else f" [#{eid}]"
                entry = core.Entry(f"**{stamp}{tag} — {headline}**" + (f" {body.strip()}" if body.strip() else ""))
                entry.text = work.write(entry, item, now_local.date())
                rn = core.right_now(sections)
                if rn is None:
                    rn = core.Section(core.RIGHT_NOW)
                    idx = 1 if sections and sections[0].header == "" else 0
                    sections.insert(idx, rn)
                for oid in dict.fromkeys(old_ids):
                    hits = [e for e in rn.entries if e.id == oid]
                    prior = work.read(hits[0]) if len(hits) == 1 else None
                    if (not prior or prior.invalid or not work.owns(prior.owner, sid, backend)
                            or progress.lifecycle(hits[0].text).state == "done"):
                        print(f"REFUSED: --supersedes {oid}: no open entry of this session ({sid}) has that id; "
                              "nothing written", file=sys.stderr)
                        return 1
                    old = hits[0]
                    old.text = work.write(old, prior, now_local.date()) + f"\nsuperseded by #{eid}"
                    old.text = progress.set_status(old.text, "done", now_local.date())
                rn.entries.insert(0, entry)
                now = path.stat()
                if (now.st_mtime_ns, now.st_size) == (before.st_mtime_ns, before.st_size):
                    safety.write_private(path, core.render(sections))
                    break
            else:
                print("REFUSED: file kept changing while writing; re-run", file=sys.stderr)
                return 3
    except safety.LockTimeout as e:
        print(f"REFUSED: {e}; re-run", file=sys.stderr)
        return 3
    if kinds:  # --force over a credential match: audit trail, kinds + id only, never the text
        state.log("secret-force", event="add", session=sid or None, entry_id=eid, kinds=kinds)
    if args.json:
        print(json.dumps({"id": eid, "creator": sid or None, "owner": sid or None, "revision": 1}))
        return 0
    print(f"added #{eid} to {path}: {entry.head[:120]}" if not kinds else f"added #{eid} to {path}")
    if not sid:
        print("note: untagged creator; work is unowned until claimed")
    return 0


def match(entries: "List[core.Entry]", needle: str) -> List[int]:
    """Indexes of entries matching `needle`: an exact entry id (`a1b2c3` or
    `#a1b2c3`) wins outright; otherwise a case-insensitive substring of the
    head (session id, date, headline words)."""
    n = core.normalize_id(needle)
    by_id = [i for i, e in enumerate(entries) if e.id and e.id == n]
    if by_id:
        return by_id
    low = needle.strip().lower()
    return [i for i, e in enumerate(entries) if low and low in e.head.lower()]


def work_main(action: str, argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"inflight {action}")
    ap.add_argument("id", help="exact work id; claim also accepts unique words for a legacy entry without an id")
    ap.add_argument("--file", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--if-revision", type=int, help="refuse a stale update")
    if action == "claim":
        ap.add_argument("--from", dest="expected", help="confirm a verified idle or unknown owner by id")
    elif action == "handoff":
        ap.add_argument("--to", dest="target", required=True, help="receiving session id")
    elif action == "update":
        ap.add_argument("--state", dest="summary", help="current state, not a lifecycle change")
        _work_options(ap)
    args = ap.parse_args(argv)
    fields = _fields(args, ap) if action == "update" else {}
    sid = paths.session_id()
    backend = sessions.backend()

    def change(e: core.Entry, item: work.Work) -> str:
        if args.if_revision is not None and args.if_revision != item.revision:
            raise ValueError(f"revision changed (now {item.revision}); inspect the entry again")
        result = work.transition(e, item, action, sid, backend, target=getattr(args, "target", None),
                                 expected=getattr(args, "expected", None))
        if fields:
            if "repo" in fields and "audit: " in e.head and item.repo != fields["repo"]:
                raise ValueError("audit work cannot change repositories")
            result = _amend(result, fields)
        if result == item and item.managed and progress.lifecycle(e.text).state == "active":
            return e.text
        today = date.today()
        return progress.set_status(work.write(e, result, today), "active", today)

    return edit_one(args.file, args.id, args.dry_run, action, f"{action} OK", change, exact=True)


def _lifecycle_change(e: core.Entry, item: work.Work, change: Callable[[str], str], today: date) -> str:
    sid = paths.session_id()
    if sid and not work.owns(item.owner, sid, sessions.backend() if item.owner != sid else None):
        raise ValueError("not your work; claim it first")
    if not sid and item.managed and item.owner:
        raise ValueError("set INFLIGHT_SESSION_ID to the owning session")
    text = change(e.text)
    if text == e.text or not item.managed:
        return text
    return work.write(core.Entry(text), item, today)


def done_main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="inflight done",
        description="Mark one `## Right now` entry done (or reopen it). Trim archives done entries "
                    "after the grace period. Exit 0 written, 1 no match, 2 ambiguous, 3 file changed.")
    ap.add_argument("match", help="entry id (a1b2c3), or a substring of the head: session id, date, headline words")
    ap.add_argument("--reopen", action="store_true", help="remove the status line (back to active)")
    ap.add_argument("--dry-run", action="store_true", help="print the change, write nothing")
    ap.add_argument("--file", type=Path, default=None)
    ap.add_argument("--today", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    state = "active" if args.reopen else "done"
    return edit_one(args.file, args.match, args.dry_run, f"mark {state}", f"marked {state}",
                    lambda e, item: _lifecycle_change(e, item, lambda t: progress.set_status(t, state, today), today))


def wait_main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="inflight wait",
        description="Say who or what one `## Right now` entry is waiting on (a person, a vendor, CI). "
                    "Every session's brief shows it. Nothing polls it; clear it with --clear. "
                    "Exit 0 written, 1 no match, 2 ambiguous, 3 file changed.")
    ap.add_argument("match", help="entry id (a1b2c3), or a substring of the head")
    ap.add_argument("on", nargs="?", default="", help="who or what, e.g. \"a user decision\", \"vendor support\"")
    ap.add_argument("--clear", action="store_true", help="remove the `waiting on:` line")
    ap.add_argument("--dry-run", action="store_true", help="print the change, write nothing")
    ap.add_argument("--file", type=Path, default=None)
    args = ap.parse_args(argv)
    on = "" if args.clear else " ".join(args.on.split())
    if not on and not args.clear:
        ap.error("say what it is waiting on, or pass --clear")
    problems = safety.body_problems(on) + (["contains a newline"] if "\n" in args.on else [])
    if problems:
        print("REFUSED: " + "; ".join(problems), file=sys.stderr)
        return 4
    if safety.secret_kinds(on):
        print("REFUSED: text looks like a credential; never put secrets in the tracker", file=sys.stderr)
        return 5
    return edit_one(args.file, args.match, args.dry_run, "clear waiting on" if args.clear else f"set waiting on {on!r}",
                    "cleared waiting on" if args.clear else f"waiting on {on!r}",
                    lambda e, item: _lifecycle_change(e, item, lambda t: progress.set_waiting(t, on), date.today()))


def edit_one(file: Optional[Path], needle: str, dry_run: bool, verb: str, past: str,
             change: Callable[[core.Entry, work.Work], str], *, exact: bool = False) -> int:
    """Apply `change` to the one `## Right now` entry `needle` matches, under the lock."""
    path = (file or paths.inflight_file()).expanduser()
    if not path.is_file():
        print(f"{path} not found (run `inflight init`)", file=sys.stderr)
        return 1
    try:
        with safety.locked(path):
            return _edit_locked(path, needle, dry_run, verb, past, change, exact)
    except safety.LockTimeout as e:
        print(f"REFUSED: {e}; re-run", file=sys.stderr)
        return 3


def _edit_locked(path: Path, needle: str, dry_run: bool, verb: str, past: str,
                 change: Callable[[core.Entry, work.Work], str], exact: bool) -> int:
    before = path.stat()
    sections = core.parse(path.read_text(encoding="utf-8"))
    rn = core.right_now(sections)
    hits = match(rn.entries, needle) if rn else []
    if exact and rn:
        hits = [i for i in hits if rn.entries[i].id == core.normalize_id(needle)
                or (verb == "claim" and rn.entries[i].id is None)]
    if rn is None or not hits:
        from . import history
        hint = history.archived_hint(path, needle)
        print(f"no entry in `## Right now` matches {needle!r}" + (f"; {hint}" if hint else ""), file=sys.stderr)
        return 1
    if len(hits) > 1:
        print(f"{len(hits)} entries match {needle!r}; use the entry id or more words:", file=sys.stderr)
        for i in hits:
            e = rn.entries[i]
            print(f"  #{e.id or '------'}  {e.label[:100]}", file=sys.stderr)
        return 2
    e = rn.entries[hits[0]]
    if exact and not e.id:
        from . import history
        taken = history.ids(path) | {x.id for s in sections for x in s.entries if x.id}
        eid = core.new_id(taken)
        tag = core.TAG_RE.search(e.head)
        if tag:
            pos = tag.end() - 1
            e.text = f"{e.text[:pos]} #{eid}{e.text[pos:]}"
        else:
            e.text = core.ENTRY_DATE_HEAD.sub(lambda m: f"{m[0]} [#{eid}]", e.text, count=1)
    item = work.read(e)
    if item.invalid:
        print("REFUSED: damaged inflight: line; repair the tracker first", file=sys.stderr)
        return 1
    try:
        new_text = change(e, item)
    except ValueError as err:
        print(f"REFUSED: {err}", file=sys.stderr)
        return 1
    label = e.label[:100]
    if new_text == e.text:
        print(f"unchanged (already so): {label}")
        return 0
    if dry_run:
        print(f"would {verb}: {label}")
        return 0
    e.text = new_text
    now = path.stat()
    if (now.st_mtime_ns, now.st_size) != (before.st_mtime_ns, before.st_size):
        print("REFUSED: file changed while writing; re-run", file=sys.stderr)
        return 3
    safety.write_private(path, core.render(sections))
    if exact:
        updated = work.read(e)
        print(f"{past}: #{e.id} revision {updated.revision}, owner {updated.owner or 'unowned'}")
    else:
        print(f"{past}: {label}")
    return 0


def lint(text: str, max_bytes: int = trim.DEFAULT_MAX_BYTES) -> Tuple[str, List[str]]:
    """(summary line, findings) for one tracker text. Shared by `inflight check`
    and the Hermes plugin, so both report the same thing."""
    sections = core.parse(text)
    findings: List[str] = []
    rns = [s for s in sections if s.is_right_now]
    if not rns:
        findings.append("no `## Right now` section")
    if len(rns) > 1:
        findings.append(f"{len(rns)} `## Right now` sections (stale copy; `inflight trim --apply` archives it)")
    size = len(text.encode())
    if size > max_bytes:
        findings.append(f"{size:,}B over budget {max_bytes:,}B (`inflight trim --apply`)")
    summary = f"{size:,}B (~{size // 4:,} tok)"
    if rns:
        entries = rns[0].entries
        seen = set()
        legacy = []
        for e in entries:
            if e.id and e.id in seen:
                findings.append(f"duplicate work id #{e.id}")
            seen.add(e.id)
            item = work.read(e)
            if item.invalid:
                findings.append(f"#{e.id or 'untagged'}: invalid inflight: metadata")
            elif not item.managed:
                legacy.append(e)
            if progress.lifecycle(e.text).invalid:
                findings.append(f"#{e.id or 'untagged'}: invalid status date")
        hb = brief.headlines_bytes(legacy)
        if hb > brief.HEADLINES_MAX_BYTES:
            findings.append(f"headlines {hb:,}B over the brief's budget {brief.HEADLINES_MAX_BYTES:,}B: "
                            "sessions would not see every entry (`inflight done` finished work, or "
                            "`inflight trim --apply`)")
        summary += f", legacy headlines {hb:,}B of {brief.HEADLINES_MAX_BYTES:,}B"
        undated = sum(1 for e in entries if e.date is None)
        untagged = sum(1 for e in entries if not e.session)
        literal = sum(1 for e in entries if core.LITERAL_TAG_RE.search(e.head))
        stray = sum(1 for line in rns[0].lead.split("\n") if line.startswith("**"))
        if stray:
            findings.append(f"{stray} bold line(s) before the first dated entry (not an entry; "
                            "start entries with `**YYYY-MM-DD`)")
        if undated:
            findings.append(f"{undated} entr{'y' if undated == 1 else 'ies'} with no date in the head")
        if literal:
            findings.append(f"{literal} entr{'y' if literal == 1 else 'ies'} tagged with an unexpanded "
                            "variable (`[session $...]`); write entries with `inflight add`")
        leaky = [e for e in entries if safety.secret_kinds(e.text)]
        if leaky:
            kinds = sorted({k for e in leaky for k in safety.secret_kinds(e.text)})
            ids = ", ".join(f"#{e.id}" if e.id else e.head[:40] for e in leaky)
            findings.append(f"{len(leaky)} entr{'y' if len(leaky) == 1 else 'ies'} with credential-looking "
                            f"text ({', '.join(kinds)}): {ids}. Remove it and rotate the credential if real")
        summary = f"{len(entries)} entries, {untagged} untagged, " + summary
    return summary, findings


def interpreter_warning(tracker: Path) -> str:
    """Non-fatal: install-python.sh pinned a venv but this process runs another
    Python (e.g. bin/inflight-python called directly), so plugins installed in the
    venv are invisible here."""
    venv = tracker.parent / "inflight-state" / "venv"
    if not (venv / "bin" / "python").exists():
        return ""
    try:
        if Path(sys.prefix).resolve() == venv.resolve():
            return ""
    except OSError:
        return ""
    return (f"running {sys.executable}, not the pinned venv {venv}; backend plugins installed there "
            "are not visible (run `inflight` from PATH, or re-run install-python.sh)")


def check_main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="inflight check",
                                 description="Lint the file. Exit 1 on findings, 0 when clean.")
    ap.add_argument("--file", type=Path, default=None)
    ap.add_argument("--max-bytes", type=int, default=paths.env_int("INFLIGHT_MAX_BYTES", trim.DEFAULT_MAX_BYTES))
    args = ap.parse_args(argv)
    path = (args.file or paths.inflight_file()).expanduser()
    if not path.is_file():
        print(f"FAIL  {path} missing (run `inflight init`)")
        return 1
    summary, findings = lint(path.read_text(encoding="utf-8"), args.max_bytes)
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        findings.append(f"{path.name} is mode {mode:o}, readable by others (`chmod 600 {path}`)")
    warn = interpreter_warning(path)
    if warn:
        print(f"warn  {warn}")
    from . import audit
    for key, what, ign in (("ignore_branches", "branches", audit.ignore_branches()),
                           ("ignore_repos", "repos", audit.ignore_repos())):
        if ign:
            print(f"note  audit.{key} hides {what} matching: {', '.join(ign)}")
    print(summary)
    for f in findings:
        print(f"FAIL  {f}")
    if not findings:
        print("OK")
    return 1 if findings else 0
