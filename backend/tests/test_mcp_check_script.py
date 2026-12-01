"""Tests for scripts/mcp_check.py: the status-to-message mapping, the exit code and the guards that
need no network. The call itself is faked at the outside edge (the HTTP opener)."""

import importlib.util
import ssl
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "mcp_check.py"
_spec = importlib.util.spec_from_file_location("mcp_check_script", _SCRIPT)
assert _spec is not None and _spec.loader is not None
mcp_check = importlib.util.module_from_spec(_spec)
sys.modules["mcp_check_script"] = mcp_check
_spec.loader.exec_module(mcp_check)

TOKEN = "f360_synthetic-not-a-real-token"
ENV = {"FINANCE360_MCP_TOKEN": TOKEN}


@pytest.mark.parametrize(
    ("status", "words"),
    [
        (200, "token and the route work"),
        (401, "wrong, expired or revoked"),
        (421, "not on the instance's allowed hosts"),
        (500, "Unexpected reply"),
    ],
)
def test_each_status_is_explained(status: int, words: str) -> None:
    assert words in mcp_check.meaning(status)


def test_only_a_200_exits_zero() -> None:
    assert mcp_check.exit_code(200) == 0
    assert all(mcp_check.exit_code(s) != 0 for s in (None, 401, 421, 500, 204))


@pytest.mark.parametrize(
    ("given", "url"),
    [
        ("https://host.example:8443/mcp", "https://host.example:8443/mcp"),
        ("https://host.example:8443", "https://host.example:8443/mcp"),
        ("https://host.example:8443/", "https://host.example:8443/mcp"),
        ("host.example:8443", "https://host.example:8443/mcp"),
    ],
)
def test_the_url_is_completed(given: str, url: str) -> None:
    assert mcp_check.endpoint(given) == url


def fake_check(monkeypatch: pytest.MonkeyPatch, status: int | None) -> list[Any]:
    calls: list[Any] = []

    def check(url: str, token: str) -> tuple[int | None, str]:
        calls.append((url, token))
        return status, mcp_check.meaning(status or 0)

    monkeypatch.setattr(mcp_check, "check", check)
    return calls


def test_a_good_token_prints_the_status_and_never_the_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = fake_check(monkeypatch, 200)
    assert mcp_check.main(["host.example:8443"], ENV) == 0
    out = capsys.readouterr()
    assert out.out.startswith("200: OK")
    assert TOKEN not in out.out + out.err
    assert calls == [("https://host.example:8443/mcp", TOKEN)]


def test_a_refused_token_exits_nonzero_with_its_meaning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_check(monkeypatch, 401)
    assert mcp_check.main(["https://h.example:1/mcp"], ENV) == 1
    assert "expired or revoked" in capsys.readouterr().out


def test_a_missing_token_or_argument_is_a_usage_error_not_a_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_check(monkeypatch, 200)
    assert mcp_check.main(["https://h.example:1/mcp"], {}) == 2
    assert mcp_check.main([], ENV) == 2
    assert calls == []


def test_a_plain_http_url_is_refused_before_the_token_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_check(monkeypatch, 200)
    assert mcp_check.main(["http://h.example:1/mcp"], ENV) == 2
    assert calls == []


def test_an_untrusted_certificate_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: Any, **__: Any) -> Any:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("self-signed certificate"))

    monkeypatch.setattr(mcp_check.urllib.request, "urlopen", refuse)
    status, message = mcp_check.check("https://h.example:1/mcp", TOKEN)
    assert status is None and "not trusted" in message and TOKEN not in message


def test_an_http_error_reply_is_its_status(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: Any, **__: Any) -> Any:
        raise urllib.error.HTTPError("https://h.example:1/mcp", 421, "Misdirected", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(mcp_check.urllib.request, "urlopen", refuse)
    assert mcp_check.check("https://h.example:1/mcp", TOKEN)[0] == 421
