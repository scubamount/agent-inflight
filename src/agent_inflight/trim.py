"""Keep the inflight file bounded.

The brief is scoped and bounded at render time. A v2 item may be paused
when stale but remains available for claim until explicitly closed. Legacy
entries retain their paused-age and budget eviction rules. Per-owner
activity keeps only the newest item fresh; explicit updates count too.

Nothing is deleted. Archived text lands in inflight-archive/inflight-<stamp>.md
next to the file. Idempotent: a second run over its own output is a no-op and
writes no archive. Default is a dry run; it prints what would change.

If the file changes between read and write (another session saved it), the
write is refused with exit 3; re-run.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import brief, core, paths, progress, safety, work

DEFAULT_DAYS = 7
DEFAULT_MAX_BYTES = 64_000  # soft cap on the file; sessions read the brief, not the file
DEFAULT_MAX_LINES = 200
DEFAULT_MIN_ENTRIES = 3
DEFAULT_STALE_DAYS = 3
DEFAULT_DONE_GRACE_DAYS = 1
DEFAULT_PAUSED_DAYS = 7


@dataclass
class Plan:
    text: str
    archived: List[str] = field(default_factory=list)
    paused: List[str] = field(default_factory=list)  # heads newly marked paused


def _order(e: "core.Entry", i: int):
    """Budget eviction order: done < paused < active; oldest first within a class;
    on a tie the one lower in the file goes first (writers prepend)."""
    lc = progress.lifecycle(e.text)
    rank = {"done": 0, "paused": 1}.get(lc.state, 2)
    when = (lc.since if lc.state == "paused" and lc.since else None) or e.date or date.min
    return (rank, when, -i)


def plan(text: str, today: date, days: int, max_bytes: int, max_lines: int, min_entries: int, *,
         stale_days: int = DEFAULT_STALE_DAYS, done_grace_days: int = DEFAULT_DONE_GRACE_DAYS,
         paused_days: int = DEFAULT_PAUSED_DAYS, activity: Optional[Dict[str, float]] = None) -> Plan:
    """Pure function; no I/O. `activity` maps session id -> last activity (epoch s)."""
    cutoff = today - timedelta(days=days)
    done_cutoff = today - timedelta(days=done_grace_days)
    paused_cutoff = today - timedelta(days=paused_days)
    activity = activity or {}
    sections = core.parse(text)
    out = Plan(text)
    seen_rn = False
    kept_sections: List[core.Section] = []

    for s in sections:
        if s.is_right_now and not seen_rn:
            seen_rn = True
            keep: List[Tuple[int, core.Entry]] = []
            # A session's activity vouches for its NEWEST open entry only. A
            # long-lived session that logs a fresh entry per milestone otherwise
            # keeps every older one "touched" forever: 25 entries from one 5-day
            # session sat active in the brief, none ever paused.
            lead: Dict[str, int] = {}
            records = [work.read(e) for e in s.entries]
            dates = [item.updated or e.date for item, e in zip(records, s.entries)]
            for i, e in enumerate(s.entries):
                owner = records[i].owner
                if owner and progress.lifecycle(e.text).state != "done":
                    j = lead.get(owner)
                    if j is None or (dates[i] or date.min) > (dates[j] or date.min):
                        lead[owner] = i

            lead_act: Dict[int, Optional[float]] = {i: activity.get(sess) for sess, i in lead.items()}

            for i, e in enumerate(s.entries):
                lc = progress.lifecycle(e.text)
                if records[i].invalid or lc.invalid:
                    keep.append((i, e))
                    continue
                if lc.state == "done":
                    if (lc.since or e.date or date.min) < done_cutoff:
                        out.archived.append(e.text)
                        continue
                elif lc.state == "paused":
                    touched = progress.last_touched(dates[i], lead_act.get(i))
                    if (not records[i].managed and paused_days > 0 and lc.since and lc.since < paused_cutoff
                            and (touched or date.min) < paused_cutoff):
                        out.archived.append(e.text)  # paused this long is abandoned; `inflight log` finds it
                        continue
                elif lc.state == "active":
                    touched = progress.last_touched(dates[i], lead_act.get(i))
                    new_text, changed = progress.reconcile_stale(e.text, touched, today, stale_days)
                    if changed:
                        e = core.Entry(new_text)
                        out.paused.append(e.head)
                keep.append((i, e))

            def size(items, s=s, records=records):
                sec = core.Section(s.header, s.lead, [e for _, e in items])
                r = sec.render()
                return len(r.encode()), r.count("\n"), brief.headlines_bytes(
                    [e for i, e in items if not records[i].managed])

            live = [x for x in keep if progress.lifecycle(x[1].text).state != "done"]
            newest = sorted(live, key=lambda x: (x[1].date or date.min, -x[0]))
            protected = {i for i, _ in newest[-min_entries:]} if min_entries > 0 else set()
            # A global display budget must not evict managed work from a
            # different project. The renderer bounds what the agent sees.
            protected.update(i for i, e in live if records[i].managed or progress.lifecycle(e.text).invalid)
            evictable = sorted((x for x in keep if x[0] not in protected), key=lambda x: _order(x[1], x[0]))
            b, n, h = size(keep)
            while (b > max_bytes or n > max_lines or h > brief.HEADLINES_MAX_BYTES) and evictable:
                victim = evictable.pop(0)
                keep.remove(victim)
                out.archived.append(victim[1].text)
                b, n, h = size(keep)
            keep.sort(key=lambda x: x[0])
            kept_sections.append(core.Section(s.header, s.lead, [e for _, e in keep]))
            continue

        if s.header == "":
            kept_sections.append(s)
        elif s.is_right_now:
            out.archived.append(s.render().rstrip())
        else:
            d = core.parse_date(s.header) or core.parse_date(s.render()[:400])
            if d is not None and d >= cutoff:
                kept_sections.append(s)
            else:
                out.archived.append(s.render().rstrip())

    out.text = core.render(kept_sections)
    return out


def session_activity(text: str) -> Dict[str, float]:
    """Last activity per tagged session, from the session backend (read-only).
    Empty without a backend: staleness then runs on head dates alone."""
    from . import sessions
    be = sessions.backend()
    if be is None:
        return {}
    rn = core.right_now(core.parse(text))
    acts: Dict[str, float] = {}
    for e in (rn.entries if rn else []):
        owner = work.read(e).owner
        if owner and owner not in acts:
            info = be.lookup(owner)
            if info and info.get("last_activity_at"):
                acts[owner] = float(info["last_activity_at"])
    return acts


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="inflight trim", description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--days", type=int, default=paths.env_int("INFLIGHT_DAYS", DEFAULT_DAYS))
    ap.add_argument("--max-bytes", type=int, default=paths.env_int("INFLIGHT_MAX_BYTES", DEFAULT_MAX_BYTES))
    ap.add_argument("--max-lines", type=int, default=paths.env_int("INFLIGHT_MAX_LINES", DEFAULT_MAX_LINES))
    ap.add_argument("--min-entries", type=int, default=paths.env_int("INFLIGHT_MIN_ENTRIES", DEFAULT_MIN_ENTRIES))
    ap.add_argument("--stale-days", type=int, default=paths.env_int("INFLIGHT_STALE_DAYS", DEFAULT_STALE_DAYS))
    ap.add_argument("--paused-days", type=int, default=paths.env_int("INFLIGHT_PAUSED_DAYS", DEFAULT_PAUSED_DAYS),
                    help=f"archive entries paused longer than this (default {DEFAULT_PAUSED_DAYS}; 0 = never)")
    ap.add_argument("--done-grace-days", type=int,
                    default=paths.env_int("INFLIGHT_DONE_GRACE_DAYS", DEFAULT_DONE_GRACE_DAYS))
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    ap.add_argument("--dry-run", action="store_true", help="the default; accepted for clarity (overrides --apply)")
    ap.add_argument("--file", "--path", dest="file", type=Path, default=None)
    ap.add_argument("--today", help=argparse.SUPPRESS)  # tests pin the clock
    args = ap.parse_args(argv)
    if args.dry_run:
        args.apply = False

    path = (args.file or paths.inflight_file()).expanduser()
    if not path.exists():
        print(f"no inflight file at {path}")
        return 0

    before_stat = path.stat()
    original = path.read_text(encoding="utf-8")
    today = date.fromisoformat(args.today) if args.today else date.today()
    p = plan(original, today, args.days, args.max_bytes, args.max_lines, args.min_entries,
             stale_days=args.stale_days, done_grace_days=args.done_grace_days,
             paused_days=args.paused_days, activity=session_activity(original))
    new_text, archived = p.text, p.archived

    before_b, after_b = len(original.encode()), len(new_text.encode())
    print(f"{path}: {before_b:,}B (~{before_b // 4:,} tok) -> {after_b:,}B (~{after_b // 4:,} tok)")
    for h in p.paused:
        print(f"  pause (stale {args.stale_days}d+): {core.Entry(h).label[:100]}")
    for a in archived:
        print(f"  archive: {core.Entry(a).label[:100]}")
    print(f"{len(p.paused)} entr{'y' if len(p.paused) == 1 else 'ies'} to pause, {len(archived)} block(s) to archive")
    if not archived and new_text == original:
        print("already trimmed — nothing to do")
        return 0
    if not args.apply:
        print("(dry run — pass --apply to write)")
        return 0

    try:
        with safety.locked(path):
            now = path.stat()
            if (now.st_mtime_ns, now.st_size) != (before_stat.st_mtime_ns, before_stat.st_size):
                print(f"REFUSED: {path} changed while trimming (another session wrote it); re-run",
                      file=sys.stderr)
                return 3
            if archived:
                adir = paths.archive_dir(path)
                safety.ensure_private_dir(adir)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                body = (f"# Archived from {path.name} on {datetime.now():%Y-%m-%d %H:%M}\n\n"
                        + "\n\n".join(archived) + "\n")
                n = 0
                while True:
                    dest = adir / (f"inflight-{stamp}.md" if n == 0 else f"inflight-{stamp}-{n}.md")
                    try:
                        safety.create_private(dest, body)
                        break
                    except FileExistsError:
                        n += 1
                print(f"archived -> {dest}")
            safety.write_private(path, new_text)
    except safety.LockTimeout as e:
        print(f"REFUSED: {e}; re-run", file=sys.stderr)
        return 3
    print(f"wrote {path}")
    return 0
