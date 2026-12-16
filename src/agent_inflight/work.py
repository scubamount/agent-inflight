"""Work identity lives in the existing heading; ownership can move independently.

Only the line immediately below the heading is reserved. A legacy entry has
revision zero and is owned by its creator. Never rewrite a damaged record.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Dict, Optional

from . import core, paths, progress, safety, state

PREFIX = "inflight: "
KEY = re.compile(r"[a-z][a-z0-9_-]{0,31}")


@dataclass(frozen=True)
class Work:
    owner: Optional[str]
    repo: Optional[str] = None
    revision: int = 0
    updated: Optional[date] = None
    summary: str = ""
    next_step: str = ""
    evidence: Dict[str, str] = field(default_factory=dict)
    invalid: bool = False

    @property
    def managed(self) -> bool:
        return self.revision > 0 or self.invalid

    def fields(self) -> dict:
        return {"owner": self.owner, "repo": self.repo, "revision": self.revision,
                "updated": self.updated.isoformat() if self.updated else None,
                "summary": self.summary, "next_step": self.next_step, "evidence": self.evidence}


def project(repo: Optional[str]) -> Optional[str]:
    """Linked worktrees share a project, not a checkout or a collision scope."""
    if not repo:
        return None
    root = paths.canonical(repo)
    marker = Path(root) / ".git"
    if marker.is_file():
        try:
            with marker.open(encoding="utf-8") as f:
                line = f.readline(4096).strip()
            if line.startswith("gitdir: "):
                admin = Path(paths.canonical(str(marker.parent / line[8:])))
                if admin.parent.name == "worktrees" and admin.parent.parent.name == ".git":
                    return str(admin.parent.parent.parent)
        except (OSError, UnicodeError, ValueError):
            pass  # A moved or inaccessible checkout still has its own path.
    return root


def _plain(value: object) -> bool:
    return isinstance(value, str) and not any(c in value for c in "\r\n\0")


def read(e: core.Entry) -> Work:
    line = e.text.split("\n", 2)[1:2]
    if not line or not line[0].startswith(PREFIX):
        repo = None
        if "audit: " in e.head:
            match = re.search(r"^repo: (/[^\n\0]+)$", e.text, re.M)
            if match:
                repo = match[1]
        return Work(e.session, repo)
    try:
        data = json.loads(line[0][len(PREFIX):])
        if not isinstance(data, dict) or not {"owner", "revision", "updated"} <= data.keys():
            raise ValueError
        updated = date.fromisoformat(data.pop("updated"))
        record = Work(updated=updated, **data)
        if (type(record.revision) is not int or record.revision < 1 or "invalid" in data
                or (record.owner is not None and not state.valid_sid(record.owner))
                or (record.repo is not None and (not _plain(record.repo) or not record.repo.startswith("/")))
                or not _plain(record.summary) or not _plain(record.next_step)
                or not isinstance(record.evidence, dict)
                or any(not KEY.fullmatch(k) or not _plain(v) for k, v in record.evidence.items())):
            raise ValueError
        return record
    except (TypeError, ValueError, RecursionError):
        return Work(e.session, invalid=True)


def write(e: core.Entry, item: Work, today: date) -> str:
    if item.invalid:
        raise ValueError("invalid work metadata; repair the inflight: line first")
    data = replace(item, revision=item.revision + 1, updated=today).fields()
    compact = {k: v for k, v in data.items() if v or k == "owner"}
    line = PREFIX + json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
    head, _, body = e.text.partition("\n")
    if body.startswith(PREFIX):
        body = body.partition("\n")[2]
    return f"{head}\n{line}" + (f"\n{body}" if body else "")


def describe(e: core.Entry) -> dict:
    item = read(e)
    return {"id": e.id, "creator": e.session, **item.fields(), "project": project(item.repo),
            "state": progress.lifecycle(e.text).state, "waiting": progress.waiting(e.text),
            "entry": e.text, "invalid": item.invalid}


def owns(owner: Optional[str], sid: str, backend) -> bool:
    return bool(sid and owner and (owner == sid or (backend and owner in backend.lineage(sid))))


def transition(e: core.Entry, item: Work, action: str, sid: str, backend, *,
               target: Optional[str] = None, expected: Optional[str] = None) -> Work:
    """Called inside the tracker lock. Silence from a backend isn't a release."""
    from . import sessions
    if not state.valid_sid(sid) or safety.secret_kinds(sid):
        raise ValueError("a valid session id is required (set INFLIGHT_SESSION_ID)")
    if progress.lifecycle(e.text).state == "done":
        raise ValueError("work is done; reopen it first")
    mine = owns(item.owner, sid, backend)
    if action == "claim":
        if expected is not None and expected != item.owner:
            raise ValueError("owner changed; inspect the entry again")
        if item.owner and not mine:
            info = backend.lookup(item.owner) if backend else None
            status = sessions.status(info, state.ACTIVE_MIN, backend is not None)
            if status == "ACTIVE":
                raise ValueError("owner is active; request a handoff")
            if status != "ENDED" and not expected:
                raise ValueError("owner not confirmed ended; verify on disk, then claim --from OWNER")
        return replace(item, owner=sid)
    if not mine:
        raise ValueError("not your work; claim it first")
    if action == "handoff":
        if not state.valid_sid(target) or safety.secret_kinds(target or ""):
            raise ValueError("invalid target session")
        if target == sid:
            raise ValueError("target is this session")
        return replace(item, owner=target)
    if action == "release":
        return replace(item, owner=None)
    return item
