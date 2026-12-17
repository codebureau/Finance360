"""The payslip Document profile and the Salary Fill target (issue #173, ADR-0024, ADR-0026,
ADR-0037): the shipped profile reads the synthetic payslip to an exact Reading, a payslip whose
gross is after packaging is warned about, the profile reads no personal detail, reading never
creates a Tax record, a saved Salary links to its payslip in the Library, and the profile can be
authored over MCP. Every name, figure and file here is invented."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from test_mcp_documents import add, call, row_counts
from test_mcp_documents import token as token  # the Access token fixture

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents import registry, service
from finance360.capabilities.documents.text import normalise
from finance360.capabilities.library import registry as link_kinds
from finance360.capabilities.projection import salary_fill_target as fill
from finance360.core.models.tax_record import TaxRecord
from finance360.core.money import Money
from finance360.plugins.documents.payslip_sample_employer import PROFILE
from support import TestClient, register_declared_target

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "fixtures" / "sample_household" / "documents" / "payslip_sample.pdf"
POST_PACKAGING = REPO / "fixtures" / "documents" / "payslip_sample_post_packaging_gross.pdf"
GOLDEN = json.loads(
    (
        REPO / "fixtures" / "sample_household" / "documents" / "payslip_sample_reading.json"
    ).read_text("utf-8")
)
TARGET = "projection.salary"
pytestmark = pytest.mark.usefixtures("fast_hash")


@pytest.fixture
def salary_profile() -> Iterator[None]:
    """The target and the shipped profile, as ``create_app`` registers them (for the unit tests)."""
    register_declared_target(fill)
    registry.register(PROFILE)
    try:
        yield
    finally:
        registry.unregister(PROFILE.key)
        registry.unregister_target(TARGET)


def money_of(reading: r.Reading) -> dict[str, int]:
    return {f.key: f.value.amount_minor for f in reading.found if isinstance(f.value, Money)}


# --- unit: the profile against the PDF, no database ----------------------------------------------


@pytest.mark.usefixtures("salary_profile")
def test_the_sample_payslip_reads_to_ok_with_every_figure_exact() -> None:
    reading = service.read_pdf(SAMPLE.read_bytes(), TARGET)
    assert reading.outcome == r.OK
    assert (reading.profile_key, reading.profile_version) == ("payslip-sample-employer", 1)
    assert [f.value for f in reading.found if f.key == "frequency"] == ["Fortnightly"]
    # Alex's fortnight in minor units, and the year to date after ten pays
    assert money_of(reading) == {
        "gross_pay": 461538,
        "pre_tax_packaging": 19231,
        "taxable_pay": 442307,
        "post_tax_lease": 23077,
        "ytd_gross": 4615380,
        "ytd_tax_withheld": 1018000,
    }
    assert reading.not_found == ()
    assert [(c.kind, c.status) for c in reading.checks] == [("sum", r.AGREE)]


@pytest.mark.usefixtures("salary_profile")
def test_a_gross_printed_after_packaging_is_warned_about_not_filled_silently() -> None:
    """The Salary gross is before packaging (ADR-0037 section 2): taxable plus packaging."""
    reading = service.read_pdf(POST_PACKAGING.read_bytes(), TARGET)
    assert reading.outcome == r.WARNINGS
    assert [(c.kind, c.status) for c in reading.checks] == [("sum", r.DISAGREE)]
    assert money_of(reading)["gross_pay"] == 442307  # shown as printed, for the owner to judge


def test_the_profile_reads_no_personal_detail() -> None:
    """A payslip prints the employee's name and number; the profile matches on none of it."""
    texts = [*PROFILE.claim]
    for f in PROFILE.fields:
        texts.extend(f.labels)
    for text in texts:
        padded = f" {normalise(text)} "
        assert not any(
            f" {term}" in padded for term in ("employee", "name", "address", "tax file", "tfn")
        ), text


def test_the_fill_target_names_the_form_fields_and_links_to_the_salary() -> None:
    assert (fill.KEY, fill.LINK_KIND) == ("projection.salary", "income_stream")
    assert {k for k, _ in fill.FIELDS} == {
        "frequency",
        "gross_pay",
        "pre_tax_packaging",
        "taxable_pay",
        "post_tax_lease",
        "ytd_gross",
        "ytd_tax_withheld",
    }


# --- integration: the API, the Library and Tax records, on the synthetic household ---------------


