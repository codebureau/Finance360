"""The bearer guard on ``/mcp`` and nothing else (ADR-0027 section 3).

Every request must carry ``Authorization: Bearer <Access token>``. No token, or a bad, expired,
revoked or wrong-scope one, gets the same 401 (the reason is never told). Expiry and revocation are
checked on every request, by ``capabilities.auth.tokens.authenticate``. A token that passes is rate
limited per token (429 with ``Retry-After``), then the request goes to the MCP app with the caller
set for the tool that runs.

The guard is the only thing that sets ``CALLER``; a tool reads it to audit its call.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime

import anyio.to_thread
from sqlalchemy.orm import Session, sessionmaker
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from finance360.capabilities.auth import tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.auth.ratelimit import RateLimiter
from finance360.core.models.access_token import SCOPE_PROFILES


@dataclass(frozen=True)
class Caller:
    """The Access token a request authenticated with (ids only: never the token)."""

    token_id: int
    login_id: int


#: Set by ``BearerGuard`` for the request being served; None outside one.
CALLER: ContextVar[Caller | None] = ContextVar("mcp_caller", default=None)

_UNAUTHORISED = {"message": "A valid Access token is needed."}


def bearer_token(authorization: str | None) -> str | None:
    """The token in an ``Authorization: Bearer <token>`` header, or None."""
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    value = value.strip()
    if scheme.lower() != "bearer" or not value:
        return None
    return value


class BearerGuard:
    """An ASGI app: authenticate, rate limit, then hand on to ``inner()`` (None while the MCP app is
    not running, which answers 503)."""

    def __init__(
        self,
        inner: Callable[[], ASGIApp | None],
        factory: Callable[[Scope], sessionmaker[Session]],
        *,
        limiter: RateLimiter | None = None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utcnow,
        scope_needed: str = SCOPE_PROFILES,
    ) -> None:
        self._inner = inner
        self._factory = factory
        self.limiter = limiter or RateLimiter()
        self._clock = clock
        self._now = now
        self._scope_needed = scope_needed

    def _authenticate(self, scope: Scope, token: str) -> Caller | None:
        with self._factory(scope).begin() as session:
            row = tokens.authenticate(session, token, self._now(), self._scope_needed)
            return Caller(row.id, row.login_id) if row is not None else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        token = bearer_token(Headers(scope=scope).get("authorization"))
        caller = await anyio.to_thread.run_sync(self._authenticate, scope, token) if token else None
        if caller is None:
            response = JSONResponse(
                _UNAUTHORISED, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
            return await response(scope, receive, send)
        now = self._clock()
        if not self.limiter.allow(caller.token_id, now):
            response = JSONResponse(
                {"message": "Too many calls. Slow down."},
                status_code=429,
                headers={"Retry-After": str(self.limiter.retry_after(caller.token_id, now))},
            )
            return await response(scope, receive, send)
        app = self._inner()
        if app is None:
            response = JSONResponse({"message": "Not available."}, status_code=503)
            return await response(scope, receive, send)
        marker = CALLER.set(caller)
        try:
            await app(scope, receive, send)
        finally:
            CALLER.reset(marker)
