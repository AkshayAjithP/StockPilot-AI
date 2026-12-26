"""Python RAG errors.

`public_message` and `status_code` are safe for the browser. `detail` may hold
upstream text, so it is left out of `str()` and must be redacted before logging.
"""


class RagError(Exception):
    status_code = 503
    public_message = "Python RAG is temporarily unavailable."
    retry_after_seconds: int | None = None

    def __init__(self, reason: str, *, detail: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class RagUnavailableError(RagError):
    """Disabled, or a setting is missing or invalid."""

    public_message = (
        "Python RAG is not available. Choose Rust RAG or contact your administrator."
    )


class RagBusyError(RagError):
    public_message = "Python RAG is busy. Please try again shortly."
    retry_after_seconds = 5


class RagFailedError(RagError):
    """The database or OpenRouter failed."""


class RagTimeoutError(RagError):
    status_code = 504
    public_message = "Python RAG took too long. Please try again."


class RagInvalidQuestionError(RagError):
    status_code = 400
    public_message = "Invalid question."
