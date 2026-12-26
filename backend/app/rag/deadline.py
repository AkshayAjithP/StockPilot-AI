"""One time budget shared by every step of a request."""

import time

from app.rag.errors import RagTimeoutError


class Deadline:
    def __init__(self, seconds: float) -> None:
        self._expires_at = time.monotonic() + seconds

    def remaining(self) -> float:
        """Seconds left. Raises when none are, so callers never start a hopeless step."""
        left = self._expires_at - time.monotonic()
        if left <= 0:
            raise RagTimeoutError("budget_exhausted")
        return left

    def sleep(self, seconds: float) -> None:
        if seconds >= self.remaining():
            raise RagTimeoutError("budget_exhausted")
        time.sleep(seconds)
