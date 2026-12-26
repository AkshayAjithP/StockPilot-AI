"""OpenRouter calls, mirroring `ai-service/src/openrouter.rs`.

Uses `http.client` so the socket timeout can shrink as the budget runs out. A
plain timeout limits each wait only, so a slow trickle of bytes could outlast it.
"""

import http.client
import json
import math
import ssl
from typing import Any
from urllib.parse import urlsplit

from app.rag.deadline import Deadline
from app.rag.errors import RagFailedError, RagTimeoutError
from app.rag.text import trim

EMBEDDING_RETRIES = 3
CHAT_RETRIES = 2
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_READ_SIZE = 64 * 1024


class _ConnectError(Exception):
    """Could not connect. Nothing was sent, so retrying is safe."""


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-finite number: {name}")


class OpenRouterClient:
    def __init__(self, base_url: str, api_key: str) -> None:
        parts = urlsplit(base_url)
        self._https = parts.scheme == "https"
        self._host = parts.hostname or ""
        self._port = parts.port
        self._path = parts.path.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Title": "StockPilot AI",
            "Connection": "close",
        }
        self._tls = ssl.create_default_context() if self._https else None

    def embed(self, text: str, *, model: str, dimensions: int, deadline: Deadline) -> list[float]:
        body = self._post(
            "/embeddings",
            {"model": model, "input": [text], "dimensions": dimensions},
            retries=EMBEDDING_RETRIES,
            deadline=deadline,
        )
        try:
            items = sorted(body["data"], key=lambda item: item["index"])
            vectors = [[float(number) for number in item["embedding"]] for item in items]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise RagFailedError("embedding_malformed") from exc
        if len(vectors) != 1:
            raise RagFailedError("embedding_count_mismatch")
        if len(vectors[0]) != dimensions:
            raise RagFailedError("embedding_dimension_mismatch")
        if not all(math.isfinite(number) for number in vectors[0]):
            raise RagFailedError("embedding_not_finite")
        return vectors[0]

    def chat(self, messages: list[dict[str, str]], *, model: str, deadline: Deadline) -> str:
        body = self._post(
            "/chat/completions",
            {"model": model, "messages": messages, "temperature": 0.1},
            retries=CHAT_RETRIES,
            deadline=deadline,
        )
        try:
            choices = body["choices"]
            content = choices[0]["message"].get("content") if choices else None
            answer = trim(content or "")
        except (KeyError, TypeError, AttributeError) as exc:
            raise RagFailedError("chat_malformed") from exc
        if not answer:
            raise RagFailedError("chat_empty")
        return answer

    def _post(
        self, path: str, payload: dict[str, Any], *, retries: int, deadline: Deadline
    ) -> Any:
        data = json.dumps(payload).encode("utf-8")
        attempt = 0
        while True:
            try:
                status, raw = self._send(path, data, deadline)
            except _ConnectError as exc:
                error = RagFailedError("openrouter_unreachable")
                error.__cause__ = exc.__cause__
                retryable = True
            else:
                if 200 <= status < 300:
                    try:
                        return json.loads(raw, parse_constant=_reject_constant)
                    except ValueError as exc:
                        raise RagFailedError("openrouter_invalid_json") from exc
                error = RagFailedError(
                    f"openrouter_status_{status}",
                    detail=raw.decode("utf-8", errors="replace")[:400],
                )
                retryable = status == 429 or status >= 500
            if not retryable or attempt >= retries:
                raise error
            try:
                deadline.sleep(0.2 * 2**attempt)
            except RagTimeoutError as exc:
                raise exc from error
            attempt += 1

    def _send(self, path: str, data: bytes, deadline: Deadline) -> tuple[int, bytes]:
        timeout = deadline.remaining()
        if self._https:
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                self._host, self._port, timeout=timeout, context=self._tls
            )
        else:
            connection = http.client.HTTPConnection(self._host, self._port, timeout=timeout)
        try:
            try:
                connection.connect()
            except TimeoutError as exc:
                raise RagTimeoutError("openrouter_timeout") from exc
            except OSError as exc:
                raise _ConnectError from exc
            # Kept because http.client drops its own reference before the body is read.
            sock = connection.sock
            try:
                sock.settimeout(deadline.remaining())
                connection.request("POST", self._path + path, body=data, headers=self._headers)
                sock.settimeout(deadline.remaining())
                response = connection.getresponse()
                with response:
                    chunks: list[bytes] = []
                    size = 0
                    while True:
                        left = deadline.remaining()
                        if response.isclosed():
                            break
                        sock.settimeout(left)
                        chunk = response.read1(_READ_SIZE)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > _MAX_RESPONSE_BYTES:
                            raise RagFailedError("openrouter_response_too_large")
                        chunks.append(chunk)
                    return response.status, b"".join(chunks)
            except TimeoutError as exc:
                raise RagTimeoutError("openrouter_timeout") from exc
            except (OSError, http.client.HTTPException) as exc:
                raise RagFailedError("openrouter_connection_lost") from exc
        finally:
            connection.close()
