"""``propose_profile`` over ``/mcp`` against a real temporary SQLite database and the synthetic
household (ADR-0027 sections 2, 3 and 5, issue #18): a good draft is stored as an inactive Proposed
profile from the agent, a failing one is refused and leaves nothing, a token cannot activate, and no
value reaches the snapshot, the audit rows or the logs. Every document, profile and number is
invented."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from test_mcp_documents import (
    SUPER_PROFILE,
    add,
    call,
    calls,
    library_ids,
    refused,
    row_counts,
    rpc,
)

from finance360.capabilities.auth import logins, tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.auth.ratelimit import RateLimiter
from finance360.capabilities.documents import store
from finance360.core.models.audit import AuditEvent
from finance360.core.models.auth import AuthEvent
from finance360.core.models.document_profile import DocumentProfile
from finance360.mcp import tools
from support import TestClient

pytestmark = pytest.mark.usefixtures("fast_hash")

PLANTED = "Zanzibarquux"
AMOUNT = "7,654,321.09"
KEY = "mcp-proposed-layout"


@pytest.fixture
def token(started_household: TestClient) -> str:
    """An Access token minted through the service for a synthetic Login."""
    now = utcnow()
    with started_household.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        login = logins.create_login(s, "synthetic-test-passphrase", now=now, event=None)
        _, secret = tokens.create(s, login.id, "Sample laptop", None, now=now)
    return secret


def draft(**changes: Any) -> dict[str, Any]:
    """The synthetic super statement's profile under a key the household does not already hold
    (it is saved there as a Proposed profile)."""
    return {**SUPER_PROFILE, "key": KEY, **changes}


def rows(client: TestClient) -> list[DocumentProfile]:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        found = list(s.scalars(select(DocumentProfile).where(DocumentProfile.key == KEY)))
        s.expunge_all()
        return found


def propose(client: TestClient, token: str, document: int, **changes: Any) -> dict[str, Any]:
    return call(client, token, "propose_profile", profile=draft(**changes), document_id=document)


def super_document(client: TestClient) -> int:
    return library_ids(client)["super_statement_sample.pdf"]


# --- accepted ---------------------------------------------------------------------------------


def test_a_good_draft_is_saved_as_an_inactive_proposed_profile_from_the_agent_and_audited(
    started_household: TestClient, token: str
) -> None:
    doc = super_document(started_household)
    out = propose(started_household, token, doc)
    assert (out["proposed"], out["active"], out["status"]) == (True, False, "proposed")
    assert (out["key"], out["version"], out["outcome"]) == (KEY, 1, "ok")

    [row] = rows(started_household)
    assert (row.id, row.source, row.proposed_token_id, row.proposed_by) == (
        out["profile_id"],
        "mcp",
        1,
        "token:1",
    )
    assert row.activated_at is None and row.ended_at is None  # inactive: nothing reads with it
    assert row.test_document_id == doc and row.test_snapshot["outcome"] == "ok"
    assert row.profile_json["key"] == KEY

    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        [event] = s.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_type == "document_profile", AuditEvent.actor_kind == "agent"
            )
        )
        [call_row] = [e for e in calls(started_household) if e.detail["tool"] == "propose_profile"]
    assert (event.actor_kind, event.actor_ref, event.source, event.action) == (
        "agent",
        "token:1",
        "mcp",
        "create",
    )
    assert event.entity_id == row.id and event.after["status"] == "proposed"
    assert call_row.detail["outcome"] == "ok" and call_row.detail["token_id"] == 1
    assert (call_row.detail["profile_id"], call_row.detail["document_id"]) == (row.id, doc)

    shown = started_household.get("/api/audit/auth-events", params={"kind": "mcp_call"}).json()
    assert any(e["detail"].get("profile_id") == row.id for e in shown["items"])  # Audit trail too

    # the owner sees it in Settings as a Proposed profile with its source and its snapshot
    detail = started_household.get(f"/api/document-profiles/{row.id}").json()
    assert (detail["status"], detail["source"], detail["proposed_by"]) == (
        "proposed",
        "mcp",
        "token:1",
    )
    assert detail["test_snapshot"]["outcome"] == "ok"
    assert detail["test_document"]["id"] == doc
    listed = {p["id"]: p for p in started_household.get("/api/document-profiles").json()}
    assert listed[row.id]["status"] == "proposed" and listed[row.id]["source"] == "mcp"
    tool = call(started_household, token, "list_profiles")["profiles"]
    assert next(p for p in tool if p["id"] == row.id)["status"] == "proposed"


def test_a_planted_value_is_in_no_snapshot_no_audit_row_and_no_log_line(
    started_household: TestClient, token: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    secret = f"{PLANTED}9876543210"
    text = (
        f"Statement of balances\nHolder {PLANTED} Holdings member {secret}\n"
        f"Opening balance ${AMOUNT}\n"
    )
    doc = add(started_household, "planted.txt", text.encode(), "text/plain")
    caplog.clear()
    plain = {
        "claim": ["Statement of balances"],
        "sections": [],
        "tables": [],
        "sums": [],
        "fields": [
            {
                "key": "opening",
                "type": "money",
                "labels": ["Opening balance"],
                "pair": "same_row",
                "required": True,
            }
        ],
    }
    out = propose(started_household, token, doc, **plain)
    assert out["outcome"] in ("ok", "warnings")

    [row] = rows(started_household)
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        audit = [json.dumps([e.before, e.after, e.summary]) for e in s.scalars(select(AuditEvent))]
        auth = [json.dumps(e.detail) for e in s.scalars(select(AuthEvent))]
    kept = [json.dumps(row.test_snapshot), json.dumps(out), *audit, *auth]
    assert [t for t in kept if "7,654,321" in t or "7654321" in t or "9876543210" in t] == []
    assert not any(PLANTED in t for t in kept)
    for leak in (AMOUNT, "7654321", "9876543210", PLANTED):
        assert leak not in caplog.text


# --- refused ----------------------------------------------------------------------------------


def test_a_draft_that_does_not_read_the_document_is_refused_and_nothing_is_stored(
    started_household: TestClient, token: str
) -> None:
    doc = super_document(started_household)
    before = row_counts(started_household)
    # a required field whose label is not in the document: the client could say it is fine, the
    # server reads the document itself
    broken = [
        {**f, "labels": ["No such label"]} if f["key"] == "period" else f
        for f in SUPER_PROFILE["fields"]
    ]
    why = refused(
        started_household,
        token,
        "propose_profile",
        profile=draft(fields=broken),
        document_id=doc,
    )
    assert "needs_repair" in why and "was not saved" in why
    # a layout this document does not match at all
    other = library_ids(started_household)["ato_income_statement_sample.pdf"]
    assert call(started_household, token, "test_profile", profile=draft(), document_id=doc)[
        "acceptable"
    ]
    assert "unrecognised" in refused(
        started_household, token, "propose_profile", profile=draft(), document_id=other
    )
    assert "not in the Library" in refused(
        started_household, token, "propose_profile", profile=draft(), document_id=99_999
    )
    invalid = draft(target="no.such_form")
    refused(started_household, token, "propose_profile", profile=invalid, document_id=doc)
    assert rows(started_household) == []
    assert row_counts(started_household) == before
    refusals = [e.detail for e in calls(started_household) if e.detail["tool"] == "propose_profile"]
    assert [d["outcome"] for d in refusals] == ["refused"] * 4
    assert [d["reason"] for d in refusals] == ["profile", "profile", "not_found", "profile"]


def test_an_error_after_the_insert_rolls_back_and_the_client_sees_only_the_generic_error(
    started_household: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The proposal row, its audit event and the call's own audit row are one transaction: a
    failure after the row is inserted and before the commit rolls all of it back, and what the
    client sees names neither the cause nor anything the failure carried (issue #146)."""
    doc = super_document(started_household)
    before = row_counts(started_household)
    inserted: list[int] = []
    failed_once: list[bool] = []
    real_propose = store.propose

    def propose_then_remember(*args: Any, **kwargs: Any) -> DocumentProfile:
        row = real_propose(*args, **kwargs)
        inserted.append(row.id)  # the proposal row is in the session, flushed, uncommitted
        return row

    real_record = tools._record

    def fail_before_commit(*args: Any, **kwargs: Any) -> None:
        if not failed_once:  # the call's own audit row, written inside the proposing transaction
            failed_once.append(True)
            raise RuntimeError(f"disk exploded near {PLANTED} {AMOUNT}")
        real_record(*args, **kwargs)  # the audit of the failure itself, in its own transaction

    monkeypatch.setattr(store, "propose", propose_then_remember)
    monkeypatch.setattr(tools, "_record", fail_before_commit)
    why = refused(started_household, token, "propose_profile", profile=draft(), document_id=doc)
    assert inserted  # the failure really came after the insert
    assert why == "Error executing tool propose_profile"  # no cause, no message of the exception
    assert PLANTED not in why and AMOUNT not in why and "disk" not in why
    assert rows(started_household) == []  # no profile row
    after = row_counts(started_household)
    assert after.pop("audit_event") == before.pop("audit_event")  # and no audit row for it
    assert after == before
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert (
            s.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id.in_(inserted), AuditEvent.entity_type == "document_profile"
                )
            ).first()
            is None
        )
    [failed] = [e.detail for e in calls(started_household) if e.detail["tool"] == "propose_profile"]
    assert failed["outcome"] == "error"  # the failure itself is audited, with nothing from it
    assert PLANTED not in json.dumps(failed)


