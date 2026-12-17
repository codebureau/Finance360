"""The Lease comparison (ADR-0038, issue #182) against a real temporary SQLite database holding the
synthetic household: Alex's Salary (120,000.00 before packaging) with its existing lease and two
invented quotes that differ in payment, split and term, both from 1 February 2027.

The maths is unit tested in ``test_lease_compare_pure.py``. These tests prove the service reader
(quotes selected only for the comparison), the year default, the routes' shape and errors, the
year without tax tables, and that the comparison writes nothing.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.projection import service as projection
from finance360.capabilities.tax import service as tax_service
from finance360.core.db import Base
from finance360.core.money import Money, scale
from support import TestClient

ALEX = "Alex Sample"
FULL_YEAR = 2028  # FY 2027-28: the first full year of both quotes, and the Rule pack holds it
NO_TABLES_YEAR = 2027  # FY 2026-27: no tax tables in the Rule pack


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    """The household with FY 2027-28 started from the earlier figures, as the running sample
    household has it (``rule_figures_carry.json``); the plain start-up has no such year."""
    res = started_household.post("/api/rule-figures/carry", json={"financial_year": FULL_YEAR})
    assert res.status_code in (200, 201), res.text
    return started_household


def factory_of(client: TestClient) -> sessionmaker[Session]:
    return client.app.state.session_factory  # type: ignore[attr-defined, no-any-return]


def alex_stream(client: TestClient) -> int:
    streams = client.get("/api/income-streams").json()
    return next(int(s["id"]) for s in streams if s["owners"][0]["member_name"] == ALEX)


def compare(client: TestClient, year: int | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {"income_stream_id": alex_stream(client)}
    if year is not None:
        params["financial_year"] = year
    res = client.get("/api/lease-quotes/comparison", params=params)
    assert res.status_code == 200, res.text
    return dict(res.json())


def minor(text: str | None) -> int:
    assert text is not None
    return int(text.replace(".", ""))


def test_the_default_year_is_the_first_full_year_and_the_quotes_give_different_results(
    sample: TestClient,
) -> None:
    body = compare(sample)
    assert (body["financial_year"], body["default_year"]) == (FULL_YEAR, FULL_YEAR)
    assert body["financial_year_label"] == "2027-28" and body["default_note"] == ""
    assert [y["financial_year"] for y in body["years"]] == [2027, 2028, 2029, 2030, 2031]
    assert body["tax_available"] is True and body["tax_note"] == ""
    names = [o["name"] for o in body["options"]]
    assert names == [
        "No lease",
        "Keep current",
        "Quote A (Sample Lessor)",
        "Quote B (Sample Financier)",
    ]
    assert [o["kind"] for o in body["options"]] == ["no_lease", "current", "quote", "quote"]
    no_lease, current, a, b = body["options"]
    # Pay is the Salary's gross in every column; packaging is each option's own, not stacked.
    assert {o["pay_before_packaging"]["amount"] for o in body["options"]} == {"120000.00"}
    assert no_lease["pre_tax_packaging"]["amount"] == "0.00"
    assert a["pre_tax_packaging"]["amount"] == "6240.00"  # 240.00 x 26
    assert a["post_tax_lease"]["amount"] == "3640.00"  # 140.00 x 26
    assert b["pre_tax_packaging"]["amount"] == "4030.00"  # 155.00 x 26
    assert b["post_tax_lease"]["amount"] == "7800.00"  # 300.00 x 26
    assert a["take_home_given_up"]["amount"] != b["take_home_given_up"]["amount"]
    assert a["tax_saved"]["amount"] != b["tax_saved"]["amount"]
    assert minor(a["tax_saved"]["amount"]) > minor(b["tax_saved"]["amount"])  # more pre-tax
    for option in (current, a, b):
        assert minor(option["take_home_given_up"]["amount"]) == (
            minor(no_lease["take_home"]["amount"]) - minor(option["take_home"]["amount"])
        )
    assert no_lease["take_home_given_up"] is None and no_lease["tax_saved"] is None
    assert [o["quote_id"] for o in body["options"]][:2] == [None, None]
    assert a["lease_days"] == b["lease_days"] == body["year_days"] == 366  # 2028 is a leap year
    assert current["lease_days"] == 366
    gap = body["common_gap"]
    assert gap["baseline_name"] == "Keep current"
    assert minor(gap["gap"]) == minor(gap["entered_take_home"]) - minor(gap["modelled_take_home"])
    assert body["options"][2]["take_home"]["source"] == "calculated"
    assert body["options"][2]["tax"]["source"] == "rule_figure"
    assert "Quote A" not in no_lease["pre_tax_packaging"]["inputs"]
    assert "No lease is packaged" in no_lease["pre_tax_packaging"]["inputs"]


def test_a_year_is_taken_as_asked_and_one_without_tax_tables_says_what_is_missing(
    sample: TestClient,
) -> None:
    body = compare(sample, 2026)  # FY 2025-26: the quotes are not yet in force
    assert body["financial_year"] == 2026 and body["default_year"] == FULL_YEAR
    no_lease, current, a, b = body["options"]
    assert a["lease_days"] == 0 and a["pre_tax_packaging"]["amount"] == "0.00"
    assert a["take_home_given_up"]["amount"] == "0.00"
    assert current["lease_days"] == 365 and current["pre_tax_packaging"]["amount"] != "0.00"
    assert [y["financial_year"] for y in body["years"]][0] == 2026  # always offers the asked year

    # A year without tax tables says what is missing and still shows the lines that need none.
    body = compare(sample, NO_TABLES_YEAR)
    assert body["tax_available"] is False
    assert "2026-27" in body["tax_note"] and "Rule pack" in body["tax_note"]
    no_lease, current, a, b = body["options"]
    assert a["pre_tax_packaging"]["amount"] != "0.00" and a["post_tax_lease"]["amount"] != "0.00"
    assert a["taxable_salary"]["amount"] is not None
    for option in (no_lease, current, a, b):
        assert option["tax"]["amount"] is None and option["take_home"]["amount"] is None
        assert option["tax"]["inputs"] == body["tax_note"]
    for option in (current, a, b):
        assert option["take_home_given_up"]["amount"] is None
        assert option["tax_saved"]["amount"] is None
    assert body["common_gap"] is None


def test_an_unknown_salary_is_not_found_and_a_bad_year_or_missing_salary_is_rejected(
    sample: TestClient,
) -> None:
    path = "/api/lease-quotes/comparison"
    assert sample.get(path, params={"income_stream_id": 99999}).status_code == 404
    alex = alex_stream(sample)
    bad = sample.get(path, params={"income_stream_id": alex, "financial_year": 1800})
    assert bad.status_code == 422 and bad.json()["errors"]
    assert sample.get(path).status_code == 422


def test_only_the_comparison_reads_quotes_and_a_salary_with_none_compares_with_no_lease(
    sample: TestClient,
) -> None:
    alex = alex_stream(sample)
    with factory_of(sample).begin() as session:
        existing = tax_service.lease_facts(session, [alex])[alex]
        quotes = tax_service.lease_facts(session, [alex], tax_service.QUOTE_LEASE)[alex]
        assert [lease.name for lease in existing] == ["Alex novated lease (Sample Lessor)"]
        assert [lease.name for lease in quotes] == [
            "Quote A (Sample Lessor)",
            "Quote B (Sample Financier)",
        ]
        assert all(q.obligation_id is not None for q in quotes)
        facts = [f for f in tax_service.stream_facts(session, {1, 2}) if f.stream_id == alex][0]
        assert [lease.name for lease in facts.leases] == ["Alex novated lease (Sample Lessor)"]
        view = projection.compare_lease_quotes(session, alex)
        assert [o.name for o in view.comparison.options] == [
            "No lease",
            "Keep current",
            "Quote A (Sample Lessor)",
            "Quote B (Sample Financier)",
        ]
    jordan = next(
        int(s["id"])
        for s in sample.get("/api/income-streams").json()
        if s["owners"][0]["member_name"] == "Jordan Sample"
    )
    res = sample.get(
        "/api/lease-quotes/comparison", params={"income_stream_id": jordan, "financial_year": 2026}
    )
    assert res.status_code == 200, res.text
    assert [o["name"] for o in res.json()["options"]] == ["No lease"]
    assert res.json()["common_gap"]["baseline_name"] == "No lease"


def _row_counts(client: TestClient) -> dict[str, int]:
    with factory_of(client).begin() as session:
        return {
            table.name: int(session.scalar(select(func.count()).select_from(table)) or 0)
            for table in Base.metadata.sorted_tables
        }


def test_the_comparison_writes_nothing(sample: TestClient) -> None:
    before = _row_counts(sample)
    assert before["obligation"] and before["audit_event"]
    for year in (None, 2026, NO_TABLES_YEAR, 2030):
        compare(sample, year)
    assert _row_counts(sample) == before


def test_super_fringe_benefits_residual_and_cost_over_the_term_read_the_fixture_quotes(
    sample: TestClient,
) -> None:
    """FY 2027-28 (366 days): the fixture captures the invented FBT figures for it (gross-up 1.9500,
    threshold 1,500.00), Quote A has a taxable value and Quote B is exempt (entered nil)."""
    body = compare(sample)
    no_lease, current, a, b = body["options"]
    # Fringe: A 8,000.00 less 3,640.00 of contributions leaves 4,360.00, x 1.9500; B is exempt.
    assert a["reportable_fringe_benefits"]["amount"] == "8502.00"
    assert len(a["fringe_warnings"]) == 1 and "4,360.00" in a["fringe_warnings"][0]
    assert b["reportable_fringe_benefits"]["amount"] == "0.00" and b["fringe_warnings"] == []
    assert no_lease["reportable_fringe_benefits"]["amount"] == "0.00"
    assert "counted in the surcharge income" in a["tax"]["inputs"]
    assert "counted in the surcharge income" not in b["tax"]["inputs"]
    # Residual: a stated figure at the lease's end; No lease has none.
    assert no_lease["residual"] is None and no_lease["cost_over_term"] is None
    assert (a["residual"]["amount"], a["residual_on"]) == ("18000.00", "2031-01-31")
    assert (b["residual"]["amount"], b["residual_on"]) == ("26500.00", "2030-01-31")
    assert "not a modelled cash flow" in a["residual"]["inputs"]
    # Cost over the term: given up x term days / 366, plus the residual once.
    assert (a["term_days"], b["term_days"]) == (1461, 1096)
    assert current["cost_over_term"] is None and current["term_days"] is None
    for option, days in ((a, 1461), (b, 1096)):
        held = scale(Money(minor(option["take_home_given_up"]["amount"]), "AUD"), days, 366)
        assert minor(option["term_take_home_given_up"]["amount"]) == held.amount_minor
        assert minor(option["cost_over_term"]["amount"]) == held.amount_minor + minor(
            option["residual"]["amount"]
        )
        assert "at FY 2027-28's figures" in option["term_take_home_given_up"]["inputs"]
    assert any("No lease also means no car" in text for text in body["exclusions"])
    assert not any("surcharge effects" in text for text in body["exclusions"])
    # Super on the Salary's base after packaging, at FY 2027-28's 12%: A's full-year pre-tax
    # 6,240.00 (240.00 x 26) comes off 120,000.00.
    assert no_lease["employer_super"]["amount"] == "14400.00"
    assert a["employer_super"]["amount"] == "13651.20"  # (120,000.00 - 6,240.00) x 12%
    # And in a year with an SG rate:
    body = compare(sample, NO_TABLES_YEAR)  # FY 2026-27: the pack holds 12%, but no tax tables
    no_lease, current, a, b = body["options"]
    assert no_lease["employer_super"]["amount"] == "14400.00"  # 120,000.00 x 12%
    # Quote A's pre-tax 6,240.00 x 150 / 365 days = 2,564.38 comes off the base (after packaging).
    assert a["pre_tax_packaging"]["amount"] == "2564.38"
    assert a["employer_super"]["amount"] == "14092.27"  # (120,000.00 - 2,564.38) x 12%
    assert a["employer_super"]["source"] == "rule_figure"


def test_the_year_by_year_series_has_a_gap_per_year_without_figures_and_flags_part_years(
    sample: TestClient,
) -> None:
    res = sample.get(
        "/api/lease-quotes/comparison/years", params={"income_stream_id": alex_stream(sample)}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    rows = {r["financial_year"]: r for r in body["years"]}
    assert min(rows) == 2027 and max(rows) >= 2030
    assert rows[2027]["label"] == "2026-27"
    keys = [p["name"] for p in rows[FULL_YEAR]["points"]]
    assert keys[0] == "Keep current" and len(keys) == 3  # No lease is the baseline, not a line
    # FY 2026-27: the quotes start 1 February 2027 (part-year) and the year has no tax tables.
    quote_a = rows[NO_TABLES_YEAR]["points"][1]
    assert quote_a["part_year"] is True and quote_a["lease_days"] == 150
    assert quote_a["take_home_given_up"] is None and "2026-27" in quote_a["gap_reason"]
    # FY 2027-28 has figures and equals the one-year comparison, to the cent.
    single = {o["name"]: o for o in compare(sample, FULL_YEAR)["options"]}
    for point in rows[FULL_YEAR]["points"]:
        assert point["gap_reason"] == "" and point["part_year"] is False
        assert point["take_home_given_up"] == single[point["name"]]["take_home_given_up"]["amount"]
    # A later year the Rule pack lacks is a gap, not carried forward.
    assert all(p["take_home_given_up"] is None for p in rows[2031]["points"])


def test_the_year_by_year_series_answers_404_for_an_unknown_salary_and_422_without_one(
    started_household: TestClient,
) -> None:
    path = "/api/lease-quotes/comparison/years"
    assert started_household.get(path, params={"income_stream_id": 999_999}).status_code == 404
    assert started_household.get(path).status_code == 422
