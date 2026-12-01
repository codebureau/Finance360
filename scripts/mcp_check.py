"""Check an MCP Access token against the instance's /mcp route (docs/mcp-setup.md, step 4).

Standard library only, so it runs on a Windows machine with Python 3.10 or later and nothing
installed. It reads the token from the ``FINANCE360_MCP_TOKEN`` environment variable (never an
argument, so it stays out of shell history), POSTs a JSON-RPC ``tools/list`` with it, and says what
the HTTP status means. Exit 0 only on 200. The token is never printed.

    python scripts/mcp_check.py https://<host>:<port>/mcp

The certificate is checked against the operating system's store (on Windows, the one the instance's
root certificate is installed into): verification is never turned off, and a plain ``http`` URL is
refused because the token is a bearer credential.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping

TOKEN_VARIABLE = "FINANCE360_MCP_TOKEN"  # noqa: S105 - the variable's name, not a secret
DEFAULT_PATH = "/mcp"
TIMEOUT_SECONDS = 15

#: What each status means for the person checking a token. Anything else is named, not guessed at.
MEANINGS = {
    200: "OK: the token and the route work.",
    401: "The token is wrong, expired or revoked (the reply never says which).",
    421: "The host is not on the instance's allowed hosts.",
}
TLS_MEANING = (
    "The certificate is not trusted: install the instance's root certificate into the "
    "operating system's trusted store (docs/mcp-setup.md, step 1)."
)


def meaning(status: int) -> str:
    return MEANINGS.get(status, "Unexpected reply: the route is not answering as an MCP server.")


def exit_code(status: int | None) -> int:
    """0 only for a 200; 1 for any other reply or no reply."""
    return 0 if status == 200 else 1


def endpoint(argument: str) -> str:
    """The URL to call: ``host:port`` becomes ``https://host:port/mcp``, and a URL with no path
    gets ``/mcp``."""
    url = argument if "://" in argument else f"https://{argument}"
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    return f"{scheme}://{host}{slash + path if slash and path else DEFAULT_PATH}"


def check(url: str, token: str) -> tuple[int | None, str]:
    """Call the route. Returns (HTTP status or None, what it means). Never includes the token."""
    # S310: ``main`` refuses anything but an https URL before this is called.
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    context = ssl.create_default_context()  # the OS store; verification stays on
    try:
        with urllib.request.urlopen(  # noqa: S310
            request, context=context, timeout=TIMEOUT_SECONDS
        ) as reply:
            return reply.status, meaning(reply.status)
    except urllib.error.HTTPError as error:
        return error.code, meaning(error.code)
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            return None, TLS_MEANING
        return None, f"Could not connect ({type(error.reason).__name__}): check the host and port."
    except TimeoutError:
        return None, "Could not connect (timed out): check the host and port."


def main(argv: list[str], environ: Mapping[str, str] | None = None) -> int:
    environ = os.environ if environ is None else environ
    if len(argv) != 1:
        print("Usage: python scripts/mcp_check.py https://<host>:<port>/mcp", file=sys.stderr)
        return 2
    token = environ.get(TOKEN_VARIABLE, "")
    if not token:
        print(f"{TOKEN_VARIABLE} is not set (docs/mcp-setup.md, step 3).", file=sys.stderr)
        return 2
    url = endpoint(argv[0])
    if not url.startswith("https://"):
        print("Refusing a plain http URL: the token is a bearer credential.", file=sys.stderr)
        return 2
    status, message = check(url, token)
    print(f"{status if status is not None else 'no reply'}: {message}")
    return exit_code(status)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
