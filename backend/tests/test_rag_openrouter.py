import json
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.rag.deadline import Deadline
from app.rag.errors import RagFailedError, RagTimeoutError
from app.rag.openrouter import OpenRouterClient

KEY = "sk-test-key"


@contextmanager
def fake_openrouter(*replies, drip=0.0):
    """Serve the replies in order, repeating the last. A reply is (status, body)."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            status, reply = replies[min(len(seen), len(replies) - 1)]
            seen.append((self.path, dict(self.headers), json.loads(body)))
            raw = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                if not drip:
                    self.wfile.write(raw)
                for byte in raw if drip else b"":
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(drip)
            except OSError:
                pass  # The client gave up, as intended.

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.block_on_close = False
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        yield OpenRouterClient(f"http://127.0.0.1:{server.server_port}/v1", KEY), seen
    finally:
        server.shutdown()
        server.server_close()


def embed(client, seconds=5.0):
    return client.embed("What?", model="emb", dimensions=2, deadline=Deadline(seconds))


def chat(client, seconds=5.0):
    messages = [{"role": "user", "content": "Hi"}]
    return client.chat(messages, model="llm", deadline=Deadline(seconds))


def vectors(*items):
    return {"data": [{"index": i, "embedding": e} for i, e in items]}


def answer(text):
    return {"choices": [{"message": {"content": text}}]}


def test_embedding_request_matches_rust():
    with fake_openrouter((200, vectors((0, [0.5, 1])))) as (client, seen):
        assert embed(client) == [0.5, 1.0]
    path, headers, body = seen[0]
    assert path == "/v1/embeddings"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["X-Title"] == "StockPilot AI"
    assert body == {"model": "emb", "input": ["What?"], "dimensions": 2}


def test_chat_request_matches_rust_and_trims_the_answer():
    with fake_openrouter((200, answer("  Hello \n"))) as (client, seen):
        assert chat(client) == "Hello"
    path, _, body = seen[0]
    assert path == "/v1/chat/completions"
    assert body == {
        "model": "llm",
        "messages": [{"role": "user", "content": "Hi"}],
        "temperature": 0.1,
    }


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (vectors(), "embedding_count_mismatch"),
        (vectors((1, [1, 2]), (0, [3, 4])), "embedding_count_mismatch"),
        (vectors((0, [1, 2, 3])), "embedding_dimension_mismatch"),
        (vectors((0, [1, None])), "embedding_malformed"),
        ({"error": "secret"}, "embedding_malformed"),
        ([], "embedding_malformed"),
        (b'{"data":[{"index":0,"embedding":[NaN,1]}]}', "openrouter_invalid_json"),
        (b'{"data":[{"index":0,"embedding":[1e999,1]}]}', "embedding_not_finite"),
        (b"<html>", "openrouter_invalid_json"),
    ],
)
def test_bad_embedding_replies_fail_without_retry(reply, reason):
    with fake_openrouter((200, reply)) as (client, seen):
        with pytest.raises(RagFailedError) as caught:
            embed(client)
    assert caught.value.reason == reason
    assert len(seen) == 1


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (answer(None), "chat_empty"),
        (answer("  "), "chat_empty"),
        ({"choices": []}, "chat_empty"),
        ({"choices": [{}]}, "chat_malformed"),
        ({"nope": 1}, "chat_malformed"),
    ],
)
def test_bad_chat_replies_fail(reply, reason):
    with fake_openrouter((200, reply)) as (client, _):
        with pytest.raises(RagFailedError) as caught:
            chat(client)
    assert caught.value.reason == reason


@pytest.mark.parametrize("status", [429, 503])
def test_temporary_failures_are_retried(status):
    with fake_openrouter((status, b"busy"), (200, answer("ok"))) as (client, seen):
        assert chat(client) == "ok"
    assert len(seen) == 2


def test_retry_counts_match_rust(monkeypatch):
    waits = []
    monkeypatch.setattr(Deadline, "sleep", lambda _self, seconds: waits.append(seconds))
    with fake_openrouter((500, b"down")) as (client, seen):
        with pytest.raises(RagFailedError):
            embed(client)
        assert len(seen) == 4
        assert waits == [0.2, 0.4, 0.8]
        with pytest.raises(RagFailedError):
            chat(client)
        assert len(seen) == 7


@pytest.mark.parametrize("status", [302, 400, 401, 402])
def test_permanent_failures_are_not_retried(status):
    with fake_openrouter((status, b"no")) as (client, seen):
        with pytest.raises(RagFailedError) as caught:
            chat(client)
    assert caught.value.reason == f"openrouter_status_{status}"
    assert len(seen) == 1


def test_upstream_text_stays_out_of_messages():
    with fake_openrouter((400, b"UPSTREAM-TEXT " + b"x" * 1000)) as (client, _):
        with pytest.raises(RagFailedError) as caught:
            chat(client)
    error = caught.value
    assert "UPSTREAM-TEXT" not in str(error) + repr(error) + error.public_message
    # Kept for the server log only, shortened as in Rust.
    assert error.detail.startswith("UPSTREAM-TEXT") and len(error.detail) == 400


def test_slow_trickle_cannot_outlast_the_budget():
    # Each byte arrives quickly, so an ordinary socket timeout would never fire.
    with fake_openrouter((200, answer("x" * 200)), drip=0.05) as (client, _):
        started = time.monotonic()
        with pytest.raises(RagTimeoutError):
            chat(client, seconds=0.4)
        assert time.monotonic() - started < 1.0


def test_server_that_stalls_midway_stops_at_the_budget():
    # The timeout must shrink with the budget, not restart after each byte.
    with socket.create_server(("127.0.0.1", 0)) as server:

        def reply_then_stall():
            peer, _ = server.accept()
            with peer:
                peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
                for _ in range(8):
                    time.sleep(0.05)
                    peer.sendall(b" ")
                done.wait(5)

        done = threading.Event()
        thread = threading.Thread(target=reply_then_stall, daemon=True)
        thread.start()
        client = OpenRouterClient(f"http://127.0.0.1:{server.getsockname()[1]}", KEY)
        started = time.monotonic()
        with pytest.raises(RagTimeoutError):
            chat(client, seconds=0.6)
        elapsed = time.monotonic() - started
        done.set()
        thread.join()
    assert elapsed < 0.85


def test_silent_server_times_out():
    with socket.create_server(("127.0.0.1", 0)) as server:
        client = OpenRouterClient(f"http://127.0.0.1:{server.getsockname()[1]}", KEY)
        with pytest.raises(RagTimeoutError):
            chat(client, seconds=0.3)


def test_retry_that_cannot_fit_stops_and_keeps_the_cause():
    with fake_openrouter((503, b"down")) as (client, seen):
        with pytest.raises(RagTimeoutError) as caught:
            chat(client, seconds=0.15)
    assert len(seen) == 1
    assert caught.value.__cause__.reason == "openrouter_status_503"


def test_refused_connection_is_retried_then_fails(monkeypatch):
    waits = []
    monkeypatch.setattr(Deadline, "sleep", lambda _self, seconds: waits.append(seconds))
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    with pytest.raises(RagFailedError) as caught:
        chat(OpenRouterClient(f"http://127.0.0.1:{port}", KEY))
    assert caught.value.reason == "openrouter_unreachable"
    assert len(waits) == 2
