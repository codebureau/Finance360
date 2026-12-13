"""The existing novated lease through the Tax estimate and the Income reconciliation (ADR-0037
sections 2 and 3, issue #171), against a real temporary SQLite database holding the synthetic
household: Alex's Salary (120,000.00, before packaging) with a fortnightly lease of 192.31 pre-tax
and 230.77 post-tax, and an income statement for FY 2025-26. Every figure is invented.

The prefill and the reconciliation's maths are unit tested in ``test_lease_prefill_pure.py``; these
tests prove the queries, the Records-win choice and the routes.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from finance360.core.models.obligation import Obligation, ObligationLease
from finance360.core.money import Money
from support import TestClient

ALEX, JORDAN = 1, 2
BASE = {"dependants": 0, "member_ids": [ALEX, JORDAN]}
YEAR = 2026  # FY 2025-26: the year the Rule pack holds tax figures for, and Alex's statement
SALARY_NETTED = "114999.94"  # 120,000.00 less 26 x 192.31


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    return started_household


def preview(client: TestClient, whatif_id: int | None = None, year: int = YEAR) -> dict[str, Any]:
    res = client.post(
        "/api/tax/estimates/preview", json={**BASE, "financial_year": year, "whatif_id": whatif_id}
    )
    assert res.status_code == 200, res.text
    return dict(res.json())


def whatif(client: TestClient, name: str, overrides: list[dict[str, Any]]) -> int:
    res = client.post(
        "/api/tax/whatifs", json={"name": name, "financial_year": YEAR, "overrides": overrides}
    )
    assert res.status_code == 201, res.text
    return int(res.json()["id"])


def alex_statement_id(client: TestClient) -> int:
    records = client.get("/api/tax/records", params={"financial_year": YEAR}).json()
    return next(
        r["id"]
        for r in records
        if r["record_type"] == "income_statement" and r["member_id"] == ALEX
    )


def without_alex_statement(client: TestClient) -> int:
    return whatif(
        client, "No statement", [{"op": "exclude_record", "record_id": alex_statement_id(client)}]
    )


def lines_of(view: dict[str, Any], label: str) -> dict[str, Any]:
    return next(p for p in view["prefill"] if p["member_id"] == ALEX and p["label_key"] == label)


def total(view: dict[str, Any], member_id: int, label: str) -> dict[str, Any] | None:
    return next(
        (t for t in view["totals"] if t["member_id"] == member_id and t["label_key"] == label),
        None,
    )


def test_with_no_statement_the_salary_is_net_of_the_lease_and_says_where_from(
    sample: TestClient,
) -> None:
    view = preview(sample, without_alex_statement(sample))
    salary = total(view, ALEX, "salary")
    assert salary is not None and salary["value"]["amount"] == SALARY_NETTED
    assert salary["source"] == "lease_derived" and salary["contributions"] == []
    line = lines_of(view, "salary")
    assert line["status"] == "counted" and line["source"] == "lease_derived"
    assert line["value"]["amount"] == SALARY_NETTED
    # traceable: the lease, its portion and the days
    assert "Alex novated lease (Sample Lessor)" in line["text"]
    assert "$192.31" in line["text"] and "365 of 365 days" in line["text"]
    # the post-tax portion fills its own label, on no return, so it is a line, not a total
    post = lines_of(view, "novated_lease_post_tax")
    assert post["status"] == "counted" and post["value"]["amount"] == "6000.02"
    assert post["source"] == "lease_derived" and "$230.77" in post["text"]
    assert total(view, ALEX, "novated_lease_post_tax") is None
    # Jordan has no lease: his forecast is untouched by any of this
    assert lines_of_member(view, JORDAN)["source"] == "stream"


def lines_of_member(view: dict[str, Any], member_id: int) -> dict[str, Any]:
    return next(p for p in view["prefill"] if p["member_id"] == member_id)


def test_the_estimate_taxes_the_netted_salary_not_the_gross(sample: TestClient) -> None:
    """The money path: Alex's taxable income is lower by exactly the pre-tax packaging."""
    netted = preview(sample, without_alex_statement(sample))
    gross = whatif(
        sample,
        "Gross stated",
        [
            {"op": "exclude_record", "record_id": alex_statement_id(sample)},
            {"op": "set", "member_id": ALEX, "label": "salary", "amount": "120000.00"},
        ],
    )
    stated = preview(sample, gross)
    # 26 x 192.31 = 5,000.06; the engine takes taxable income to whole dollars (down), so the gap
    # is the packaging to within that dollar
    assert 500_006 <= taxable_of(stated, ALEX) - taxable_of(netted, ALEX) < 500_006 + 100
    assert taxable_of(stated, JORDAN) == taxable_of(netted, JORDAN)  # no lease: untouched


