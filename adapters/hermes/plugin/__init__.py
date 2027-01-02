"""agent-inflight Hermes plugin: runtime session tags for hand-edited entries.

pre_tool_call         when a tool call may touch inflight.md, record the entry
                      keys, the file stat and the lint findings. Never blocks.
transform_tool_result if the file changed, rewrite literal `[session $VAR]`
                      tags on entries THIS call wrote (proven by the call's own
                      text) to the real session id the runtime passed in, then
                      report anything new. Only this hook can reach the model:
                      Hermes discards post_tool_call's return value.

                      Also records the repo the call touched (session
                      cwd, `workdir`, file `path`) in the session's hook
                      state for `inflight audit`; one write per (session,
                      repo) per minute. For `write_file` / `patch` it also
                      records the files written, so audit attributes a dirty
                      file to the session that wrote it. On a call that can
                      change files (write_file, patch, terminal,
                      execute_code), if another live session outside this
                      one's family edited in that repo within
                      `state.ACTIVE_MIN` (15 min), appends the collision
                      warning to the result, once per (session, repo).
                      Informs only.

pre_llm_call          request a read-only Blood brief on each eligible turn;
                      deliver on start, resume, compaction or a change.
                      No history, tool arguments or results go to the CLI.

INFLIGHT_MODE=handoff skips both tool hooks. Failures leave the turn alone.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# The plugin directory is a symlink into the agent-inflight checkout
# (adapters/hermes/plugin); the package lives at <checkout>/src.
_CHECKOUT = Path(__file__).resolve().parents[3]
_SRC = _CHECKOUT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from agent_inflight import entries, hook, paths, reinject, retag, safety, state  # noqa: E402

logger = logging.getLogger(__name__)

SNAPSHOT_TTL_S = 600  # a call whose result never arrives (tool raised) is forgotten after this
_EDIT_TOOLS = {"write_file": ("content",), "patch": ("new_string", "patch")}
# Tools that can change files: the only ones a collision warning is worth
# interrupting. A read (read_file, search_files, web_*, skill_view) in a
# repo another session is editing changes nothing, so it gets no warning.
_MUTATING_TOOLS = frozenset(_EDIT_TOOLS) | {"terminal", "execute_code"}
_SHELL_TOOLS = {"terminal": "command", "execute_code": "code"}


class _Snap:
    __slots__ = ("at", "stat", "keys", "findings", "provenance")

    def __init__(self, stat: Optional[Tuple[int, int]], keys, findings, provenance: str):
        self.at = time.monotonic()
        self.stat, self.keys, self.findings, self.provenance = stat, keys, findings, provenance


_snapshots: Dict[str, _Snap] = {}
_lock = threading.Lock()


def _target() -> Path:
    return paths.inflight_file().expanduser().resolve()


def _stat(p: Path) -> Optional[Tuple[int, int]]:
    try:
        st = p.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def touch_provenance(tool_name: str, args: Any, target: Path) -> Optional[str]:
    """The call's own text when it may write `target`, else None."""
    if not isinstance(args, dict):
        return None
    if tool_name in _EDIT_TOOLS:
        text = "\n".join(str(args.get(k) or "") for k in _EDIT_TOOLS[tool_name])
        p = str(args.get("path") or "")
        try:
            hit = bool(p) and Path(os.path.expanduser(p)).resolve() == target
        except OSError:
            hit = False
        # patch mode=patch (V4A) names files inside the patch body, not in `path`
        return text if hit or target.name in str(args.get("patch") or "") else None
    key = _SHELL_TOOLS.get(tool_name)
    if key:
        text = str(args.get(key) or "")
        return text if target.name in text else None
    return None


def _prune(now: float) -> None:
    for k in [k for k, s in _snapshots.items() if now - s.at > SNAPSHOT_TTL_S]:
        del _snapshots[k]


def _handoff_mode() -> bool:
    return os.environ.get("INFLIGHT_MODE", "").strip() == "handoff"