def test_a_draft_that_finds_nothing_is_refused_and_one_figure_found_is_enough(
    started_household: TestClient, token: str
) -> None:
    """Every field optional with labels that match nothing is ``warnings`` with 0 found: refused
    (issue #146). Marking one of them to a label the document has makes it a proposal."""
    doc = super_document(started_household)
    before = row_counts(started_household)
    nothing = {
        "fields": [
            {"key": "opening", "type": "money", "labels": ["No such label"], "pair": "same_row"}
        ],
        "sums": [],
        "tables": [],
    }
    why = refused(
        started_household, token, "propose_profile", profile=draft(**nothing), document_id=doc
    )
    assert "it found no figure and read no table row" in why and "was not saved" in why
    assert rows(started_household) == []
    assert row_counts(started_household) == before
    nothing["fields"][0]["labels"] = ["Opening balance"]
    out = propose(started_household, token, doc, **nothing)
    assert out["proposed"] is True and out["outcome"] in ("ok", "warnings")


def test_a_key_and_version_already_saved_is_refused_and_a_new_version_is_a_proposal_beside_it(
    started_household: TestClient, token: str
) -> None:
    doc = super_document(started_household)
    first = propose(started_household, token, doc)
    assert "already saved" in refused(
        started_household, token, "propose_profile", profile=draft(), document_id=doc
    )
    # the owner activates version 1 with a Session; version 2 is a proposal, not a replacement
    activated = started_household.post(f"/api/document-profiles/{first['profile_id']}/activate")
    assert activated.status_code == 200, activated.text
    second = propose(started_household, token, doc, version=2)
    assert second["status"] == "proposed" and second["profile_id"] != first["profile_id"]
    v1, v2 = sorted(rows(started_household), key=lambda r: r.version)
    assert v1.activated_at is not None and v1.ended_at is None  # still the active one
    assert v2.activated_at is None and v2.ended_at is None


