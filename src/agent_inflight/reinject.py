"""Hermes history markers and replay of native briefs after a restart."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable, Optional

COMPACTION_RE = re.compile(
    r"\[(?:Recent|Session Arc|Durable|Depth-\d+) Summary \(d\d+, node \d+\)\]"  # hermes-lcm
    r"|\[CONTEXT COMPACTION"  # built-in compressor
    r"|\[CONTEXT SUMMARY\]:"
)  # legacy prefix
BRIEF_RE = re.compile(
    r"(\[inflight\] |\[inflight brief: )"
    r"(?:(?:session start|resume|compaction|session brief)(?=[:\]])|(?=Cannot read the tracker at ))"
)
EMPTY_NOTICE = (
    "[inflight] No brief for this session now. Recheck the tracker and owner before acting on earlier assignments."
)


def _texts(content: Any) -> Iterable[str]:
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                yield part["text"]


def compaction_signature(history: Any) -> str:
    """Hash of every compaction marker (with its first 120 chars) in the
    history. Tool results are skipped: a grep or log read that prints a marker
    is not a compaction."""
    h = hashlib.sha1()
    for m in history or []:
        if not isinstance(m, dict) or m.get("role") == "tool":
            continue
        for text in _texts(m.get("content")):
            for hit in COMPACTION_RE.finditer(text):
                h.update(text[hit.start() : hit.start() + 120].encode("utf-8", "replace"))
    return h.hexdigest()


def brief_key(context: str) -> str:
    """Ignore only the delivery occasion; compare every rendered row and revision."""
    return BRIEF_RE.sub(r"\1", context.rstrip(), count=1)


def last_brief(history: Any) -> Optional[str]:
    """Only the latest user delivery after compaction counts. Hermes replays
    the actual model input in api_content; a tool echo is not a delivery."""
    found = None
    for m in history or []:
        if not isinstance(m, dict) or m.get("role") == "tool":
            continue
        for key in ("content", "api_content"):
            for text in _texts(m.get(key)):
                start = 0
                for marker in COMPACTION_RE.finditer(text):
                    start = marker.end()
                    found = None
                if m.get("role") == "user":
                    cleared = text.rfind(EMPTY_NOTICE, start)
                    if cleared >= 0:
                        found = ""
                        start = cleared + len(EMPTY_NOTICE)
                    for hit in BRIEF_RE.finditer(text, start):
                        found = hit[1] + text[hit.end() :].rstrip()
    return found
