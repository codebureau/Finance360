"""A modest per-key rate limit (ADR-0027 section 3): a sliding window, in memory.

Pure: the caller passes the time. The app runs as one process, so a plain dict is the whole state;
a restart forgives everything, which is fine for a guard against a runaway client, not an attack
defence (the token's strength and expiry are that).
"""

from __future__ import annotations

from collections import deque
from datetime import timedelta

#: The most calls one Access token may make to ``/mcp`` in ``MCP_WINDOW``. A conversation that
#: authors a profile makes a handful of calls a minute; this only stops a loop.
MCP_CALLS_PER_WINDOW = 60
MCP_WINDOW = timedelta(minutes=1)


class RateLimiter:
    def __init__(self, limit: int = MCP_CALLS_PER_WINDOW, window: timedelta = MCP_WINDOW) -> None:
        self._limit = limit
        self._window = window
        self._calls: dict[int, deque[float]] = {}

    def allow(self, key: int, now: float) -> bool:
        """Count a call at ``now`` (seconds, any monotonic clock) and say whether it may proceed.
        A refused call is not counted, so a client that backs off recovers at once."""
        calls = self._calls.setdefault(key, deque())
        horizon = now - self._window.total_seconds()
        while calls and calls[0] <= horizon:
            calls.popleft()
        if len(calls) >= self._limit:
            return False
        calls.append(now)
        return True

    def retry_after(self, key: int, now: float) -> int:
        """Whole seconds until the oldest counted call leaves the window (at least 1)."""
        calls = self._calls.get(key)
        if not calls:
            return 1
        return max(1, int(calls[0] + self._window.total_seconds() - now) + 1)
