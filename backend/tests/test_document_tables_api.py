"""A Document profile with a table, through the API against a real temporary SQLite database and
the synthetic household (ADR-0034, issue #106): paste-and-test, the Proposed profile review, and
``POST /api/documents/read``. Every profile, file and value here is invented."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from finance360.capabilities.documents import registry
from finance360.config import Settings
from finance360.main import create_app
from support import TestClient, owner_client

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "fixtures" / "sample_household"
PDF = (SAMPLE / "documents" / "super_statement_sample.pdf").read_bytes()
PROFILE_TEXT = (SAMPLE / "documents" / "super_statement_sample_profile.json").read_text(
    encoding="utf-8"
)
PDF_DIFFERS = (SAMPLE / "documents" / "super_statement_sample_sum_differs.pdf").read_bytes()
#: The API's Reading of the sample PDF, exactly. The frontend's pre-fill tests read the same file.
GOLDEN = json.loads(
    (SAMPLE / "documents" / "super_statement_sample_reading.json").read_text(encoding="utf-8")
)
KEY = "super-statement-sample-layout"
TARGET = "position.super_statement"
URL = "/api/document-profiles"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(SAMPLE / "household.json", data / "household.json")
    shutil.copytree(SAMPLE / "evidence", data / "evidence")
    shutil.copytree(SAMPLE / "documents", data / "documents")
    settings = Settings(data_dir=data, port=8000, git_sha="dev", static_dir=None)
    with owner_client(create_app(settings)) as c:
        yield c
    assert registry.saved_profile(KEY) is None  # the registry is left clean


def library_document(client: TestClient) -> int:
    found = [
        d
        for d in client.get("/api/library/documents").json()["items"]
        if d["file_name"] == "super_statement_sample.pdf"
    ]
    assert len(found) == 1
    return int(found[0]["id"])


def proposed_id(client: TestClient) -> int:
    rows = [p for p in client.get(URL).json() if p["key"] == KEY]
    assert len(rows) == 1
    return int(rows[0]["id"])


def rows(reading: dict[str, Any]) -> list[dict[str, Any]]:
    [table] = reading["tables"]
    return [{c["key"]: c for c in row["cells"]} for row in table["rows"]]


def test_the_fixtures_super_profile_is_a_proposed_profile_that_reads_its_pdf(
    client: TestClient,
) -> None:
    pid = proposed_id(client)
    detail = client.get(f"{URL}/{pid}").json()
    assert (detail["status"], detail["target"], detail["target_title"]) == (
        "proposed",
        TARGET,
        "Super statement",
    )
    assert detail["test_snapshot"]["outcome"] == "ok"
    assert detail["test_document"]["file_name"] == "super_statement_sample.pdf"
    [table] = detail["tables"]
    assert (table["key"], table["required"], table["section"]) == (
        "options",
        True,
        "options_section",
    )
    assert table["end"] == ["Total investment"]
    assert [(c["key"], c["type"], c["skip"]) for c in table["columns"]] == [
        ("name", "text", False),
        ("units", "decimal", False),
        ("unit_price", "decimal", False),
        ("value", "money", False),
        ("future_strategy", None, True),
    ]
    assert detail["sums"][0]["minus"] == ["withdrawals"]
    assert json.loads(detail["profile_json"])["tables"][0]["key"] == "options"


def test_the_review_screen_reads_the_rows_live_with_a_check_and_its_residual(
    client: TestClient,
) -> None:
    res = client.get(f"{URL}/{proposed_id(client)}/review")
    assert res.status_code == 200, res.text
    reading = res.json()["reading"]
    assert reading["outcome"] == "ok"
    got = rows(reading)
    assert [r["name"]["value"] for r in got] == [
        "Sample Growth Option",
        "Sample Balanced Option",
        "Sample High Growth Option",
        "Sample Conservative Option",
    ]
    first = got[0]
    assert (first["units"]["kind"], first["units"]["value"]) == ("decimal", "12500.250000")
    assert (first["unit_price"]["kind"], first["unit_price"]["value"]) == ("decimal", "2.480000")
    assert (first["value"]["kind"], first["value"]["value"]) == ("money", "31000.62")
    assert first["value"]["found"] is True and first["value"]["reason"] is None
    table = reading["tables"][0]
    assert (table["status"], table["skipped_lines"], table["crosses_page"]) == ("read", 2, False)
    assert [r["page"] for r in table["rows"]] == [1, 1, 1, 1]
    [rows_check] = [c for c in reading["checks"] if c["kind"] == "rows"]
    assert (rows_check["status"], rows_check["residual"], rows_check["tolerance"]) == (
        "agree",
        0,
        4,
    )
    assert rows_check["unit"] == "minor"
    sum_check = next(c for c in reading["checks"] if c["kind"] == "sum")
    assert sum_check["status"] == "agree" and sum_check["residual"] is None


def test_paste_and_test_shows_the_rows_and_stores_nothing(client: TestClient) -> None:
    before = client.get(URL).json()
    res = client.post(
        f"{URL}/test",
        json={
            "profile_json": PROFILE_TEXT.replace(KEY, "super-statement-draft"),
            "document_id": library_document(client),
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["acceptable"] is True and body["profile"]["status"] == "draft"
    assert len(rows(body["reading"])) == 4
    assert client.get(URL).json() == before


def test_a_table_the_target_has_no_row_group_for_is_refused_in_the_shared_shape(
    client: TestClient,
) -> None:
    draft = json.loads(PROFILE_TEXT)
    draft["key"] = "super-statement-draft"
    draft["tables"][0]["key"] = "elsewhere"
    res = client.post(
        f"{URL}/test",
        json={"profile_json": json.dumps(draft), "document_id": library_document(client)},
    )
    assert res.status_code == 422
    [error] = res.json()["errors"]
    assert error["field"] == "profile" and "no row group for" in error["message"]


def test_a_duplicate_column_key_is_refused_with_a_clear_message(client: TestClient) -> None:
    draft = json.loads(PROFILE_TEXT)
    draft["key"] = "super-statement-draft"
    draft["tables"][0]["columns"].append(dict(draft["tables"][0]["columns"][0]))
    res = client.post(
        f"{URL}/test",
        json={"profile_json": json.dumps(draft), "document_id": library_document(client)},
    )
    assert res.status_code == 422
    assert "repeats a column key" in res.json()["errors"][0]["message"]


def test_a_proposed_profile_reads_nothing_until_activated_then_gives_rows(
    client: TestClient,
) -> None:
    def read(content: bytes = PDF) -> Any:
        return client.post(
            "/api/documents/read",
            params={"target": TARGET},
            content=content,
            headers={"Content-Type": "application/pdf"},
        )

    # The target is registered but no profile is on: nothing claims the document.
    assert read().status_code == 422  # "No document can be read into that form"
    activated = client.post(f"{URL}/{proposed_id(client)}/activate")
    assert activated.status_code == 200, activated.text
    res = read()
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["outcome"], body["profile_key"]) == ("ok", KEY)
    assert len(rows(body)) == 4
    assert body == GOLDEN
    # The second statement differs in one sum (the outflow breakdown): one check disagrees.
    differs = read(PDF_DIFFERS).json()
    assert differs["outcome"] == "warnings"
    assert [(c["fields"][0], c["status"]) for c in differs["checks"]] == [
        ("closing", "agree"),
        ("withdrawals", "disagree"),
        ("closing", "agree"),
        ("opening", "agree"),  # the target's own roll and outflow checks, as the form shows them
        ("withdrawals", "disagree"),
    ]
    # Pasted text of the same statement: the table is not found for want of positions, the labelled
    # figures are still read.
    text = (
        "Sample Super Fund Annual Statement\nYour investment options\nYear ended 30 June 2026\n"
        "Closing balance $117,300.00\nInvestment option Units Unit price Value\n"
        "Sample Growth Option 12,500.250000 $2.480000 $31,000.62\nTotal investment $117,300.00\n"
        "Important information\n"
    )
    pasted = client.post(
        "/api/documents/read",
        params={"target": TARGET},
        content=text.encode(),
        headers={"Content-Type": "text/plain"},
    ).json()
    [table] = pasted["tables"]
    assert (table["status"], table["reason"], table["rows"]) == ("not_found", "no_positions", [])
    assert pasted["outcome"] == "needs_repair"
    assert {f["key"] for f in pasted["found"]} >= {"closing", "period"}
    client.post(f"{URL}/{proposed_id(client)}/retire")