def alex_stream_id(client: TestClient) -> int:
    streams = client.get("/api/income-streams").json()
    return next(s["id"] for s in streams if s["name"].startswith("Alex salary"))


def read_payslip(client: TestClient, pdf: Path = SAMPLE) -> Any:
    return client.post(
        "/api/documents/read",
        params={"target": TARGET},
        content=pdf.read_bytes(),
        headers={"Content-Type": "application/pdf"},
    )


def test_the_api_reads_the_payslip_to_the_pinned_reading(started_household: TestClient) -> None:
    res = read_payslip(started_household)
    assert res.status_code == 200, res.text
    assert res.json() == GOLDEN


def test_reading_a_payslip_writes_nothing_and_never_makes_a_tax_record(
    started_household: TestClient,
) -> None:
    before = row_counts(started_household)
    assert read_payslip(started_household).json()["outcome"] == "ok"
    assert row_counts(started_household) == before
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.scalar(select(func.count()).select_from(TaxRecord)) == before["tax_record"]


def test_a_saved_salary_links_to_its_payslip_and_no_tax_record_is_made(
    started_household: TestClient,
) -> None:
    """What the form does on Save: add the PDF to the Library and link it to the Salary."""
    stream = alex_stream_id(started_household)
    tax_before = row_counts(started_household)["tax_record"]
    document = add(started_household, "payslip_sample.pdf", SAMPLE.read_bytes(), "application/pdf")
    linked = started_household.post(
        "/api/library/links",
        json={"document_id": document, "target_kind": "income_stream", "target_id": stream},
    )
    assert linked.status_code == 201, linked.text
    [item] = started_household.get(
        "/api/library/links", params={"kind": "income_stream", "id": stream}
    ).json()
    assert item["document"]["id"] == document
    assert (item["link"]["target_kind"], item["link"]["kind_title"]) == ("income_stream", "Salary")
    assert item["link"]["route"] == f"/income-streams/{stream}"
    assert row_counts(started_household)["tax_record"] == tax_before


def test_the_salary_link_kind_describes_finds_and_survives_a_removed_salary(
    started_household: TestClient,
) -> None:
    stream = alex_stream_id(started_household)
    kind = link_kinds.get("income_stream")
    assert kind is not None
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert kind.exists(s, stream) and not kind.exists(s, 99999)
        assert kind.lineage(s, stream) == [stream]
        assert kind.describe(s, [stream])[stream].route == f"/income-streams/{stream}"
        assert kind.describe(s, [99999])[99999].removed is True
        assert [i for i, _ in kind.candidates(s, "alex")] == [stream]
        assert kind.candidates(s, "no such salary") == []


# --- MCP: a payslip profile can be authored and proven against the fixture -----------------------


def draft(**changes: Any) -> dict[str, Any]:
    """The shipped payslip profile under another key, as an agent would propose a real layout."""
    shipped = json.loads(
        (
            REPO
            / "backend"
            / "finance360"
            / "plugins"
            / "documents"
            / "payslip_sample_employer"
            / "profile.json"
        ).read_text("utf-8")
    )
    return {**shipped, "key": "payslip-proposed-layout", **changes}


def test_list_fill_targets_names_the_salary_form(started_household: TestClient, token: str) -> None:
    targets = {t["key"]: t for t in call(started_household, token, "list_fill_targets")["targets"]}
    salary = targets[TARGET]
    assert {"key": "gross_pay", "type": "money"} in salary["fields"]
    assert {"key": "frequency", "type": "text"} in salary["fields"]
    assert salary["row_groups"] == []


def test_a_proposed_payslip_profile_reads_the_fixture_over_mcp_and_is_saved_inactive(
    started_household: TestClient, token: str
) -> None:
    doc = add(started_household, "payslip_sample.pdf", SAMPLE.read_bytes(), "application/pdf")
    tested = call(started_household, token, "test_profile", profile=draft(), document_id=doc)
    assert (tested["outcome"], tested["acceptable"]) == ("ok", True)
    found = {f["key"]: f["value"] for f in tested["found"]}
    assert found["gross_pay"] == "4615.38" and found["pre_tax_packaging"] == "192.31"
    assert "frequency" in found and found["frequency"] is None  # a text figure is masked over MCP
    assert tested["also_claimed_by"] == ["payslip-sample-employer"]  # the shipped one overlaps
    proposed = call(started_household, token, "propose_profile", profile=draft(), document_id=doc)
    assert (proposed["proposed"], proposed["active"], proposed["outcome"]) == (True, False, "ok")
