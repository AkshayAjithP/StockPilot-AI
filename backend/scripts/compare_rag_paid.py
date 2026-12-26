"""Paid part of `compare_rag.py`: real OpenRouter answers from both engines, side by side.

Only used with `--paid`. Both engines talk to a gateway in this process instead of OpenRouter.
The gateway counts every call, including the retries the engines make on their own, and refuses
further calls once a limit is reached. The engines only ever see made-up keys; the real ones
stay in this process and are never printed or saved.
"""

import html
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OPENROUTER_URL = "https://openrouter.ai/api/v1"
KEY_NAMES = {"rust": "OPENROUTER_API_KEY", "python": "PYTHON_OPENROUTER_API_KEY"}
ENGINES = tuple(KEY_NAMES)
ALLOWED_MODELS = {
    "/embeddings": "openai/text-embedding-3-small",
    "/chat/completions": "openai/gpt-4o-mini",
}
CALLS_PER_QUESTION = 4  # One embedding and one chat call for each engine.
SPARE_CALLS = 16  # For retries.
MOST_CALLS = 200
MAX_FAILURES_IN_A_ROW = 3
TIME_LIMIT_SECONDS = 30


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key to another address."""

    def redirect_request(self, *_args, **_kwargs) -> None:
        return None


def take_keys() -> dict[str, str]:
    """Read both keys and remove them from the environment, so no child process gets them."""
    missing = [name for name in KEY_NAMES.values() if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit(f"Set these environment variables first: {', '.join(missing)}")
    keys = {engine: os.environ.pop(name).strip() for engine, name in KEY_NAMES.items()}
    if not all("!" <= char <= "~" for key in keys.values() for char in key):
        raise SystemExit("An OpenRouter key contains spaces or unusual characters.")
    return keys


class PaidGateway:
    """Forwards the engines' requests to OpenRouter unchanged, within strict limits."""

    def __init__(
        self, engine_keys: dict[str, str], real_keys: dict[str, str], max_calls: int
    ) -> None:
        self.calls: list[dict] = []
        self.stop_reason: str | None = None
        self.max_calls = max_calls
        self._engines = {f"Bearer {key}": engine for engine, key in engine_keys.items()}
        self._real_keys = real_keys
        self._failures_in_a_row = 0
        self._lock = threading.Lock()
        self._opener = urllib.request.build_opener(_NoRedirects)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, raw = outer._handle(
                    self.path.removeprefix("/api/v1"), self.headers, body
                )
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass  # The engine stopped waiting.

            def log_message(self, *_args) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/api/v1"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self, reason: str) -> None:
        self.stop_reason = self.stop_reason or reason

    def _handle(self, path: str, headers, body: bytes) -> tuple[int, bytes]:
        # 400 tells both engines not to retry.
        refused = 400, b'{"error":{"message":"Refused by the comparison gateway."}}'
        engine = self._engines.get(headers.get("Authorization", ""))
        try:
            model = json.loads(body)["model"]
        except (ValueError, KeyError, TypeError):
            model = None
        with self._lock:
            if self.stop_reason:
                return refused
            if engine is None or path not in ALLOWED_MODELS or model != ALLOWED_MODELS[path]:
                self.stop("an engine sent an unexpected request")
                return refused
            if len(self.calls) >= self.max_calls:
                self.stop(f"the limit of {self.max_calls} calls was reached")
                return refused
            # Counted before sending: a call may be charged even if no answer arrives.
            call = {"engine": engine, "path": path, "status": None, "usage": {}}
            self.calls.append(call)

        status, raw = self._forward(self._real_keys[engine], path, headers, body)
        reply = {}
        try:
            reply = json.loads(raw)
            call["usage"] = reply.get("usage") or {}
        except (ValueError, AttributeError):
            pass
        failed = status != 200 or not isinstance(reply, dict) or "error" in reply
        call["status"] = "error in a 200 reply" if failed and status == 200 else status
        with self._lock:
            self._failures_in_a_row = self._failures_in_a_row + 1 if failed else 0
            if status in (401, 402, 403):
                self.stop(
                    f"OpenRouter answered {status} for {KEY_NAMES[engine]}"
                    " (invalid key, no credit, or not allowed)"
                )
            elif self._failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
                self.stop(f"{MAX_FAILURES_IN_A_ROW} calls to OpenRouter failed in a row")
        return status, raw

    def _forward(self, key: str, path: str, headers, body: bytes) -> tuple[int, bytes]:
        request = urllib.request.Request(
            OPENROUTER_URL + path,
            data=body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Title": headers.get("X-Title", ""),
            },
        )
        try:
            with self._opener.open(request, timeout=TIME_LIMIT_SECONDS) as reply:
                return reply.status, reply.read()
        except urllib.error.HTTPError as error:
            status = error.code if error.code >= 400 else 400  # Never pass on a redirect.
            return status, b'{"error":{"message":"OpenRouter returned an error."}}'
        except (OSError, http.client.HTTPException):
            return 502, b'{"error":{"message":"OpenRouter could not be reached."}}'