# --- a token cannot activate ------------------------------------------------------------------


def test_a_token_cannot_activate_retire_or_save_a_profile_but_the_owners_session_can(
    started_household: TestClient, token: str
) -> None:
    app: FastAPI = started_household.app  # type: ignore[assignment]
    doc = super_document(started_household)
    proposed = propose(started_household, token, doc)["profile_id"]
    overrides = dict(app.dependency_overrides)
    app.dependency_overrides.clear()  # from here only the bearer is offered, no Session
    bearer = {"Authorization": f"Bearer {token}", "Origin": "http://localhost"}
    base = f"/api/document-profiles/{proposed}"
    for path in (f"{base}/activate", f"{base}/retire"):
        assert started_household.post(path, headers=bearer).status_code == 401
    save = {"profile_json": json.dumps(draft(key="other-key")), "document_id": doc}
    assert (
        started_household.post("/api/document-profiles", json=save, headers=bearer).status_code
        == 401
    )
    tools = rpc(started_household, token, "tools/list", {}).json()["result"]["tools"]
    assert not any(w in t["name"] for t in tools for w in ("activate", "retire", "delete", "edit"))
    app.dependency_overrides.update(overrides)  # the owner signs in
    [row] = rows(started_household)
    assert row.activated_at is None and row.ended_at is None  # nothing the token did changed it
    activated = started_household.post(f"{base}/activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["profile"]["status"] == "active"
    [row] = rows(started_household)
    assert row.activated_by == "login:1"  # the owner, not the token


def test_the_rate_limit_still_applies_to_proposing(
    started_household: TestClient, token: str
) -> None:
    doc = super_document(started_household)
    app: FastAPI = started_household.app  # type: ignore[assignment]
    app.state.mcp.guard.limiter = RateLimiter(limit=1, window=timedelta(minutes=1))
    body = {"name": "propose_profile", "arguments": {"profile": draft(), "document_id": doc}}
    assert rpc(started_household, token, "tools/call", body).status_code == 200
    over = {**body, "arguments": {"profile": draft(version=2), "document_id": doc}}
    limited = rpc(started_household, token, "tools/call", over)
    assert limited.status_code == 429 and "retry-after" in limited.headers
    assert [r.version for r in rows(started_household)] == [1]  # the second never ran
