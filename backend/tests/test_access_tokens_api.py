"""Access tokens and ``/mcp`` over HTTP against a real temporary SQLite database (ADR-0027).

Settings routes (owner Session only), the bearer guard on ``/mcp`` and nowhere else, the three
read-only tools, and the audit rows. The tokens here are minted by the app and discarded with the
temporary data directory; nothing is a real credential.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update

from finance360.capabilities.auth import tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.auth.ratelimit import RateLimiter
from finance360.config import Settings
from finance360.core.db import Base
from finance360.core.models.access_token import AccessToken
from finance360.core.models.auth import AuthEvent
from finance360.main import create_app
from support import TestClient, as_owner

pytestmark = pytest.mark.usefixtures("fast_hash")

PASSWORD = "synthetic-test-passphrase"
JSON_RPC = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    settings = Settings(
        data_dir=tmp_path / "data",
        port=8000,
        git_sha="dev",
        static_dir=None,
        owner_password=PASSWORD,
        cookie_secure=False,
    )
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Signed in as the owner (Login 1, seeded at start-up), no Origin sent by default."""
    with TestClient(as_owner(app)) as c:
        yield c


def owner_post(client: TestClient, path: str, body: dict[str, Any] | None = None):  # noqa: ANN201
    return client.post(path, json=body or {}, headers={"Origin": "http://localhost"})


def make_token(client: TestClient, label: str = "Sample laptop", **body: Any) -> dict[str, Any]:
    response = owner_post(client, "/api/access-tokens", {"label": label, **body})
    assert response.status_code == 201, response.text
    return response.json()


def lifetime_days(token: dict[str, Any]) -> int:
    return (
        datetime.fromisoformat(token["expires_at"]) - datetime.fromisoformat(token["created_at"])
    ).days


def rpc(client: TestClient, token: str | None, method: str, params: dict[str, Any] | None = None):  # noqa: ANN201
    headers = {**JSON_RPC, **({"Authorization": f"Bearer {token}"} if token else {})}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", content=json.dumps(body), headers=headers)


def call(client: TestClient, token: str, tool: str) -> dict[str, Any]:
    response = rpc(client, token, "tools/call", {"name": tool, "arguments": {}})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def events(app: FastAPI, kind: str | None = None) -> list[AuthEvent]:
    with app.state.session_factory() as s:
        query = select(AuthEvent).order_by(AuthEvent.id)
        if kind:
            query = query.where(AuthEvent.kind == kind)
        return list(s.scalars(query))


def row_counts(app: FastAPI, *, except_tables: tuple[str, ...]) -> dict[str, int]:
    with app.state.session_factory() as s:
        return {
            t.name: s.scalar(select(func.count()).select_from(t)) or 0
            for t in Base.metadata.sorted_tables
            if t.name not in except_tables
        }


# --- Settings, Access tokens ---------------------------------------------------------------


def test_a_token_is_created_shown_once_and_stored_only_as_its_hash(
    app: FastAPI, client: TestClient
) -> None:
    created = make_token(client)
    token = created["token"]
    assert token.startswith("f360_") and created["scopes"] == ["mcp:profiles"]
    assert created["status"] == "active" and created["last_used_at"] is None
    listed = client.get("/api/access-tokens").json()
    assert [t["id"] for t in listed] == [created["id"]]
    assert "token" not in listed[0] and token not in json.dumps(listed)
    assert listed[0]["prefix"] == token[:9] and listed[0]["prefix"] != token
    with app.state.session_factory() as s:
        row = s.scalars(select(AccessToken)).one()
        stored = {c.name: getattr(row, c.name) for c in AccessToken.__table__.columns}
    assert stored["token_hash"] == tokens.hash_token(token)
    assert token not in json.dumps(stored, default=str)


def test_the_default_lifetime_is_ninety_days_and_a_year_is_the_most(client: TestClient) -> None:
    default = make_token(client)
    year = make_token(client, days=365)
    assert lifetime_days(default) == 90 and lifetime_days(year) == 365


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"label": "x", "days": 366}, "days"),
        ({"label": "x", "days": 0}, "days"),
        ({"label": "   "}, "label"),
        ({"label": "y" * 81}, "label"),
    ],
)
def test_a_bad_token_request_is_refused_in_the_shared_error_shape(
    client: TestClient, body: dict[str, Any], field: str
) -> None:
    response = owner_post(client, "/api/access-tokens", body)
    assert response.status_code == 422
    assert [e["field"] for e in response.json()["errors"]] == [field]
    assert client.get("/api/access-tokens").json() == []