def on_pre_tool_call(tool_name: str = "", args: Any = None, tool_call_id: str = "", **_: Any) -> None:
    if _handoff_mode():
        return None
    try:
        target = _target()
        prov = touch_provenance(tool_name, args, target)
        if prov is None or not tool_call_id:
            return None
        try:
            text = target.read_text(encoding="utf-8")
        except OSError:
            text = ""
        snap = _Snap(_stat(target), retag.snapshot(text), set(entries.lint(text)[1]) if text else set(), prov)
        with _lock:
            _prune(snap.at)
            _snapshots[tool_call_id] = snap
    except Exception:
        logger.debug("agent-inflight pre_tool_call failed", exc_info=True)
    return None  # observe only


RECORD_EVERY_S = 60  # at most one state write per (session, repo) per minute
_recorded: Dict[Tuple[str, str], float] = {}
_RECORDED_MAX = 4096


def _session_cwd(task_id: str) -> str:
    """The session's recorded terminal cwd (Hermes keeps it per task), or ''."""
    try:
        from tools.terminal_tool import get_session_cwd  # Hermes internal; absent -> skip

        # Hermes writes the record under `get_current_session_key() or task_id`
        # (tools/terminal_tool.py, foreground path). Read with the same key
        # first, then the bare task_id; one-shot and gateway runs set a session
        # key, so a task_id-only read misses there.
        keys: List[str] = []
        try:
            from tools.approval import get_current_session_key

            k = get_current_session_key(default="")
            if k:
                keys.append(k)
        except Exception:
            pass
        if task_id and task_id not in keys:
            keys.append(task_id)
        for k in keys or [""]:
            cwd = get_session_cwd(k or None)
            if isinstance(cwd, str) and os.path.isabs(cwd):
                return cwd
    except Exception:
        pass
    return ""


def _call_dirs(cwd: str, args: Any) -> List[str]:
    """Where this call ran: the session's terminal cwd plus the structured
    `workdir` / file `path` arguments. Command strings are never parsed."""
    out: List[str] = [cwd] if cwd else []

    def anchored(d: str) -> Optional[str]:
        # Relative args are relative to the SESSION cwd. The daemon's own
        # process cwd is unrelated (it would record the daemon's repo), so a
        # relative arg with no known session cwd is dropped, never guessed.
        d = os.path.expanduser(d)
        if os.path.isabs(d):
            return d
        return os.path.join(cwd, d) if cwd and os.path.isabs(cwd) else None

    if isinstance(args, dict):
        w = args.get("workdir")
        if isinstance(w, str) and w:
            a = anchored(w)
            if a:
                out.append(a)
        p = args.get("path")
        if isinstance(p, str) and p:
            a = anchored(os.path.dirname(p) or ".")
            if a:
                out.append(a)
    return out


_V4A_FILE = re.compile(r"^\*\*\*\s*(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$", re.M)
_V4A_MOVE = re.compile(r"^\*\*\*\s*Move\s+File:\s*(.+?)\s*->\s*(.+?)\s*$", re.M)


def written_files(tool_name: str, cwd: str, args: Any) -> List[str]:
    """Files a Hermes write tool (`write_file`, `patch`) writes, as absolute
    canonical paths. From the structured `path` and, for a V4A patch, the
    file headers in the patch body (the format the tool itself parses).
    Shell commands are never parsed: their writes stay unrecorded and audit
    falls back to unattributed."""
    if tool_name not in _EDIT_TOOLS or not isinstance(args, dict):
        return []
    raw: List[str] = []
    p = args.get("path")
    if isinstance(p, str) and p:
        raw.append(p)
    body = args.get("patch")
    if tool_name == "patch" and isinstance(body, str):
        raw += _V4A_FILE.findall(body)
        for a, b in _V4A_MOVE.findall(body):
            raw += [a, b]
    out: List[str] = []
    for f in raw:
        f = os.path.expanduser(f)
        if not os.path.isabs(f):
            if not (cwd and os.path.isabs(cwd)):
                continue  # relative to an unknown cwd: never guessed
            f = os.path.join(cwd, f)
        f = os.path.normpath(f)
        # canonical() fixes symlinks and on-disk case; a file that no longer
        # exists keeps its leaf as given under the canonical directory
        d, name = os.path.split(f)
        c = (
            paths.canonical(f)
            if os.path.exists(f)
            else (os.path.join(paths.canonical(d), name) if os.path.isdir(d) else f)
        )
        if c not in out:
            out.append(c)
    return out


