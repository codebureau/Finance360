"""``/mcp`` (ADR-0027 section 2): the Python MCP SDK's streamable HTTP app, stateless, mounted in
the app behind the bearer guard.

``Mcp`` is the one object ``main.py`` holds. It is the guarded ASGI endpoint of the ``/mcp`` route,
and its ``running`` context (entered in the app's lifespan, once the database is ready) builds the
SDK server, runs its session manager and makes it reachable. One process: nothing else is started.

The SDK checks the ``Host`` and ``Origin`` headers against the same allowed-hosts list the app
uses (DNS-rebinding protection); the app's own host check runs first, for every route.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterable
from contextlib import asynccontextmanager
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from finance360.mcp.guard import BearerGuard
from finance360.mcp.tools import register_tools

PATH = "/mcp"
SERVER_NAME = "Finance360"


def transport_security(allowed_hosts: Iterable[str]) -> TransportSecuritySettings:
    """The SDK's DNS-rebinding settings from the app's allowed hosts: an entry without a port
    allows any port, as ``hosts.host_allowed`` does. An ``Origin`` (browsers only; a client sends
    none) must be one of the allowed hosts too."""
    hosts: list[str] = []
    origins: list[str] = []
    for entry in allowed_hosts:
        variants = [entry] if ":" in entry else [entry, f"{entry}:*"]
        for host in variants:
            hosts.append(host)
            origins += [f"http://{host}", f"https://{host}"]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts, allowed_origins=origins
    )


class Mcp:
    """The ``/mcp`` endpoint: a bearer guard in front of the SDK app while it runs."""

    def __init__(self, allowed_hosts: Iterable[str]) -> None:
        self._allowed_hosts = tuple(allowed_hosts)
        self._app: ASGIApp | None = None
        self.guard = BearerGuard(
            lambda: self._app, lambda scope: scope["app"].state.session_factory
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.guard(scope, receive, send)

    @asynccontextmanager
    async def running(self, factory: sessionmaker[Session], data_dir: Path) -> AsyncGenerator[None]:
        """Serve ``/mcp`` for the life of the ``with``. The SDK's session manager can run only
        once, so a fresh server is built each time the app starts."""
        server = MCPServer(SERVER_NAME)
        register_tools(server, factory, data_dir)
        app = server.streamable_http_app(
            streamable_http_path=PATH,
            stateless_http=True,
            json_response=True,
            transport_security=transport_security(self._allowed_hosts),
        )
        async with server.session_manager.run():
            self._app = app
            try:
                yield
            finally:
                self._app = None
