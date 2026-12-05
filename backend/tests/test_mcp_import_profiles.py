"""The Import profile tools of ``/mcp`` and the Settings routes over HTTP against a real temporary
SQLite database and the synthetic household (ADR-0036 sections 4 to 6, issue #154): list the targets
and the schema, read masked rows of the household's Library CSV, test and propose a draft, the
refusals, the audit rows, that nothing from the file leaves except by rule, and that only the
owner's Session activates. Every file, profile, name and number is invented."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from test_mcp_documents import call, calls, refused, row_counts, rpc

from finance360.capabilities.auth import logins, tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.imports import profile_registry
from finance360.core.models.document_profile import DocumentProfile
from support import TestClient

pytestmark = pytest.mark.usefixtures("fast_hash")

REPO = Path(__file__).resolve().parents[2]
DOCUMENTS = REPO / "fixtures" / "sample_household" / "documents"
DRAFT = json.loads(
    (DOCUMENTS / "sample_super_export_layout_c_draft_profile.json").read_text("utf-8")
)
LAYOUT_C = DOCUMENTS / "sample_super_export_layout_c.csv"
LAYOUT_A_PROFILE = (
    REPO
    / "backend/finance360/plugins/importers/column_file/profiles/example_super_transactions.json"
)
LAYOUT_A = REPO / "fixtures" / "sample_household" / "imports" / "sample-super-export-layout-a.csv"


@pytest.fixture(autouse=True)
def _clean_saved_registry() -> Any:
    profile_registry.clear_saved()
    yield
    profile_registry.clear_saved()


@pytest.fixture
def token(started_household: TestClient) -> str:
    now = utcnow()
    with started_household.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        login = logins.create_login(s, "synthetic-test-passphrase", now=now, event=None)
        _, secret = tokens.create(s, login.id, "Sample laptop", None, now=now)
    return secret


def upload(client: TestClient, name: str, content: bytes, media_type: str = "text/csv") -> int:
    response = client.post(
        "/api/library/documents",
        params={"file_name": name},
        content=content,
        headers={"Content-Type": media_type},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["document"]["id"]


def csv_id(client: TestClient, token: str) -> int:
    """The household's third invented layout of a super fund's export, added to the Library as the
    review slot has it (the plain test household carries no fixture files)."""
    doc = upload(client, LAYOUT_C.name, LAYOUT_C.read_bytes())
    listed = call(client, token, "list_library_documents", name="layout_c")["documents"]
    assert [(d["id"], d["media_type"]) for d in listed] == [(doc, "text/csv")]
    return doc


def saved(client: TestClient) -> list[DocumentProfile]:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        found = list(s.scalars(select(DocumentProfile).where(DocumentProfile.kind == "import")))
        s.expunge_all()
        return found


# --- list_import_targets, get_import_profile_schema, list_profiles ------------------------------


def test_the_targets_and_the_schema_say_what_a_profile_may_name(
    started_household: TestClient, token: str
) -> None:
    out = call(started_household, token, "list_import_targets")
    [target] = out["targets"]
    assert (target["key"], target["stream"], target["balance_source"]) == (
        "super_transactions",
        "cash",
        False,
    )
    assert {"kind": "division_293_release", "sign": "negative"} in target["kinds"]
    assert target["keeps_description"] is False
    schema = call(started_household, token, "get_import_profile_schema")
    assert "D MMM YYYY" in schema["date_formats"] and schema["symbols"] == ["$", "A$"]
    assert schema["schema"]["required"][:3] == ["key", "version", "title"]


def test_list_profiles_takes_a_kind_and_import_lists_the_shipped_examples_with_their_json(
    started_household: TestClient, token: str
) -> None:
    out = call(started_household, token, "list_profiles", kind="import")
    assert out["kind"] == "import"
    assert [p["key"] for p in out["profiles"]] == [
        "example_super_activity",
        "example_super_transactions",
    ]
    first = out["profiles"][0]
    assert (first["source"], first["status"], first["id"]) == ("shipped", "shipped", None)
    assert first["claim"] and first["example"]["target"] == "super_transactions"
    documents = call(started_household, token, "list_profiles")["profiles"]  # the default
    assert all(p["target"] != "super_transactions" for p in documents)
    assert "kind" in refused(started_household, token, "list_profiles", kind="wobble")


# --- read_file_rows ----------------------------------------------------------------------------


def test_read_file_rows_shows_the_type_column_and_hides_the_reference_text_column(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    out = call(started_household, token, "read_file_rows", document_id=doc)
    assert out["header"] == ["Posting date", "Reference text", "Movement", "Value"]
    assert out["columns"] == ["date", "hidden", "text", "amount"]
    assert out["row_count"] == 15 and len(out["rows"]) == 15 and out["next_row"] is None
    first = out["rows"][1]
    assert first["row"] == 3 and first["cells"][0] == "30 Sep 2026"
    assert first["cells"][1].startswith("<text, ") and first["cells"][2] == "Employer SG"
    assert first["cells"][3] == "$1,650.00"
    assert "Sample" not in json.dumps(out["rows"])  # no reference wording at all
    assert "Masked before leaving" in out["masking"]


def test_read_file_rows_names_a_held_name_in_a_shown_column_masked_and_pages_through(
    started_household: TestClient, token: str
) -> None:
    rows = ["Date,Narrative,Value"] + [
        f"2026-07-{n:02d},Alex Sample pays,{n}.00" for n in range(1, 41)
    ]
    doc = upload(started_household, "wide.csv", "\n".join(rows).encode())
    first = call(started_household, token, "read_file_rows", document_id=doc)
    assert (len(first["rows"]), first["next_row"], first["row_count"]) == (30, 32, 40)
    assert first["rows"][0]["cells"][1] == "**** ****** pays"
    second = call(started_household, token, "read_file_rows", document_id=doc, from_row=32)
    assert (second["rows"][0]["row"], len(second["rows"]), second["next_row"]) == (32, 10, None)


def test_read_file_rows_refuses_what_is_not_a_csv_or_not_there(
    started_household: TestClient, token: str
) -> None:
    text = upload(started_household, "note.txt", b"a plain note\n", "text/plain")
    assert "not a CSV" in refused(started_household, token, "read_file_rows", document_id=text)
    assert refused(started_household, token, "read_file_rows", document_id=99999)
    doc = csv_id(started_household, token)
    assert "numbered from 1" in refused(
        started_household, token, "read_file_rows", document_id=doc, from_row=0
    )


# --- test_import_profile -----------------------------------------------------------------------


def test_test_import_profile_reports_counts_kinds_and_exact_totals_and_no_text(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    out = call(started_household, token, "test_import_profile", profile=DRAFT, document_id=doc)
    assert (out["acceptable"], out["blocking"], out["header_found"]) == (True, [], True)
    assert out["counts"]["read"] == 12 and out["counts"]["skipped"] == {
        "zero_amount": 1,
        "skipped_type": 2,
    }
    totals = {k["kind"]: (k["rows"], k["total"]["minor"]) for k in out["kinds"]}
    assert totals == {
        "concessional_contribution": (6, 645_000),
        "non_concessional_contribution": (1, 200_000),
        "division_293_release": (1, -120_000),
        "roll_in": (1, 1_000_000),
        "fee": (3, -11_250),
    }
    assert out["coverage"] == {"from": "2026-07-05", "to": "2026-10-05"}
    assert out["not_a_balance"] == "Contributions and movements, not a balance."
    assert "Sample" not in json.dumps(out)  # a Description cell or any wording from the file
    assert saved(started_household) == []  # a test stores nothing


def test_test_import_profile_names_an_unmapped_type_and_the_missing_header(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    fewer = {**DRAFT, "types": {k: v for k, v in DRAFT["types"].items() if k != "Rollover in"}}
    out = call(started_household, token, "test_import_profile", profile=fewer, document_id=doc)
    assert out["acceptable"] is False and out["blocking"] == ["unmapped_type"]
    assert out["unmapped_types"] == [{"wording": "Rollover in", "rows": 1}]
    wrong = {**DRAFT, "recognise": {"header": [*DRAFT["recognise"]["header"], "Balance"]}}
    out = call(started_household, token, "test_import_profile", profile=wrong, document_id=doc)
    assert out["header_found"] is False and out["blocking"] == ["header_not_found"]


def test_test_import_profile_refuses_an_invalid_draft_naming_the_problem_not_the_text(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    bad = {**DRAFT, "types": {**DRAFT["types"], "Account 1234567": "fee"}}
    message = refused(started_household, token, "test_import_profile", profile=bad, document_id=doc)
    assert "six or more digits" in message and "1234567" not in message
    other = {**DRAFT, "target": "bank_statements"}
    assert "unknown target" in refused(
        started_household, token, "test_import_profile", profile=other, document_id=doc
    )


# --- propose_import_profile --------------------------------------------------------------------


def test_a_good_draft_is_proposed_inactive_from_the_agent_and_audited_without_content(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    before = row_counts(started_household)
    out = call(started_household, token, "propose_import_profile", profile=DRAFT, document_id=doc)
    assert (out["proposed"], out["status"], out["active"]) == (True, "proposed", False)
    assert out["counts"]["read"] == 12 and "Settings, Import profiles" in out["next"]
    [row] = saved(started_household)
    assert (row.key, row.version, row.source, row.proposed_token_id) == (DRAFT["key"], 1, "mcp", 1)
    assert row.activated_at is None and row.test_document_id == doc
    after = row_counts(started_household)
    assert {t for t in after if after[t] != before[t]} == {"document_profile", "audit_event"}
    assert profile_registry.get(DRAFT["key"]) is None
    trail = [e.detail for e in calls(started_household) if e.detail["tool"].endswith("profile")]
    assert trail[-1]["tool"] == "propose_import_profile"
    assert "Sample" not in json.dumps(trail) and "1650" not in json.dumps(trail)
    again = refused(
        started_household, token, "propose_import_profile", profile=DRAFT, document_id=doc
    )
    assert "already saved" in again
    assert len(saved(started_household)) == 1


def test_a_draft_that_does_not_read_the_file_is_refused_and_nothing_is_saved(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    wrong_sign = {
        **DRAFT,
        "columns": {
            **DRAFT["columns"],
            "amount": {"signed": {"header": "Value"}, "symbol": "$", "negate": True},
        },
    }
    message = refused(
        started_household, token, "propose_import_profile", profile=wrong_sign, document_id=doc
    )
    assert "did not read the file" in message and "could not be read" in message
    assert "Sample" not in message
    assert saved(started_household) == []
    assert [e.detail["outcome"] for e in calls(started_household)][-1] == "refused"


def test_the_token_cannot_activate_or_retire_but_the_owners_session_can(
    started_household: TestClient, token: str
) -> None:
    app: FastAPI = started_household.app  # type: ignore[assignment]
    doc = csv_id(started_household, token)
    pid = call(started_household, token, "propose_import_profile", profile=DRAFT, document_id=doc)[
        "profile_id"
    ]
    overrides = dict(app.dependency_overrides)
    app.dependency_overrides.clear()  # from here only the bearer is offered, no Session
    bearer = {"Authorization": f"Bearer {token}", "Origin": "http://localhost"}
    for path in (f"/api/import-profiles/{pid}/activate", f"/api/import-profiles/{pid}/retire"):
        assert started_household.post(path, headers=bearer).status_code == 401
    assert started_household.get("/api/import-profiles", headers=bearer).status_code == 401
    tools = rpc(started_household, token, "tools/list", {}).json()["result"]["tools"]
    assert not any(w in t["name"] for t in tools for w in ("activate", "retire", "delete", "edit"))
    app.dependency_overrides.update(overrides)  # the owner signs in
    [row] = saved(started_household)
    assert row.activated_at is None and row.ended_at is None
    activated = started_household.post(f"/api/import-profiles/{pid}/activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["profile"]["status"] == "active"
    [row] = saved(started_household)
    assert row.activated_by == "login:1"  # the owner, not the token
    assert profile_registry.get(DRAFT["key"]) is not None  # live at once


# --- Settings routes ---------------------------------------------------------------------------


def test_settings_lists_reviews_and_activates_a_proposed_profile_beside_its_file(
    started_household: TestClient, token: str
) -> None:
    doc = csv_id(started_household, token)
    pid = call(started_household, token, "propose_import_profile", profile=DRAFT, document_id=doc)[
        "profile_id"
    ]
    listed = started_household.get("/api/import-profiles").json()
    assert [p["status"] for p in listed] == ["shipped", "shipped", "proposed"]
    assert listed[-1]["target_title"] == "Super transactions" and listed[-1]["source"] == "mcp"
    detail = started_household.get(f"/api/import-profiles/{pid}").json()
    assert detail["test_file"] == {"id": doc, "file_name": "sample_super_export_layout_c.csv"}
    assert detail["test_snapshot"]["read"] == 12
    assert [c["field"] for c in detail["columns"]] == ["date", "type", "amount", "description"]
    assert json.loads(detail["profile_json"])["key"] == DRAFT["key"]
    review = started_household.get(f"/api/import-profiles/{pid}/review").json()
    report = review["report"]
    assert (report["acceptable"], report["read"], report["coverage_from"]) == (
        True,
        12,
        "2026-07-05",
    )
    fee = next(k for k in report["kinds"] if k["kind"] == "fee")
    assert fee["total"] == {"amount": "-112.50", "amount_minor": -11_250, "currency": "AUD"}
    assert report["not_a_balance"]
    activated = started_household.post(f"/api/import-profiles/{pid}/activate").json()
    assert activated["profile"]["status"] == "active" and activated["also_claimed_by"] == []
    again = started_household.post(f"/api/import-profiles/{pid}/activate")
    assert again.status_code == 422 and again.json()["errors"][0]["field"] == "status"
    retired = started_household.post(f"/api/import-profiles/{pid}/retire").json()
    assert (retired["status"], retired["ended_reason"]) == ("retired", "retired")
    assert profile_registry.get(DRAFT["key"]) is None
    assert started_household.get("/api/import-profiles/99999").status_code == 404
    assert (
        started_household.get("/api/import-profiles/shipped/example_super_activity").json()[
            "status"
        ]
        == "shipped"
    )


def test_a_profile_whose_file_has_left_the_library_cannot_be_activated(
    started_household: TestClient, token: str
) -> None:
    doc = upload(started_household, "mine.csv", LAYOUT_A.read_bytes())
    draft = {**json.loads(LAYOUT_A_PROFILE.read_text("utf-8")), "key": "mine"}
    pid = call(started_household, token, "propose_import_profile", profile=draft, document_id=doc)[
        "profile_id"
    ]
    assert started_household.delete(f"/api/library/documents/{doc}").status_code == 204
    detail = started_household.get(f"/api/import-profiles/{pid}").json()
    assert detail["test_file"] is None
    refusal = started_household.post(f"/api/import-profiles/{pid}/activate")
    assert refusal.status_code == 422 and "not in the Library" in refusal.text
    assert saved(started_household)[0].activated_at is None