def taxable_of(view: dict[str, Any], member_id: int) -> int:
    member = next(m for m in view["members"] if m["member_id"] == member_id)
    return cents(str(member["taxable_income"]))


def test_where_a_statement_exists_records_win_and_the_lease_is_listed_with_the_reason(
    sample: TestClient,
) -> None:
    view = preview(sample)
    salary = total(view, ALEX, "salary")
    assert salary is not None and salary["source"] == "records" and salary["contributions"]
    for label in ("salary", "novated_lease_post_tax"):
        line = lines_of(view, label)
        assert line["status"] == "records_win" and line["value"]["amount"] == "0.00"
        assert line["source"] == "lease_derived"
        assert "income statement is recorded" in line["text"] and "lease" in line["text"].lower()
    assert "Alex novated lease (Sample Lessor)" in lines_of(view, "salary")["text"]


def test_an_override_beats_a_lease_derived_value(sample: TestClient) -> None:
    stated = whatif(
        sample,
        "Stated salary",
        [
            {"op": "exclude_record", "record_id": alex_statement_id(sample)},
            {"op": "set", "member_id": ALEX, "label": "salary", "amount": "110000.00"},
        ],
    )
    view = preview(sample, stated)
    salary = total(view, ALEX, "salary")
    assert salary is not None and salary["value"]["amount"] == "110000.00"
    assert salary["source"] == "stated" and salary["overridden"] is True
    assert lines_of(view, "salary")["status"] == "overridden"
    applied = next(o for o in view["overrides"] if o["op"] == "set")
    assert applied["replaced"]["amount"] == SALARY_NETTED


def add_quote(client: TestClient, pre_tax_minor: int) -> None:
    """A Lease quote on Alex's Salary: the same row with ``status = 'quote'``."""
    factory: sessionmaker[Session] = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session, session.begin():
        existing = session.query(ObligationLease).one()
        row = Obligation(
            name="Quote only",
            kind_key="novated_lease",
            status="quote",
            member_id=ALEX,
            start_on=date(2025, 7, 1),
            end_on=date(2029, 6, 30),
        )
        row.lease = ObligationLease(
            income_stream_id=existing.income_stream_id,
            frequency="fortnightly",
            payment=Money(pre_tax_minor * 2, "AUD"),
            pre_tax_portion=Money(pre_tax_minor, "AUD"),
            post_tax_portion=Money(pre_tax_minor, "AUD"),
            residual=Money(0, "AUD"),
        )
        session.add(row)


def test_a_lease_quote_never_reaches_the_prefill_or_the_reconciliation(sample: TestClient) -> None:
    made = without_alex_statement(sample)
    before = preview(sample, made)
    before_recon = sample.get("/api/tax/income-reconciliation", params={"financial_year": YEAR})
    add_quote(sample, 900_000)  # 9,000.00 a fortnight pre-tax: it would be unmissable
    after = preview(sample, made)
    assert total(after, ALEX, "salary") == total(before, ALEX, "salary")
    assert lines_of(after, "salary")["value"]["amount"] == SALARY_NETTED
    assert lines_of(after, "novated_lease_post_tax")["value"]["amount"] == "6000.02"
    assert (
        sample.get("/api/tax/income-reconciliation", params={"financial_year": YEAR}).json()
        == before_recon.json()
    )


