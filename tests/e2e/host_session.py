"""Observe real hosts' outgoing context without a model, account or persistent config."""
from __future__ import annotations

import contextlib
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from uuid import uuid4


class Session:
    root = Path(__file__).resolve().parents[2]

    def __init__(self, home: Path, url: str):
        self.home = home
        self.repo = home / "work"
        self.repo.mkdir()
        self.sid = str(uuid4())
        self.url = url
        binary = self.root / "blood" / "inflight"
        self.env = dict(
            HOME=str(home), PATH=os.pathsep.join((str(binary.parent), os.environ["PATH"])),
            HERMES_HOME=str(home / ".hermes"), HERMES_ROOT=str(home / ".hermes"),
            INFLIGHT_NATIVE=str(binary), INFLIGHT_HOME=str(home / "tracker"), INFLIGHT_MODE="handoff",
            INFLIGHT_BIN_DIR=str(binary.parent), GIT_CONFIG_NOSYSTEM="1", LANG="en_US.UTF-8",
            HTTP_PROXY=url, HTTPS_PROXY=url, NO_PROXY="localhost,127.0.0.1,::1",
        )
        self.last = self.run(["git", "init", "-q"], check=True)

    def run(self, args, **kwargs):
        kwargs.setdefault("timeout", 20)
        self.last = subprocess.run(args, env=self.env, cwd=self.repo, capture_output=True, text=True, **kwargs)
        return self.last

    def prepare(self, marker):
        def cli(*args):
            return self.run([self.env["INFLIGHT_NATIVE"], *args], check=True).stdout

        cli("add", "Resume review", "--session", self.sid, "--next", marker)
        # Some clients generate their own session ID. An unowned, same-project
        # handoff reaches those clients without passing the marker in a prompt.
        cli("add", "Open review", "--session", "", "--next", marker)


@contextlib.contextmanager
def probe(host):
    marker = "next-check-" + uuid4().hex
    received = []
    matches = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data":[],"models":[]}')

        def do_POST(self):
            path = urlsplit(self.path).path
            encoding = self.headers.get("Content-Encoding", "identity")
            if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                body = bytearray()
                while True:
                    size = int(self.rfile.readline().split(b";", 1)[0], 16)
                    if not size:
                        break
                    body.extend(self.rfile.read(size))
                    self.rfile.read(2)
            else:
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if encoding == "gzip":
                body = gzip.decompress(body)
            elif encoding == "zstd" and shutil.which("zstd"):
                body = subprocess.run(["zstd", "-dc"], input=body, capture_output=True, timeout=3, check=True).stdout
            if path.endswith(("/messages", "/chat/completions", "/responses")):
                received.append((path, encoding))
                try:
                    payload = json.loads(body)
                except ValueError:
                    payload = {}
                if any(marker in json.dumps(payload.get(field)) for field in ("input", "messages", "system", "instructions")):
                    matches.append(path)
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":{"type":"invalid_request_error","message":"end of local context probe"}}')

    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as server:
        p = Session(Path(temp).resolve(), f"http://127.0.0.1:{server.server_port}")
        p.prepare(marker)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        try:
            yield p
        finally:
            server.shutdown()
            worker.join()
        if not matches:
            diagnostic = (p.last.stderr or p.last.stdout)[-1500:].replace(str(p.home), "<temporary home>")
            raise AssertionError(f"{host}: no tracker marker in model context; requests={received}; exit={p.last.returncode}: {diagnostic}")
        print(f"{host}: native handoff reached {matches[0]} (loopback capture; no inference)")
