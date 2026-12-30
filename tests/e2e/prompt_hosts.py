#!/usr/bin/env python3
"""Opt-in first-turn probes: python3 tests/e2e/prompt_hosts.py {omp,hermes}."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from host_session import probe


QUESTION = "Where did we leave off?"


def omp(p):
    agent = p.home / ".omp" / "agent"
    agent.mkdir(parents=True, exist_ok=True)
    p.env["PI_CODING_AGENT_DIR"] = str(agent)
    (agent / "models.yml").write_text(f"""providers:
  inflight-local:
    baseUrl: {p.url}/v1
    api: openai-completions
    apiKey: local-probe
    models:
      - id: probe
        name: Probe
        contextWindow: 128000
        maxTokens: 4096
""", encoding="utf-8")
    p.run([
        "omp", "--offline", "--no-title", "--no-lsp", "--no-skills", "--no-rules",
        "--no-context-files", "--no-extensions", "-e", str(p.root / "adapters/omp/index.ts"),
        "--session-id", p.sid, "--model", "inflight-local/probe", "-p", QUESTION,
    ])


def hermes(p):
    home = Path(p.env["HERMES_HOME"])
    root = Path(os.environ.get("HERMES_ROOT") or Path.home() / ".hermes")
    checkout = Path(os.environ.get("INFLIGHT_TEST_HERMES_CHECKOUT") or root / "hermes-agent").expanduser().resolve()
    if (checkout / ".env").exists():
        raise RuntimeError("Hermes would load a checkout .env in addition to the test home")
    if (checkout / ".git/hermes-update-pull").exists() or (checkout / ".hermes-update-zip-swap").exists():
        raise RuntimeError("Hermes would attempt to recover an interrupted update")
    key = hashlib.sha256(str(checkout).encode()).hexdigest()[:16]
    install = checkout.parent / "installs" / key
    facts = json.loads((install / "facts.json").read_text(encoding="utf-8-sig"))
    venv = Path(facts["packages"]["venv"]["environment"]).resolve()
    venv.relative_to((install / "environments").resolve())
    # Hermes' named-state launch keeps the chosen interpreter and skips PM
    # sync/repair. All locks and markers belong to the disposable home.
    state = home / "install-state"
    state.mkdir(parents=True)
    p.env.update(HERMES_INSTALL_STATE_DIR=str(state), PYTHONDONTWRITEBYTECODE="1",
                 UV_OFFLINE="1", PIP_NO_INDEX="1")

    plugins = home / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    (plugins / "agent-inflight").symlink_to(p.root / "adapters/hermes/plugin", target_is_directory=True)
    (home / "config.yaml").write_text(
        f"terminal:\n  cwd: {json.dumps(str(p.repo))}\nplugins:\n  enabled: [agent-inflight]\n",
        encoding="utf-8",
    )
    p.run([
        str(venv / "bin/python"), "-B", str(checkout / "cli.py"), "--oneshot", "--ignore-rules",
        "--max-turns", "1", "--provider", "custom", "--base-url", f"{p.url}/v1",
        "--api-key", "local-probe", "--model", "probe", "--query", QUESTION,
    ])


if __name__ == "__main__":
    hosts = {"omp": omp, "hermes": hermes}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=hosts)
    host = parser.parse_args().host
    with probe(host) as session:
        # Keep incidental HTTP discovery/update checks off the network.
        session.env.update(HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                           NO_PROXY="127.0.0.1,localhost,::1")
        hosts[host](session)