# --- Asking ---


def ask(api, engine: str, question: str) -> dict:
    began = time.monotonic()
    try:
        status, reply = api.post("/api/v1/ai/ask", {"question": question, "rag_engine": engine})
    except (OSError, http.client.HTTPException, ValueError):
        status, reply = 0, {"detail": "The temporary backend did not answer."}
    seconds = time.monotonic() - began
    if status == 200 and reply.get("rag_engine") != engine:
        status, reply = 0, {"detail": "The answer came from the wrong engine."}
    return {"status": status, "reply": reply, "seconds": seconds}


def ask_all(api, gateway: PaidGateway, questions: list[dict], save: Callable) -> None:
    """Ask every question of both engines, saving after each one so nothing paid for is lost."""
    results = [{"item": item, "rust": None, "python": None} for item in questions]
    failures_in_a_row = 0
    try:
        for number, result in enumerate(results):
            # Take turns going first: OpenRouter may answer a repeated prompt faster.
            for engine in ENGINES if number % 2 == 0 else reversed(ENGINES):
                if gateway.stop_reason:
                    break
                answer = ask(api, engine, result["item"]["question"])
                result[engine] = answer
                failures_in_a_row = 0 if answer["status"] == 200 else failures_in_a_row + 1
                if failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
                    gateway.stop(f"{MAX_FAILURES_IN_A_ROW} questions failed in a row")
            save(results)
            if gateway.stop_reason:
                break
            print(f"  {result['item']['id']} done, {len(gateway.calls)} calls so far", flush=True)
    except KeyboardInterrupt:
        gateway.stop("you stopped it")
        save(results)


# --- Report ---


def cell(value: str) -> str:
    """Model text made safe for one Markdown table cell. Images are not loaded."""
    text = html.escape(value.strip(), quote=False).replace("|", "\\|").replace("![", "!\\[")
    return "<br>".join(line.strip() for line in text.splitlines())


def sources(answer: dict | None) -> list[tuple[str, int, int]]:
    if not answer or answer["status"] != 200:
        return []
    return [(c["document_code"], c["page_start"], c["page_end"]) for c in answer["reply"]["citations"]]


def describe(answer: dict | None) -> dict[str, str]:
    if answer is None:
        return {"answer": "Not run", "sources": "–", "status": "Not run", "time": "–"}
    reply = answer["reply"]
    seconds = f"{answer['seconds']:.1f} s"
    if answer["status"] != 200:
        detail = cell(str(reply.get("detail", "")))
        return {
            "answer": "–", "sources": "–", "status": f"Failed ({answer['status']}): {detail}",
            "time": seconds,
        }
    listed = [
        f"{c['document_code']}, p. {c['page_start']}"
        + (f"–{c['page_end']}" if c["page_end"] != c["page_start"] else "")
        + (f", {cell(c['section_heading'])}" if c["section_heading"] else "")
        for c in reply["citations"]
    ]
    return {
        "answer": cell(reply["answer"]),
        "sources": "<br>".join(listed) or "None",
        "status": "Insufficient evidence" if reply["insufficient_evidence"] else "Grounded",
        "time": seconds,
    }