def _failed(result: Any) -> bool:
    """A write tool's result that says nothing was written: a JSON object
    with `error`, or `success: false` (Hermes tool_error / patch results)."""
    if not isinstance(result, str) or not result.lstrip().startswith("{"):
        return False
    try:
        d = json.loads(result)
    except ValueError:
        return False
    return isinstance(d, dict) and (bool(d.get("error")) or d.get("success") is False)


WRITES_EVERY_S = 30  # at most one state write per (session, file) per 30 s
_written: Dict[Tuple[str, str], float] = {}


def record_repos(session_id: str, task_id: str, args: Any, tool_name: str = "", result: Any = "") -> List[str]:
    """Record the repos this call touched (and the files a write tool wrote)
    in the session's hook state, so `inflight audit` can attribute owed work
    to Hermes sessions too. Returns the collision warnings (same text and
    once-per-repo rule as the hook)."""
    if not state.valid_sid(session_id):
        return []
    now = time.monotonic()
    warnings: List[str] = []
    cwd = _session_cwd(task_id)
    files: List[str] = []
    repos: Dict[str, None] = {}
    if not _failed(result):
        for f in written_files(tool_name, cwd, args):
            repo = state.repo_root(os.path.dirname(f))
            if not repo:
                continue
            repos[repo] = None  # includes files named only inside a structured patch
            with _lock:
                if now - _written.get((session_id, f), -WRITES_EVERY_S) < WRITES_EVERY_S:
                    continue
                if len(_written) >= _RECORDED_MAX:
                    _written.clear()
                _written[(session_id, f)] = now
            files.append(f)
    if files:
        state.update(session_id, writes=files, harness="hermes")
    for d in _call_dirs(cwd, args):
        repo = state.repo_root(d)
        if repo:
            repos[repo] = None
    for repo in repos:
        key = (session_id, repo)
        with _lock:
            record = now - _recorded.get(key, -RECORD_EVERY_S) >= RECORD_EVERY_S
            if record:
                if len(_recorded) >= _RECORDED_MAX:
                    _recorded.clear()
                _recorded[key] = now
        if record:
            state.update(session_id, repo=repo, harness="hermes")
        # Throttle state writes, never collision checks. A read may have
        # recorded the repo, or another writer may have arrived since then.
        if tool_name not in _MUTATING_TOOLS or not isinstance(result, str):
            continue
        w = hook.collision_warning(session_id, repo, "hermes-tool")
        if w:
            warnings.append(w)
    return warnings


def on_transform_tool_result(
    tool_name: str = "",
    args: Any = None,
    result: Any = None,
    session_id: str = "",
    tool_call_id: str = "",
    task_id: str = "",
    **_: Any,
) -> Optional[str]:
    if _handoff_mode():
        return None
    warnings: List[str] = []
    try:
        warnings = record_repos(session_id, task_id, args, tool_name, result)
    except Exception:
        logger.debug("agent-inflight repo record failed", exc_info=True)
    with _lock:
        snap = _snapshots.pop(tool_call_id, None) if isinstance(tool_call_id, str) else None
    if not isinstance(result, str) or not state.valid_sid(session_id):
        return None
    # Hermes discards pre_tool_call's return, so the warning rides on this
    # call's result: after the tool ran, before the model reads it. Never blocks.
    warned = result + "".join("\n\n" + w for w in warnings) if warnings else None
    if snap is None:
        return warned
    result = warned or result
    try:
        target = _target()
        st = _stat(target)
        if st is None or st == snap.stat:
            return warned  # read-only call, or the file is gone: only the warning, if any
        text = target.read_text(encoding="utf-8")
        notes: List[str] = []
        res = retag.retag(text, snap.keys, session_id, snap.provenance)
        if res.retagged:
            wrote = False
            with safety.locked(target, timeout=1.0):
                if _stat(target) == st:
                    safety.write_private(target, res.text)
                    wrote = True
            if wrote:
                text = res.text
                notes.append(
                    f"retagged {res.retagged} new entr{'y' if res.retagged == 1 else 'ies'} with [session {session_id}]"
                )
            else:
                notes.append(
                    "retag skipped: the file changed again underneath (another session); "
                    "fix the tag with `inflight add` or re-run the edit"
                )
        if res.unproven:
            notes.append(
                f"{res.unproven} new entr{'y' if res.unproven == 1 else 'ies'} with a literal "
                "session variable that this call can't be shown to have written; left as is"
            )
        notes += [f for f in entries.lint(text)[1] if f not in snap.findings]
        if not notes:
            return warned
        return result + "\n\n[inflight] " + "; ".join(notes) + ". Prefer `inflight add` for new entries."
    except Exception:
        logger.debug("agent-inflight transform_tool_result failed", exc_info=True)
        return warned