def test_creating_and_revoking_are_audited_without_the_token(
    app: FastAPI, client: TestClient
) -> None:
    created = make_token(client)
    revoked = owner_post(client, f"/api/access-tokens/{created['id']}/revoke")
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    kinds = [e.kind for e in events(app) if e.kind.startswith("token_")]
    assert kinds == ["token_created", "token_revoked"]
    for event in events(app):
        assert created["token"] not in json.dumps(event.detail)
    assert events(app, "token_created")[0].detail["token_id"] == created["id"]


def test_revoking_twice_records_once_and_an_unknown_token_is_404(
    app: FastAPI, client: TestClient
) -> None:
    created = make_token(client)
    for _ in range(2):
        assert owner_post(client, f"/api/access-tokens/{created['id']}/revoke").status_code == 200
    assert len(events(app, "token_revoked")) == 1
    assert owner_post(client, "/api/access-tokens/999/revoke").status_code == 404


def test_an_access_token_cannot_reach_the_api_or_make_tokens(app: FastAPI) -> None:
    with TestClient(as_owner(app)) as client:
        token = make_token(client)["token"]
        app.dependency_overrides.clear()  # from here only the bearer is offered, no Session
        bearer = {"Authorization": f"Bearer {token}", "Origin": "http://localhost"}
        assert client.get("/api/access-tokens", headers=bearer).status_code == 401
        made = client.post("/api/access-tokens", json={"label": "x"}, headers=bearer)
        assert made.status_code == 401
        assert client.post("/api/access-tokens/1/revoke", headers=bearer).status_code == 401
        assert client.get("/api/document-profiles", headers=bearer).status_code == 401
        assert client.get("/api/household", headers=bearer).status_code == 401
    assert len(events(app, "token_created")) == 1  # the one made with the Session


# --- the bearer guard on /mcp ----------------------------------------------------------------


def test_no_token_and_a_bad_token_are_refused_with_the_same_401(client: TestClient) -> None:
    refused = [
        rpc(client, None, "tools/list"),
        rpc(client, "f360_not-a-real-token", "tools/list"),
        rpc(client, "", "tools/list"),
    ]
    assert [r.status_code for r in refused] == [401, 401, 401]
    assert {r.text for r in refused} == {refused[0].text}
    assert refused[0].headers["www-authenticate"] == "Bearer"
    basic = client.post("/mcp", content="{}", headers={**JSON_RPC, "Authorization": "Basic abc"})
    assert basic.status_code == 401


def test_a_valid_token_lists_the_read_only_tools_and_the_two_that_propose(
    client: TestClient,
) -> None:
    token = make_token(client)["token"]
    response = rpc(client, token, "tools/list")
    assert response.status_code == 200
    listed = response.json()["result"]["tools"]
    assert sorted(t["name"] for t in listed) == [
        "get_import_profile_schema",
        "get_profile_schema",
        "list_fill_targets",
        "list_import_targets",
        "list_library_documents",
        "list_profiles",
        "propose_import_profile",
        "propose_profile",
        "read_document_words",
        "read_file_rows",
        "test_import_profile",
        "test_profile",
    ]  # no tool activates or edits a profile, or writes a figure or a record
    writes = sorted(t["name"] for t in listed if t["annotations"]["readOnlyHint"] is not True)
    assert writes == ["propose_import_profile", "propose_profile"]  # the only tools that write
    propose = next(t for t in listed if t["name"] == "propose_profile")
    assert propose["annotations"]["destructiveHint"] is False