def summary(results: list[dict], gateway: PaidGateway) -> list[str]:
    both = [r for r in results if all(r[e] and r[e]["status"] == 200 for e in ENGINES)]
    total = len(results)
    asked = [r[e] for r in results for e in ENGINES if r[e]]
    same_sources = sum(sources(r["rust"]) == sources(r["python"]) for r in both)
    same_status = sum(
        r["rust"]["reply"]["insufficient_evidence"] == r["python"]["reply"]["insufficient_evidence"]
        for r in both
    )
    in_time = sum(a["status"] == 200 and a["seconds"] <= TIME_LIMIT_SECONDS for a in asked)
    target = round(total * 24 / 26)
    costs = [call["usage"].get("cost") for call in gateway.calls]
    known = [cost for cost in costs if isinstance(cost, (int, float))]

    def tokens(name: str) -> int:
        return sum(call["usage"].get(name) or 0 for call in gateway.calls)

    lines = [
        "| Measure | Result | Target |",
        "|---|---|---|",
        f"| Questions answered by both engines | {len(both)} of {total} | {total} |",
        f"| Same sources and pages, in the same order | {same_sources} of {total} | {target} |",
        f"| Same grounded or insufficient-evidence result | {same_status} of {total} | {target} |",
        f"| Answered within {TIME_LIMIT_SECONDS} seconds | {in_time} of {total * 2} | {total * 2} |",
        "| Facts supported by the sources, Python no worse than Rust | Your review | – |",
        "",
        "| Engine | Middle response time | Slowest |",
        "|---|---|---|",
    ]
    for engine in ENGINES:
        times = sorted(r[engine]["seconds"] for r in results if r[engine] and r[engine]["status"] == 200)
        middle = f"{times[len(times) // 2]:.1f} s | {times[-1]:.1f} s" if times else "– | –"
        lines.append(f"| {engine.title()} | {middle} |")
    lines += [
        "",
        f"Calls to OpenRouter: {len(gateway.calls)} of at most {gateway.max_calls}"
        f" ({sum(call['status'] != 200 for call in gateway.calls)} failed). Tokens:"
        f" {tokens('prompt_tokens'):,} in, {tokens('completion_tokens'):,} out."
        f" Cost reported by OpenRouter: ${sum(known):.4f}"
        + (f", with no cost given for {len(costs) - len(known)} calls." if len(known) < len(costs) else "."),
    ]
    return lines


def write_report(results: list[dict], gateway: PaidGateway) -> str:
    lines = [
        "# Rust and Python RAG: real answers",
        "",
        f"Step B, {datetime.now().astimezone():%Y-%m-%d %H:%M %Z}. Written by"
        " `backend/scripts/compare_rag.py --paid`.",
        "",
        f"Models: {' and '.join(f'`{model}`' for model in ALLOWED_MODELS.values())}. Knowledge"
        " data: a disposable copy of the local tables. Response times include sign-in and a local"
        " gateway, and the engines took turns going first.",
        "",
    ]
    if gateway.stop_reason:
        lines += [f"> **Stopped early:** {gateway.stop_reason}. The results are incomplete.", ""]
    lines += ["## Summary", "", *summary(results, gateway), "", "## Questions", ""]
    for result in results:
        item = result["item"]
        rust, python = describe(result["rust"]), describe(result["python"])
        expected = (
            f"an answer from {', '.join(item['expected_docs'])}"
            if item["expect_answer"]
            else "a statement that the documents do not cover this"
        )
        lines += [
            f"### {item['id']}: {cell(item['question'])}",
            "",
            f"Expected: {expected}.",
            "",
            "| | Rust | Python | Your review |",
            "|---|---|---|---|",
            f"| **Answer** | {rust['answer']} | {python['answer']} | Supported by sources? Rust:"
            " &nbsp; Python:<br>Better: |",
            f"| **Sources** | {rust['sources']} | {python['sources']} | |",
            f"| **Result** | {rust['status']} | {python['status']} | |",
            f"| **Time** | {rust['time']} | {python['time']} | |",
            "",
        ]
    return "\n".join(lines)
