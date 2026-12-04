"""The document tools of ``/mcp`` over HTTP against a real temporary SQLite database and the
synthetic household (ADR-0027 sections 2 and 4, ADR-0034 section 8, issue #134): list the Library,
read a document's masked words, test a draft profile, the refusals, the audit rows and what never
leaves. Every document, profile, name and number here is invented."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from finance360.capabilities.ai import vocabulary
from finance360.capabilities.auth import logins, tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.library import profiles as library_profiles
from finance360.core.db import Base
from finance360.core.models.auth import AuthEvent
from support import TestClient

pytestmark = pytest.mark.usefixtures("fast_hash")

REPO = Path(__file__).resolve().parents[2]
DOCUMENTS = REPO / "fixtures" / "sample_household" / "documents"
SUPER_PROFILE = json.loads((DOCUMENTS / "super_statement_sample_profile.json").read_text("utf-8"))
OPTION_NAMES = [
    "Sample Growth Option",
    "Sample Balanced Option",
    "Sample High Growth Option",
    "Sample Conservative Option",
]
PLANTED = "Zanzibarquux"
JSON_RPC = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
QUIET = ("auth_event", "access_token")


def rpc(client: TestClient, token: str, method: str, params: dict[str, Any]) -> Any:
    headers = {**JSON_RPC, "Authorization": f"Bearer {token}"}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return client.post("/mcp", content=json.dumps(body), headers=headers)


def call(client: TestClient, token: str, tool: str, **arguments: Any) -> dict[str, Any]:
    """A tool that worked: its answer."""
    response = rpc(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def refused(client: TestClient, token: str, tool: str, **arguments: Any) -> str:
    """A tool that said no: the message the client sees."""
    response = rpc(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["isError"] is True, result
    return result["content"][0]["text"]


@pytest.fixture
def token(started_household: TestClient) -> str:
    """An Access token minted through the service for a synthetic Login (the household fixture
    signs in as the owner by override, so it holds no Login row)."""
    now = utcnow()
    with started_household.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        login = logins.create_login(s, "synthetic-test-passphrase", now=now, event=None)
        _, secret = tokens.create(s, login.id, "Sample laptop", None, now=now)
    return secret


def add(client: TestClient, name: str, content: bytes, media_type: str) -> int:
    response = client.post(
        "/api/library/documents",
        params={"file_name": name},
        content=content,
        headers={"Content-Type": media_type},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["document"]["id"]


def library_ids(client: TestClient) -> dict[str, int]:
    """The two synthetic statement PDFs, added to the Library (the plain household holds none)."""
    return {
        name: add(client, name, (DOCUMENTS / name).read_bytes(), "application/pdf")
        for name in ("super_statement_sample.pdf", "ato_income_statement_sample.pdf")
    }


def calls(client: TestClient) -> list[AuthEvent]:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        return list(s.scalars(select(AuthEvent).where(AuthEvent.kind == "mcp_call")))


def all_words(out: dict[str, Any]) -> list[str]:
    return [w[0] for page in out["pages"] for line in page["lines"] for w in line["words"]]


# --- list_library_documents -------------------------------------------------------------------


def test_the_library_lists_with_the_recognised_profile_and_no_text(
    started_household: TestClient, token: str
) -> None:
    ids = library_ids(started_household)
    out = call(started_household, token, "list_library_documents")
    # "Sample" is a held Member's name, so the listing masks it in a file name
    by_name = {d["file_name"]: d for d in out["documents"]}
    assert out["total"] == len(out["documents"]) == 2
    ato = by_name["ato_income_statement_******.pdf"]
    assert ato["id"] == ids["ato_income_statement_sample.pdf"]
    assert (ato["media_type"], ato["text_status"]) == ("application/pdf", "extracted")
    assert ato["profile_key"] == "ato-income-statement"  # a registered profile claims it
    assert (
        by_name["super_statement_******.pdf"]["profile_key"] is None
    )  # its profile is only proposed
    assert set(ato) == {
        "id",
        "file_name",
        "media_type",
        "size_bytes",
        "added_on",
        "text_status",
        "profile_key",
    }
    assert "Opening balance" not in json.dumps(out)  # no text


def test_the_name_filter_matches_file_names_only_never_the_text(
    started_household: TestClient, token: str
) -> None:
    library_ids(started_household)
    named = call(started_household, token, "list_library_documents", name="SUPER_state")
    assert [d["file_name"] for d in named["documents"]] == ["super_statement_******.pdf"]
    assert named["total"] == 1
    # "Opening balance" is in the text of the statement but in no file name
    assert call(started_household, token, "list_library_documents", name="Opening balance") == {
        "total": 0,
        "documents": [],
    }
    one = call(started_household, token, "list_library_documents", limit=1)
    assert len(one["documents"]) == 1 and one["total"] == 2


def test_a_listed_file_name_is_masked_but_the_filter_matches_the_stored_name(
    started_household: TestClient, token: str
) -> None:
    add(started_household, "Alexander Sample_statement_9876543210.txt", b"words", "text/plain")
    listed = call(started_household, token, "list_library_documents", name="9876543210")
    # the stored name matched on the server; the name that leaves is masked (a longer given name of
    # a held Member before the family name, and the digit run)
    assert [d["file_name"] for d in listed["documents"]] == [
        "********* ******_statement_##########.txt"
    ]


# --- read_document_words ----------------------------------------------------------------------


def test_the_words_of_the_super_statement_come_with_positions_money_kept_and_numbers_masked(
    started_household: TestClient, token: str
) -> None:
    doc = library_ids(started_household)["super_statement_sample.pdf"]
    out = call(started_household, token, "read_document_words", document_id=doc)
    assert (out["document_id"], out["page_count"]) == (doc, 1)
    [page] = out["pages"]
    assert page["page"] == 1 and page["width"] > 0 and page["height"] > 0
    lines = {" ".join(w[0] for w in line["words"]): line for line in page["lines"]}
    assert "Opening balance $100,000.00" in lines  # money is kept
    # "Sample" is part of a Member's name in the household, so it is masked wherever it appears
    assert "****** Growth Option 12,500.250000 $2.480000 $31,000.62 20%" in lines
    line = lines["Opening balance $100,000.00"]
    assert line["top"] < line["bottom"]
    assert all(0 <= x0 < x1 for _, x0, x1 in line["words"])
    # the invented barcode line holds a 12-digit run: masked, same length
    assert "||| #### #### #### (invented barcode line) |||" in lines
    flat = re.sub(r"[\d,]*\.\d+", "", " ".join(all_words(out)))  # money is kept, digits and all
    assert not re.search(r"\d{6}", flat)


def test_pages_default_to_the_first_and_a_later_page_is_read_when_named(
    started_household: TestClient, token: str
) -> None:
    doc = library_ids(started_household)["ato_income_statement_sample.pdf"]
    first = call(started_household, token, "read_document_words", document_id=doc)
    assert [p["page"] for p in first["pages"]] == [1] and first["page_count"] == 2
    both = call(started_household, token, "read_document_words", document_id=doc, pages=[2, 1])
    assert [p["page"] for p in both["pages"]] == [1, 2]
    text = " ".join(all_words(both))
    assert "ABN ## ### ### ###" in text  # the invented ABN on page 1


def test_names_the_household_holds_are_masked_in_the_words(
    started_household: TestClient, token: str
) -> None:
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        names = [t for k, t in vocabulary.load(s).entries if k == "MEMBER" and " " in t]
    assert names, "the synthetic household has members with full names"
    note = f"Prepared for {names[0]} at {PLANTED} Pty Ltd, balance $1,234.50, ref 4455667788."
    doc = add(started_household, "note.txt", note.encode(), "text/plain")
    out = call(started_household, token, "read_document_words", document_id=doc)
    text = " ".join(all_words(out))
    assert names[0] not in text
    assert "*" * len(names[0].split()[0]) in text
    assert f"{PLANTED} Pty Ltd" in text  # a name the household does not hold cannot be caught
    assert "$1,234.50," in text and "##########." in text


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"document_id": 1, "pages": [1, 2, 3, 4, 5, 6]}, "at most 5 pages"),
        ({"document_id": 1, "pages": []}, "at least one page"),
        ({"document_id": 1, "pages": [0]}, "numbered from 1"),
        ({"document_id": 99_999}, "not in the Library"),
    ],
)
def test_the_refusals_are_clear(
    started_household: TestClient, token: str, arguments: dict[str, Any], message: str
) -> None:
    assert message in refused(started_household, token, "read_document_words", **arguments)


def test_a_document_with_no_text_and_a_page_it_does_not_have_are_refused(
    started_household: TestClient, token: str
) -> None:
    scan = add(started_household, "scan.png", b"\x89PNG\r\n\x1a\n" + b"invented", "image/png")
    assert "no text to read" in refused(
        started_household, token, "read_document_words", document_id=scan
    )
    doc = library_ids(started_household)["super_statement_sample.pdf"]
    assert "has 1 page." in refused(
        started_household, token, "read_document_words", document_id=doc, pages=[2]
    )


def test_the_three_refusals_come_before_any_text_is_read(
    started_household: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = add(started_household, "scan.png", b"\x89PNG\r\n\x1a\n" + b"invented", "image/png")
    real = library_profiles.document_to_read(
        started_household.app.state.session_factory(),  # type: ignore[attr-defined]
        library_ids(started_household)["super_statement_sample.pdf"],
        [1],
    )[0].id

    def opened(*_: object) -> None:
        raise AssertionError("a file was opened before a refusal")

    monkeypatch.setattr(library_profiles, "_load_for_reading", opened)
    for arguments, message in (
        ({"document_id": real, "pages": list(range(1, 7))}, "at most 5 pages"),
        ({"document_id": 99_999}, "not in the Library"),
        ({"document_id": scan}, "no text to read"),
    ):
        assert message in refused(started_household, token, "read_document_words", **arguments)
    # and the guard is live: a valid read does reach the file
    assert "Error executing tool" in refused(
        started_household, token, "read_document_words", document_id=real
    )


# --- test_profile -----------------------------------------------------------------------------


def test_the_super_statement_profile_reads_its_pdf_with_rows_and_no_text_cell_content(
    started_household: TestClient, token: str
) -> None:
    doc = library_ids(started_household)["super_statement_sample.pdf"]
    before = row_counts(started_household)
    out = call(started_household, token, "test_profile", profile=SUPER_PROFILE, document_id=doc)
    assert (out["outcome"], out["acceptable"]) == ("ok", True)
    assert out["profile_key"] == "super-statement-sample-layout"
    assert out["also_claimed_by"] == []
    found = {f["key"]: f for f in out["found"]}
    assert (found["opening"]["value"], found["opening"]["page"]) == ("100000.00", 1)
    assert found["opening"]["label"] == "Opening balance"
    assert found["period"]["value"] == "2026"
    [table] = out["tables"]
    assert (table["key"], table["status"], table["row_count"]) == ("options", "read", 4)
    assert [r["page"] for r in table["rows"]] == [1, 1, 1, 1]
    cells = {c["key"]: c for c in table["rows"][0]["cells"]}
    assert (cells["value"]["kind"], cells["value"]["value"]) == ("money", "31000.62")
    assert (cells["units"]["kind"], cells["units"]["value"]) == ("decimal", "12500.250000")
    assert cells["name"]["found"] is True and cells["name"]["value"] is None
    assert any(c["kind"] == "rows" and c["status"] == "agree" for c in out["checks"])
    dumped = json.dumps(out)
    assert all(name not in dumped for name in OPTION_NAMES)
    assert row_counts(started_household) == before  # nothing written but the audit row


def test_the_shipped_income_statement_profile_reads_its_pdf_and_overlap_is_reported(
    started_household: TestClient, token: str
) -> None:
    doc = library_ids(started_household)["ato_income_statement_sample.pdf"]
    listed = call(started_household, token, "list_profiles")["profiles"]
    shipped = next(p for p in listed if p["key"] == "ato-income-statement")["example"]
    own = call(started_household, token, "test_profile", profile=shipped, document_id=doc)
    assert own["outcome"] in ("ok", "warnings") and own["acceptable"] is True
    assert own["counts"]["found"] > 5 and own["also_claimed_by"] == []
    # the same layout under another key: the shipped profile also claims the document
    twin = call(
        started_household,
        token,
        "test_profile",
        profile={**shipped, "key": "ato-income-statement-draft"},
        document_id=doc,
    )
    assert twin["outcome"] == own["outcome"] and twin["also_claimed_by"] == ["ato-income-statement"]
    # a profile that does not claim the document is unrecognised, not an error
    elsewhere = call(
        started_household,
        token,
        "test_profile",
        profile=SUPER_PROFILE,
        document_id=doc,
    )
    assert elsewhere["outcome"] == "unrecognised" and elsewhere["counts"]["found"] == 0


@pytest.mark.parametrize(
    ("profile", "message"),
    [
        ({"key": "x"}, "profile:"),
        ({**SUPER_PROFILE, "target": "no.such_form"}, "profile:"),
        (
            {
                **SUPER_PROFILE,
                "fields": [{**SUPER_PROFILE["fields"][0], "labels": ["Ref 1234567"]}],
            },
            "digits",
        ),
    ],
)
def test_a_bad_profile_is_refused_with_the_validators_message(
    started_household: TestClient, token: str, profile: dict[str, Any], message: str
) -> None:
    doc = library_ids(started_household)["super_statement_sample.pdf"]
    assert message in refused(
        started_household, token, "test_profile", profile=profile, document_id=doc
    )
    [event] = calls(started_household)
    assert event.detail["outcome"] == "refused" and event.detail["reason"] == "profile"


def test_testing_on_an_unknown_document_is_refused(
    started_household: TestClient, token: str
) -> None:
    assert "not in the Library" in refused(
        started_household, token, "test_profile", profile=SUPER_PROFILE, document_id=99_999
    )


# --- the audit --------------------------------------------------------------------------------


def row_counts(client: TestClient) -> dict[str, int]:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        return {
            t.name: s.scalar(select(func.count()).select_from(t)) or 0
            for t in Base.metadata.sorted_tables
            if t.name not in QUIET
        }


def test_every_call_is_audited_with_ids_pages_and_counts_and_a_refusal_with_a_reason(
    started_household: TestClient, token: str
) -> None:
    doc = library_ids(started_household)["super_statement_sample.pdf"]
    call(started_household, token, "list_library_documents", name="super")
    call(started_household, token, "read_document_words", document_id=doc, pages=[1])
    call(started_household, token, "test_profile", profile=SUPER_PROFILE, document_id=doc)
    refused(
        started_household, token, "read_document_words", document_id=doc, pages=[1, 2, 3, 4, 5, 6]
    )
    refused(started_household, token, "read_document_words", document_id=99_999)
    listed, read, tested, too_many, unknown = (e.detail for e in calls(started_household))
    base = {"token_id": 1}
    assert listed == {
        **base,
        "tool": "list_library_documents",
        "outcome": "ok",
        "count": 1,
        "filtered": True,
    }
    assert read["tool"] == "read_document_words" and read["outcome"] == "ok"
    assert (read["document_id"], read["pages"]) == (doc, [1])
    assert isinstance(read["words"], int) and read["words"] > 30
    assert tested == {
        **base,
        "tool": "test_profile",
        "outcome": "ok",
        "document_id": doc,
        "reading": "ok",
        "found": tested["found"],
        "not_found": tested["not_found"],
        "checks": tested["checks"],
        "tables": 1,
        "rows": 4,
    }
    assert (too_many["outcome"], too_many["reason"], too_many["pages"]) == (
        "refused",
        "pages",
        [1, 2, 3, 4, 5, 6],
    )
    assert (unknown["outcome"], unknown["reason"], unknown["document_id"]) == (
        "refused",
        "not_found",
        99_999,
    )
    # the Audit trail screen's API shows these facts too: which document, which pages, what happened
    shown = started_household.get("/api/audit/auth-events", params={"kind": "mcp_call"}).json()
    by_tool = [e["detail"] for e in reversed(shown["items"])]
    assert by_tool[1]["document_id"] == doc and by_tool[1]["pages"] == [1]
    assert by_tool[1]["words"] == read["words"]
    assert by_tool[3]["reason"] == "pages" and by_tool[4]["reason"] == "not_found"


def test_a_planted_value_is_in_no_audit_row_and_no_log_line_whatever_tool_is_called(
    started_household: TestClient, token: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    secret = f"{PLANTED}9876543210"
    document = (
        f"{PLANTED} Statement\nHolder {PLANTED} Holdings member {secret}\n"
        f"Opening balance $1,000.00\nEmployer {PLANTED} Pty Ltd\n"
    )
    doc = add(started_household, f"{PLANTED}-statement.txt", document.encode(), "text/plain")
    caplog.clear()  # the upload above is the test's own set-up; what follows is what is checked
    draft = {
        **SUPER_PROFILE,
        "key": "zanzibar-draft",
        "title": f"{PLANTED} layout",
        "claim": [f"{PLANTED} Statement"],
        "sections": [],
        "tables": [],
        "sums": [],
        "fields": [
            {
                "key": "opening",
                "type": "money",
                "labels": [f"{PLANTED} Opening balance", "Opening balance"],
                "pair": "same_row",
            }
        ],
    }
    call(started_household, token, "list_library_documents", name=PLANTED)
    words = call(started_household, token, "read_document_words", document_id=doc)
    tested = call(started_household, token, "test_profile", profile=draft, document_id=doc)
    refused(started_household, token, "read_document_words", document_id=doc, pages=list(range(9)))
    refused(
        started_household,
        token,
        "test_profile",
        profile={**draft, "title": PLANTED, "target": "no.such_form"},
        document_id=doc,
    )
    refused(started_household, token, "test_profile", profile=draft, document_id=424_242)
    assert tested["outcome"] != "unrecognised"
    assert PLANTED in json.dumps(words)  # it did reach the client: that is what reading is
    assert "9876543210" not in json.dumps(words)  # but the digit run is masked
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        trail = [json.dumps(e.detail) for e in s.scalars(select(AuthEvent))]
    assert len(trail) >= 6
    assert not any(PLANTED in row or "9876543210" in row for row in trail)
    assert PLANTED not in caplog.text and "9876543210" not in caplog.text