def test_an_expired_token_is_refused_on_the_very_next_call(
    app: FastAPI, client: TestClient
) -> None:
    created = make_token(client)
    assert rpc(client, created["token"], "tools/list").status_code == 200
    with app.state.session_factory.begin() as s:
        s.execute(update(AccessToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    assert rpc(client, created["token"], "tools/list").status_code == 401
    assert client.get("/api/access-tokens").json()[0]["status"] == "expired"


def test_a_revoked_token_is_refused_on_the_very_next_call(client: TestClient) -> None:
    created = make_token(client)
    assert rpc(client, created["token"], "tools/list").status_code == 200
    owner_post(client, f"/api/access-tokens/{created['id']}/revoke")
    assert rpc(client, created["token"], "tools/list").status_code == 401


def test_a_token_without_the_scope_is_refused(app: FastAPI, client: TestClient) -> None:
    created = make_token(client)
    with app.state.session_factory.begin() as s:
        s.execute(update(AccessToken).values(scopes=["mcp:something-else"]))
    assert rpc(client, created["token"], "tools/list").status_code == 401


def test_the_last_use_is_recorded_and_shown_in_settings(client: TestClient) -> None:
    created = make_token(client)
    assert client.get("/api/access-tokens").json()[0]["last_used_at"] is None
    rpc(client, created["token"], "tools/list")
    assert client.get("/api/access-tokens").json()[0]["last_used_at"] is not None


def test_calls_over_the_rate_limit_get_429_with_retry_after(
    app: FastAPI, client: TestClient
) -> None:
    token = make_token(client)["token"]
    app.state.mcp.guard.limiter = RateLimiter(limit=2, window=timedelta(minutes=1))
    assert [rpc(client, token, "tools/list").status_code for _ in range(3)] == [200, 200, 429]
    limited = rpc(client, token, "tools/list")
    assert int(limited.headers["retry-after"]) >= 1
    other = make_token(client, "Second")["token"]  # its own budget
    assert rpc(client, other, "tools/list").status_code == 200


def test_a_host_that_is_not_allowed_is_refused_before_the_token_is_looked_at(
    client: TestClient,
) -> None:
    token = make_token(client)["token"]
    response = client.post(
        "/mcp",
        content="{}",
        headers={**JSON_RPC, "Authorization": f"Bearer {token}", "Host": "attacker.example"},
    )
    assert response.status_code == 421


def test_the_tools_answer_with_targets_row_groups_the_schema_and_profiles(
    client: TestClient,
) -> None:
    token = make_token(client)["token"]
    targets = {t["key"]: t for t in call(client, token, "list_fill_targets")["targets"]}
    assert {"position.super_statement", "tax.income_statement"} <= targets.keys()
    statement = targets["position.super_statement"]
    assert {"key": "closing", "type": "money"} in statement["fields"]
    options = next(g for g in statement["row_groups"] if g["key"] == "options")
    columns = {c["key"]: c for c in options["columns"]}
    assert columns["name"]["type"] == "text" and columns["value"]["type"] == "money"
    assert options["checks"], "the row checks and their tolerances are shown"
    schema = call(client, token, "get_profile_schema")
    assert schema["vocabulary"]["pairs"] == ["same_row", "next_line", "in_sentence"]
    assert "fields" in schema["schema"]["properties"]
    profiles = call(client, token, "list_profiles")["profiles"]
    shipped = next(p for p in profiles if p["source"] == "shipped")
    assert shipped["key"] == "ato-income-statement" and shipped["claim"]
    assert shipped["example"]["key"] == shipped["key"]


def test_every_tool_call_is_audited_with_ids_and_counts_and_nothing_is_written(
    app: FastAPI, client: TestClient
) -> None:
    token = make_token(client)["token"]
    quiet = ("auth_event", "access_token")
    before = row_counts(app, except_tables=quiet)
    for tool in ("list_fill_targets", "get_profile_schema", "list_profiles"):
        call(client, token, tool)
    assert row_counts(app, except_tables=quiet) == before  # no record, figure or profile written
    calls = events(app, "mcp_call")
    assert [e.detail["tool"] for e in calls] == [
        "list_fill_targets",
        "get_profile_schema",
        "list_profiles",
    ]
    assert all(e.detail["outcome"] == "ok" and e.detail["token_id"] == 1 for e in calls)
    assert calls[0].detail["count"] >= 2 and calls[2].detail["count"] >= 1
    assert set().union(*(e.detail for e in calls)) <= {"token_id", "tool", "outcome", "count"}
    assert all(e.login_id == 1 for e in calls)
    assert all(token not in json.dumps(e.detail) for e in events(app))


def test_a_failing_tool_is_still_audited_as_an_error(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from finance360.capabilities.documents import service as documents

    def boom() -> None:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(documents, "all_targets", boom)
    token = make_token(client)["token"]
    result = rpc(client, token, "tools/call", {"name": "list_fill_targets", "arguments": {}})
    assert result.json()["result"]["isError"] is True
    [event] = events(app, "mcp_call")
    assert event.detail == {"token_id": 1, "tool": "list_fill_targets", "outcome": "error"}


def test_a_token_never_reaches_the_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    created = make_token(client)
    call(client, created["token"], "list_profiles")
    rpc(client, created["token"] + "x", "tools/list")
    assert created["token"] not in caplog.text


def test_a_host_side_password_reset_leaves_an_old_token_refused_on_mcp(
    app: FastAPI, client: TestClient, tmp_path: Path
) -> None:
    import finance360.auth as auth_cli

    token = make_token(client)["token"]
    assert rpc(client, token, "tools/list").status_code == 200
    assert auth_cli.reset_password(tmp_path / "data", "synthetic-new-passphrase") == 1
    assert rpc(client, token, "tools/list").status_code == 401
    assert client.get("/api/access-tokens").json()[0]["status"] == "revoked"