def reconciliation(client: TestClient, year: int) -> dict[str, Any]:
    res = client.get("/api/tax/income-reconciliation", params={"financial_year": year})
    assert res.status_code == 200, res.text
    return dict(res.json())


def cents(text: str) -> int:
    return int(text.replace(".", "").replace(",", ""))


def test_the_reconciliation_adds_the_packaging_back_and_still_balances(sample: TestClient) -> None:
    body = reconciliation(sample, YEAR)
    alex = next(m for m in body["members"] if m["member_id"] == ALEX)
    assert alex["gross_pay"] == "115000.00" and alex["pre_tax_packaging"] == "5000.00"
    assert alex["total_pay"] == "120000.00"  # the Salary's own gross, which is before packaging
    assert alex["package"] == "134400.00"  # total pay before packaging + 14,400.00 super
    keys = [s["key"] for s in alex["slices"]]
    assert keys == ["tax", "super", "packaging", "lease", "other", "take_home", "unreconciled"]
    amounts = {s["key"]: s["amount"] for s in alex["slices"]}
    assert amounts["packaging"] == "5000.00" and amounts["lease"] == "6000.00"
    # Unreconciled stays signed and visible: the packaging is on both sides of it
    assert alex["unreconciled"] == "200.00"
    parts = sum(cents(s["amount"]) for s in alex["slices"] if s["key"] != "unreconciled")
    assert cents(alex["package"]) == parts + cents(alex["unreconciled"])
    jordan = next(m for m in body["members"] if m["member_id"] == JORDAN)
    assert jordan["pre_tax_packaging"] == "0.00" and "packaging" not in {
        s["key"] for s in jordan["slices"]
    }


def test_the_modelled_take_home_is_compared_with_the_statement_and_the_entered_figure(
    sample: TestClient,
) -> None:
    body = reconciliation(sample, YEAR)
    assert [m["member_id"] for m in body["modelled"]] == [ALEX]  # Jordan has no lease
    m = body["modelled"][0]
    assert m["total_pay"] == "120000.00" and m["pre_tax_packaging"] == "5000.06"
    assert m["taxable_salary"] == SALARY_NETTED and m["post_tax_lease"] == "6000.02"
    assert m["tax"] is not None and m["tax_note"] == ""
    # modelled take-home = taxable salary - tax - post-tax lease, to the cent
    assert cents(m["take_home"]) == cents(SALARY_NETTED) - cents(m["tax"]) - 600_002
    # both differences are signed and always shown (received/entered less modelled)
    assert m["net_pay_received"] == "79100.00" and m["entered_take_home"] == "91000.00"
    assert cents(m["unreconciled_vs_received"]) == 7_910_000 - cents(m["take_home"])
    # the statement and the Salary now share one gross convention, so what is left is the 1,200.00
    # of other deductions the model does not take (to within about 40.00), not a packaging mismatch
    assert m["unreconciled_vs_received"] == "-1162.25"
    assert cents(m["unreconciled_vs_entered"]) == 9_100_000 - cents(m["take_home"])


def test_a_year_the_pack_has_no_tax_figures_for_models_what_it_can_and_says_why(
    sample: TestClient,
) -> None:
    body = reconciliation(sample, 2027)
    (m,) = body["modelled"]
    assert m["tax"] is None and m["take_home"] is None and m["tax_note"]
    assert m["unreconciled_vs_entered"] is None and m["net_pay_received"] is None
    assert m["total_pay"] == "120000.00" and m["pre_tax_packaging"] == "5000.06"
    assert body["members"] == []  # no income statement in that year