_seen: Dict[str, Tuple[str, str]] = {}  # session -> (compaction signature, last successful brief)
_pending: Dict[str, object] = {}  # most recent concurrent read per session
_SEEN_MAX = 512


_NO_BRIEF_PLATFORMS = {"subagent", "cron"}  # delegated children and scheduled jobs


def _native_brief(session_id: str, cwd: str, source: str) -> Optional[str]:
    """An empty string clears the prior delivery. A failure must leave it intact."""
    result = subprocess.run(
        [_CHECKOUT / "bin" / "inflight", "hook", "brief", "--harness", "hermes"],
        input=json.dumps({"session_id": session_id, "cwd": cwd, "source": source}),
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=2,
        check=True,
    )
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict):
        return None
    context = reply.get("context")
    if reply.get("status") == "empty" and context == "":
        return ""
    # An unreadable tracker may hide assigned work, so its notice is delivered like a brief.
    shown = reply.get("status") == "ok" or (reply.get("status"), reply.get("reason")) == ("error", "unreadable")
    if shown and isinstance(context, str) and context.strip():
        return context
    return None


def on_pre_llm_call(
    session_id: str = "",
    conversation_history: Any = None,
    is_first_turn: bool = False,
    platform: str = "",
    task_id: str = "",
    cwd: str = "",
    **_: Any,
) -> Optional[Dict[str, str]]:
    request = None
    try:
        if (
            not state.valid_sid(session_id)
            or os.environ.get("INFLIGHT_REINJECT", "1") == "0"
            or platform in _NO_BRIEF_PLATFORMS
        ):
            return None
        with _lock:
            request = _pending[session_id] = object()
            prev = _seen.get(session_id)
        sig = reinject.compaction_signature(conversation_history)
        if prev is None:
            source = "startup" if is_first_turn else "resume"
        else:
            source = "refresh" if prev[0] == sig else "compact"
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            cwd = _session_cwd(task_id)
        # Hermes can start in its own source directory. Before the first tool,
        # only the local CLI's configured terminal directory identifies its project.
        if not cwd and platform == "cli" and os.environ.get("TERMINAL_ENV", "local") == "local":
            cwd = os.path.expanduser(os.environ.get("TERMINAL_CWD", ""))
        out = _native_brief(session_id, cwd, source)
        if out is None:
            return None
        key = reinject.brief_key(out)
        replay = reinject.last_brief(conversation_history) if prev is None else None
        if source == "resume" and replay is None and not _handoff_mode() and state.load(session_id).get("warned"):
            state.update(session_id, reset_warned=True)
        with _lock:
            if _pending.get(session_id) is not request:
                return None
            if session_id not in _seen and len(_seen) >= _SEEN_MAX:
                _seen.pop(next(iter(_seen)))
            _seen[session_id] = (sig, key)
        previous = prev[1] if prev and prev[0] == sig else replay
        if (previous or "") == key:
            return None
        return {"context": out or reinject.EMPTY_NOTICE}
    except Exception:
        logger.debug("agent-inflight pre_llm_call failed", exc_info=True)
        return None
    finally:
        if request is not None:
            with _lock:
                if _pending.get(session_id) is request:
                    del _pending[session_id]


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("transform_tool_result", on_transform_tool_result)
    ctx.register_hook("pre_llm_call", on_pre_llm_call)
