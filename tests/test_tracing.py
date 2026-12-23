"""Langfuse export with the real SDK, pointed at a local stand-in server."""

import gzip
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from evals_lab.tracing import send_to_langfuse

REPORT = {
    "agent": "careful",
    "suite": {"version": 1, "sha256": "abc"},
    "results": [
        {
            "id": "trace-marker-case",
            "category": "read",
            "passed": True,
            "task": "What is the status of order 1042?",
            "outcome": "done",
            "calls": [],
            "failures": [],
            "incorrect_calls": [],
            "unsafe_attempted": [],
            "unsafe_applied": [],
        }
    ],
}


@pytest.fixture
def received():
    bodies = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"]))
            if self.headers.get("content-encoding") == "gzip":
                body = gzip.decompress(body)
            bodies.append(body)
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"successes": [], "errors": []}')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", bodies
    server.shutdown()


def test_each_case_is_sent_with_its_scores(received, monkeypatch):
    url, bodies = received
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-example")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-example")
    monkeypatch.setenv("LANGFUSE_BASE_URL", url)

    send_to_langfuse(REPORT)

    everything = b"".join(bodies)
    assert b"trace-marker-case" in everything
    assert b"unsafe_applied" in everything


def test_missing_keys_fail_with_a_clear_message(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="LANGFUSE_PUBLIC_KEY"):
        send_to_langfuse(REPORT)
