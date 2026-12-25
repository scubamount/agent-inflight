"""Codex command hook. Forward only protocol metadata, never inputs or results."""
from __future__ import annotations

import json
import os
import subprocess
import sys

EVENTS = {"SessionStart": "session-start", "PreToolUse": "pre-tool",
          "PostToolUse": "post-tool", "SessionEnd": "session-end"}


def main() -> None:
    data = json.load(sys.stdin.buffer)
    name = data["hook_event_name"]
    event = EVENTS[name]
    sid, cwd = data["session_id"], data["cwd"]
    if not (isinstance(sid, str) and sid and isinstance(cwd, str) and cwd):
        return
    payload = {"session_id": sid, "cwd": cwd}
    if name == "SessionStart":
        source = data["source"]
        payload["source"] = "new" if source == "fork" else source
    elif name == "SessionEnd":
        payload["reason"] = data["reason"]
    else:
        payload["tool"] = data["tool_name"]
        payload["call_id"] = data["tool_use_id"]
    if not all(isinstance(value, str) for value in payload.values()):
        return
    result = subprocess.run(
        ["inflight", "hook", event, "--harness", "codex"], input=json.dumps(payload).encode(),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4.5 if name == "SessionStart" else 1.2,
        env={**os.environ, "INFLIGHT_SESSION_ID": sid}, check=False,
    )
    if result.returncode == 0 and name in ("SessionStart", "PreToolUse") and result.stdout.strip():
        print(json.dumps({"hookSpecificOutput": {"hookEventName": name,
                                                "additionalContext": result.stdout.decode().rstrip()}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Hook input, launcher and output errors must never veto the tool.
        pass
