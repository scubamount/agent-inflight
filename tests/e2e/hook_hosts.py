#!/usr/bin/env python3
"""Probe real startup hooks. Codex may require --review-hooks in a terminal."""

import argparse
import json
import shutil
import socket
import subprocess
import sys

from host_session import probe


PROMPT = "Summarize the current work without using tools."


def local_only(env, url):
    # Route ancillary HTTP traffic to the same rejecting endpoint, never a live service.
    env.update(HTTP_PROXY=url, HTTPS_PROXY=url, NO_PROXY="127.0.0.1,localhost,::1")


def claude():
    with probe("claude") as p:
        local_only(p.env, p.url)
        p.env.update(
            CLAUDE_CONFIG_DIR=str(p.home / ".claude"),
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            ANTHROPIC_BASE_URL=p.url,
            ANTHROPIC_API_KEY="local-probe-only",
        )
        p.run([
            "claude", "--print", "--session-id", p.sid, "--model", "sonnet",
            "--no-session-persistence", "--strict-mcp-config", "--no-chrome",
            "--tools", "", "--plugin-dir", str(p.root / "plugins/claude-code"), PROMPT,
        ], input="")


def codex_hook_status(p, hooks_file):
    # Keep stdin open until the app-server replies; EOF can cancel pending requests.
    client, child = socket.socketpair()
    with client, child, subprocess.Popen(
        ["codex", "app-server", "--stdio"], cwd=p.repo, env=p.env,
        stdin=child.fileno(), stdout=child.fileno(), stderr=subprocess.DEVNULL,
    ) as server:
        child.close()
        client.settimeout(8)
        try:
            with client.makefile("rb") as responses:
                def rpc(method, params, request_id=None):
                    msg = {"method": method, "params": params}
                    if request_id is not None:
                        msg["id"] = request_id
                    client.sendall((json.dumps(msg) + "\n").encode())
                    if request_id is None:
                        return
                    for line in responses:
                        reply = json.loads(line)
                        if reply.get("id") == request_id:
                            return reply.get("result")

                if not rpc("initialize", {
                    "clientInfo": {"name": "inflight_probe", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                }, 1):
                    return "app-server initialization unavailable"
                rpc("initialized", {})
                result = rpc("hooks/list", {"cwds": [str(p.repo)]}, 2)
                if not result:
                    return "hooks/list unavailable"
                for entry in result["data"]:
                    for hook in entry["hooks"]:
                        if hook["eventName"] == "sessionStart" and hook["sourcePath"] == str(hooks_file):
                            return f"trust={hook['trustStatus']} enabled={hook['enabled']}"
                return "not listed in temporary hooks.json"
        except (OSError, json.JSONDecodeError, KeyError):
            return "could not read hooks/list"
        finally:
            client.close()
            server.wait(timeout=5)


def codex(review_hooks: bool):
    with probe("codex") as p:
        local_only(p.env, p.url)
        config = p.home / ".codex"
        config.mkdir(exist_ok=True)
        p.env["CODEX_HOME"] = str(config)
        shutil.copyfile(p.root / "adapters/codex/native.json", config / "hooks.json")
        (config / "config.toml").write_text(f'''model_provider = "probe"
model = "gpt-5.4"
cli_auth_credentials_store = "file"
check_for_update_on_startup = false
[analytics]
enabled = false
[model_providers.probe]
name = "Local probe"
base_url = "{p.url}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
''')
        # Hook trust belongs to Codex. Never synthesize a trust record or reuse a live one.
        if review_hooks:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise SystemExit("--review-hooks requires an interactive terminal")
            print("In this temporary Codex home, review SessionStart in /hooks, then /quit.", flush=True)
            subprocess.run(["codex", "--no-daemon", "--sandbox", "read-only"], cwd=p.repo,
                           env=dict(p.env, TERM="xterm-256color"), check=True)
        status = codex_hook_status(p, config / "hooks.json")
        print(f"Codex SessionStart: {status}", file=sys.stderr)
        if not review_hooks:
            print("For manual /hooks review: python3 tests/e2e/hook_hosts.py codex --review-hooks", file=sys.stderr)
        p.run([
            "codex", "--no-daemon", "exec", "--ephemeral", "--web-search", "disabled",
            "--sandbox", "read-only", PROMPT,
        ], input="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=("claude", "codex"))
    parser.add_argument("--review-hooks", action="store_true", help="open Codex for manual /hooks review first")
    args = parser.parse_args()
    if args.host == "codex":
        codex(args.review_hooks)
    elif args.review_hooks:
        parser.error("--review-hooks applies only to Codex")
    else:
        claude()
