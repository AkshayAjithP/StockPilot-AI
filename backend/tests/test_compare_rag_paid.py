"""The paid comparison must stay within its limits. OpenRouter is replaced by a local server."""

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compare_rag  # noqa: E402
import compare_rag_paid as paid  # noqa: E402

ENGINE_KEYS = {"rust": "fake-rust", "python": "fake-python"}
REAL_KEYS = {"rust": "real-rust-key", "python": "real-python-key"}
ITEM = {"id": "E01", "question": "Who?", "expect_answer": True, "expected_docs": ["SP-KB-01"]}


@pytest.fixture()
def upstream(monkeypatch):
    """A stand-in for OpenRouter. `replies` maps a call number to (status, body)."""
    seen, replies = [], {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["Authorization"], body))
            status, reply = replies.get(len(seen), replies.get("all", (200, {"usage": {"cost": 0.01}})))
            raw = json.dumps(reply).encode()
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "http://127.0.0.1:1/elsewhere")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(paid, "OPENROUTER_URL", f"http://127.0.0.1:{server.server_port}/v1")
    yield seen, replies
    server.shutdown()
    server.server_close()


def send(gateway, engine="rust", path="/chat/completions", model="openai/gpt-4o-mini", key=None):
    request = urllib.request.Request(
        gateway.url + path,
        json.dumps({"model": model, "messages": []}).encode(),
        {"Authorization": f"Bearer {key or ENGINE_KEYS[engine]}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code


def make_gateway(max_calls=10):
    return paid.PaidGateway(ENGINE_KEYS, REAL_KEYS, max_calls)


def test_forwards_unchanged_with_each_engines_real_key(upstream):
    seen, _ = upstream
    gateway = make_gateway()
    assert send(gateway, "rust") == 200
    assert send(gateway, "python", "/embeddings", "openai/text-embedding-3-small") == 200
    assert seen == [
        ("/v1/chat/completions", "Bearer real-rust-key",
         b'{"model": "openai/gpt-4o-mini", "messages": []}'),
        ("/v1/embeddings", "Bearer real-python-key",
         b'{"model": "openai/text-embedding-3-small", "messages": []}'),
    ]
    assert gateway.stop_reason is None


def test_limit_includes_retries_and_is_final(upstream):
    seen, replies = upstream
    replies[1] = replies[3] = (503, {})  # Two failures an engine would retry.
    gateway = make_gateway(max_calls=4)
    assert [send(gateway) for _ in range(8)] == [503, 200, 503, 200, 400, 400, 400, 400]
    assert len(seen) == 4
    assert gateway.stop_reason == "the limit of 4 calls was reached"


def test_simultaneous_calls_cannot_pass_the_limit(upstream):
    seen, _ = upstream
    gateway = make_gateway(max_calls=5)
    threads = [threading.Thread(target=send, args=(gateway,)) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(seen) == 5


@pytest.mark.parametrize("reply", [(500, {}), (429, {}), (200, {"error": {"message": "x"}})])
def test_stops_after_three_failures_in_a_row(upstream, reply):
    seen, replies = upstream
    replies["all"] = reply
    replies[3] = (200, {})  # A success starts the count again.
    gateway = make_gateway(max_calls=50)
    for _ in range(10):
        send(gateway)
    assert len(seen) == 6
    assert gateway.stop_reason == "3 calls to OpenRouter failed in a row"


@pytest.mark.parametrize("status", [401, 402, 403])
def test_key_and_credit_errors_stop_at_once(upstream, status):
    seen, replies = upstream
    replies["all"] = (status, {"error": "real-rust-key"})
    gateway = make_gateway()
    assert [send(gateway) for _ in range(3)] == [status, 400, 400]
    assert len(seen) == 1
    assert "OPENROUTER_API_KEY" in gateway.stop_reason
    assert "real-rust-key" not in gateway.stop_reason


def test_redirects_are_not_followed(upstream):
    seen, replies = upstream
    replies["all"] = (302, {})
    assert send(make_gateway()) == 400
    assert len(seen) == 1


def test_unreachable_openrouter_counts_as_calls(monkeypatch):
    monkeypatch.setattr(paid, "OPENROUTER_URL", "http://127.0.0.1:1/v1")
    gateway = make_gateway()
    assert [send(gateway) for _ in range(4)] == [502, 502, 502, 400]
    assert len(gateway.calls) == 3


@pytest.mark.parametrize(
    "request_options",
    [{"model": "openai/gpt-5"}, {"path": "/images"}, {"key": "someone-else"}],
)
def test_unexpected_requests_are_never_sent(upstream, request_options):
    seen, _ = upstream
    gateway = make_gateway()
    assert send(gateway, **request_options) == 400
    assert seen == [] and gateway.stop_reason


# --- Command line ---


@pytest.fixture()
def command(monkeypatch, tmp_path):
    """Run the script without starting anything, and report which mode it chose."""
    monkeypatch.setenv("OPENROUTER_API_KEY", REAL_KEYS["rust"])
    monkeypatch.setenv("PYTHON_OPENROUTER_API_KEY", REAL_KEYS["python"])
    started = []

    class Started(Exception):
        pass

    def fake_stack(_binary, make_provider=compare_rag.FakeOpenRouter):
        started.append(make_provider(ENGINE_KEYS))
        raise Started

    monkeypatch.setattr(compare_rag, "temporary_stack", fake_stack)
    binary = tmp_path / "rust"
    binary.touch()

    def run(*extra):
        argv = ["compare", "--rust-binary", str(binary), "--output", str(tmp_path / "out.md")]
        monkeypatch.setattr(sys, "argv", [*argv, *extra])
        with pytest.raises((Started, SystemExit)) as stopped:
            compare_rag.main()
        return started[-1] if started else str(stopped.value)

    run.output = tmp_path / "out.md"
    return run


def test_free_without_the_flag_even_when_keys_are_set(command):
    assert isinstance(command(), compare_rag.FakeOpenRouter)


@pytest.mark.parametrize("extra", [["--max-calls", "10"], ["--only", "E01"]])
def test_paid_options_need_the_flag(command, extra):
    assert command(*extra) == "2"


@pytest.mark.parametrize(
    ("extra", "limit"), [([], 120), (["--only", "E01"], 20), (["--max-calls", "7"], 7)]
)
def test_paid_limits_and_key_handling(command, capsys, extra, limit):
    import os

    gateway = command("--paid", *extra)
    assert isinstance(gateway, paid.PaidGateway)
    assert gateway.max_calls == limit
    assert "OPENROUTER_API_KEY" not in os.environ
    assert "PYTHON_OPENROUTER_API_KEY" not in os.environ
    printed = "".join(capsys.readouterr())
    assert f"never more than {limit}" in printed and "real-" not in printed


@pytest.mark.parametrize("extra", [["--max-calls", "0"], ["--max-calls", "201"], ["--only", "E99"]])
def test_bad_paid_options(command, extra):
    assert command("--paid", *extra) == "2"


def test_missing_keys_are_named(command, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", " ")
    message = command("--paid")
    assert message == "Set these environment variables first: OPENROUTER_API_KEY"


def test_an_existing_review_is_never_overwritten(command):
    command.output.write_text("my review")
    assert "already exists" in command("--paid")
    assert command.output.read_text() == "my review"


# --- Asking and reporting ---


class FakeApi:
    def __init__(self, status=200):
        self.status = status
        self.asked = []

    def post(self, _path, body):
        engine = body["rag_engine"]
        self.asked.append(engine)
        if self.status != 200:
            return self.status, {"detail": "Failed safely."}
        citation = {
            "document_code": "SP-KB-01", "page_start": 4, "page_end": 5,
            "section_heading": "3.3 Roles | all",
        }
        return 200, {
            "answer": f"{engine}: a | b\n\n<script>x</script> ![i](http://x)", "rag_engine": engine,
            "insufficient_evidence": engine == "python", "citations": [citation],
        }


def test_report_shows_both_answers_and_a_review_column():
    gateway, api, saved = make_gateway(), FakeApi(), []
    gateway.calls = [{"status": 200, "usage": {"cost": 0.002, "prompt_tokens": 1500}}, {"status": 503, "usage": {}}]
    questions = [ITEM, {**ITEM, "id": "E02", "expect_answer": False}]
    paid.ask_all(api, gateway, questions, lambda results: saved.append(paid.write_report(results, gateway)))
    assert api.asked == ["rust", "python", "python", "rust"]  # They take turns.
    assert len(saved) == 2 and "Not run" in saved[0] and "Not run" not in saved[1]
    report = saved[1]
    assert report.count("| | Rust | Python | Your review |") == 2
    assert "rust: a \\| b<br><br>&lt;script&gt;x&lt;/script&gt; !\\[i](http://x)" in report
    assert "SP-KB-01, p. 4–5, 3.3 Roles \\| all" in report
    assert "| **Result** | Grounded | Insufficient evidence | |" in report
    assert "| Same sources and pages, in the same order | 2 of 2 | 2 |" in report
    assert "| Same grounded or insufficient-evidence result | 0 of 2 | 2 |" in report
    assert "$0.0020, with no cost given for 1 calls." in report


def test_stops_after_three_failed_questions_and_says_so():
    gateway, api, saved = make_gateway(), FakeApi(status=503), []
    questions = [{**ITEM, "id": f"E{n:02}"} for n in range(10)]
    paid.ask_all(api, gateway, questions, lambda results: saved.append(paid.write_report(results, gateway)))
    assert len(api.asked) == 3
    assert "**Stopped early:** 3 questions failed in a row." in saved[-1]
    assert "Failed (503): Failed safely." in saved[-1]


def test_ctrl_c_keeps_what_was_paid_for():
    gateway, api, saved = make_gateway(), FakeApi(), []

    def post(path, body):
        if len(api.asked) == 3:
            raise KeyboardInterrupt
        return FakeApi.post(api, path, body)

    api.post = post
    paid.ask_all(api, gateway, [ITEM] * 5, lambda results: saved.append(paid.write_report(results, gateway)))
    assert "**Stopped early:** you stopped it." in saved[-1]
    assert saved[-1].count("rust: a") == 1 and saved[-1].count("python: a") == 2
