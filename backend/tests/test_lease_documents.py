"""Reading a lease schedule or a Lease quote from a document (ADR-0037, issue #192).

Unit: the shipped ``novated-lease-schedule`` profile reads the two committed synthetic PDFs
(``scripts/make_lease_document_fixtures.py``) to an exact Reading, in the Document service with no
database. Integration: against the synthetic household, a Library document links to a Lease quote
and the link is still there once the quote is accepted. Every lessor, name and amount is invented.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents import registry, service
from finance360.capabilities.library import registry as link_kinds
from finance360.capabilities.projection import lease_fill_target
from finance360.core.money import BASE_CURRENCY, Money
from finance360.plugins.documents.ato_income_statement import PROFILE as ATO
from finance360.plugins.documents.lease_schedule import PROFILE
from support import TestClient, register_declared_target, register_income_statement_target

DOCUMENTS = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household" / "documents"
SCHEDULE = DOCUMENTS / "lease_schedule_sample.pdf"
QUOTE = DOCUMENTS / "lease_quote_sample.pdf"
TARGET = "projection.lease"


def aud(minor: int) -> Money:
    return Money(minor, BASE_CURRENCY)


@pytest.fixture
def profiles() -> None:
    register_declared_target(lease_fill_target)
    register_income_statement_target()
    registry.register(PROFILE)
    registry.register(ATO)


def figures(reading: r.Reading) -> dict[str, tuple[object, int, str]]:
    return {f.key: (f.value, f.page, f.label) for f in reading.found}


def test_the_lease_schedule_reads_to_the_exact_figures_of_the_existing_lease(
    profiles: None,
) -> None:
    reading = service.read_pdf(SCHEDULE.read_bytes(), TARGET, expected_fy=None)
    assert reading.outcome == r.OK
    assert (reading.profile_key, reading.profile_version) == ("novated-lease-schedule", 1)
    assert figures(reading) == {
        "frequency": ("Fortnightly", 1, "Payment frequency"),
        "payment": (aud(42308), 1, "Total lease payment"),
        "pre_tax_portion": (aud(19231), 1, "Pre-tax portion"),
        "post_tax_portion": (aud(23077), 1, "Post-tax portion"),
        "running_costs": (aud(11000), 1, "Running costs included"),
        "residual": (aud(2_150_000), 1, "Residual payment"),
        "taxable_value": (aud(900_000), 1, "Taxable value a year"),
        "start_on": (date(2024, 11, 25), 1, "Lease start date"),
        "end_on": (date(2028, 11, 24), 1, "Lease end date"),
    }
    assert reading.not_found == () and reading.checks == ()


def test_the_same_profile_reads_the_quote_under_its_own_wording_for_three_labels(
    profiles: None,
) -> None:
    reading = service.read_pdf(QUOTE.read_bytes(), TARGET, expected_fy=None)
    assert reading.outcome == r.OK
    assert reading.profile_key == "novated-lease-schedule"
    assert figures(reading) == {
        "frequency": ("Fortnightly", 1, "Repayment frequency"),
        "payment": (aud(38000), 1, "Total lease payment"),
        "pre_tax_portion": (aud(24000), 1, "Pre-tax portion"),
        "post_tax_portion": (aud(14000), 1, "Post-tax portion"),
        "running_costs": (aud(9500), 1, "Running costs included"),
        "residual": (aud(1_800_000), 1, "Residual payment"),
        "taxable_value": (aud(800_000), 1, "Taxable value a year"),
        "start_on": (date(2027, 2, 1), 1, "Proposed start date"),
        "end_on": (date(2031, 1, 31), 1, "Proposed end date"),
    }


def test_the_lease_profile_claims_neither_another_document_nor_is_claimed_by_it(
    profiles: None,
) -> None:
    ato = DOCUMENTS / "ato_income_statement_sample.pdf"
    assert service.read_pdf(ato.read_bytes(), TARGET, expected_fy=None).outcome == r.UNRECOGNISED
    reading = service.read_pdf(ato.read_bytes(), "tax.income_statement", expected_fy=2026)
    assert reading.profile_key == "ato-income-statement"


# --- integration: a Library document links to a quote, and the link survives acceptance -------


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    return started_household


def add_quote_document(client: TestClient) -> int:
    res = client.post(
        "/api/library/documents",
        params={"file_name": QUOTE.name},
        content=QUOTE.read_bytes(),
        headers={"Content-Type": "application/pdf"},
    )
    assert res.status_code in (200, 201), res.text
    return int(res.json()["document"]["id"])


def linked_documents(client: TestClient, obligation_id: int) -> list[dict[str, Any]]:
    res = client.get("/api/library/links", params={"kind": "obligation", "id": obligation_id})
    assert res.status_code == 200, res.text
    return list(res.json())


def test_a_quote_is_offered_to_link_a_document_and_the_link_survives_acceptance(
    sample: TestClient,
) -> None:
    quote = next(
        q for q in sample.get("/api/lease-quotes").json() if q["name"] == "Quote A (Sample Lessor)"
    )
    factory: sessionmaker[Session] = sample.app.state.session_factory  # type: ignore[attr-defined]
    kind = link_kinds.get("obligation")
    assert kind is not None
    with factory() as s:  # the picker offers quotes, marked as such, beside leases
        offered = [name for _, name in kind.candidates(s, "")]
    assert "Alex novated lease (Sample Lessor)" in offered
    assert "Quote A (Sample Lessor) (quote)" in offered
    document = add_quote_document(sample)
    linked = sample.post(
        "/api/library/links",
        json={"document_id": document, "target_kind": "obligation", "target_id": quote["id"]},
    )
    assert linked.status_code == 201, linked.text
    before = linked_documents(sample, quote["id"])
    assert [d["document"]["id"] for d in before] == [document]
    assert before[0]["link"]["label"] == "Quote A (Sample Lessor)"

    accepted = sample.post(f"/api/lease-quotes/{quote['id']}/accept")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["lease"]["status"] == "existing"
    after = linked_documents(sample, quote["id"])
    assert [d["link"]["id"] for d in after] == [d["link"]["id"] for d in before]
    assert after[0]["link"]["label"] == "Quote A (Sample Lessor)"
