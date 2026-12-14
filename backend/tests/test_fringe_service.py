"""Reportable fringe benefits through the Tax estimate and the Income reconciliation (ADR-0037
sections 3 and 4, issue #14), against a real temporary SQLite database holding the synthetic
household: Alex's lease has an annual taxable value of 9,000.00 and a post-tax portion of 230.77
fortnightly (6,000.02 a year), and the household has captured an invented gross-up rate of 1.9500
and an invented threshold of 1,500.00 for FY 2025-26 and FY 2026-27. So the prediction is 2,999.98
grossed up, 5,849.96. Alex's income statement for FY 2025-26 states 9,000.00.

The method is unit tested in ``test_fringe_pure.py`` and ``test_fringe_prefill_pure.py``; these
prove the queries, the choice between Record, prediction and override, and the routes.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from finance360.core.models.obligation import Obligation, ObligationLease
from finance360.core.money import Money
from support import TestClient

ALEX, JORDAN = 1, 2
LABEL = "reportable_fringe_benefits"
BASE = {"dependants": 0, "member_ids": [ALEX, JORDAN]}
YEAR = 2026  # FY 2025-26: Alex has an income statement
PREDICTED = "5849.96"


def capture_fbt(client: TestClient, year: int) -> None:
    """The household captures the FBT figures for a year through the Rule figures route, as it
    would on the screen (invented: a gross-up rate of 1.9500 and a threshold of 1,500.00)."""
    for key, value in (("tax.fbt.gross_up_rate", "19500"), ("tax.fbt.reporting_threshold", "1500")):
        res = client.post(
            "/api/rule-figures",
            json={
                "financial_year": year,
                "key": key,
                "value": value,
                "quote": "An invented sentence.",
            },
        )
        assert res.status_code == 201, res.text


@pytest.fixture
def started(started_household: TestClient) -> TestClient:
    return started_household


@pytest.fixture
def sample(started: TestClient) -> TestClient:
    """The synthetic household with the FBT figures captured for FY 2025-26 as well (the fixture
    captures FY 2026-27's), so the prediction can be compared with Alex's income statement."""
    capture_fbt(started, YEAR)
    return started


def whatif(client: TestClient, name: str, overrides: list[dict[str, Any]]) -> int:
    res = client.post(
        "/api/tax/whatifs", json={"name": name, "financial_year": YEAR, "overrides": overrides}
    )
    assert res.status_code == 201, res.text
    return int(res.json()["id"])


def preview(client: TestClient, whatif_id: int | None = None) -> dict[str, Any]:
    res = client.post(
        "/api/tax/estimates/preview", json={**BASE, "financial_year": YEAR, "whatif_id": whatif_id}
    )
    assert res.status_code == 200, res.text
    return dict(res.json())


def without_statement(client: TestClient, more: tuple[dict[str, Any], ...] = ()) -> int:
    records = client.get("/api/tax/records", params={"financial_year": YEAR}).json()
    statement = next(
        r["id"]
        for r in records
        if r["record_type"] == "income_statement" and r["member_id"] == ALEX
    )
    return whatif(client, "No statement", [{"op": "exclude_record", "record_id": statement}, *more])


def fringe_line(view: dict[str, Any]) -> dict[str, Any]:
    return next(p for p in view["prefill"] if p["member_id"] == ALEX and p["label_key"] == LABEL)


def fringe_total(view: dict[str, Any]) -> dict[str, Any] | None:
    return next(
        (t for t in view["totals"] if t["member_id"] == ALEX and t["label_key"] == LABEL), None
    )


def reconciliation(client: TestClient, year: int) -> dict[str, Any]:
    res = client.get("/api/tax/income-reconciliation", params={"financial_year": year})
    assert res.status_code == 200, res.text
    return dict(res.json())


def cents(text: str) -> int:
    return int(text.replace(".", ""))


def test_a_records_figure_wins_and_the_prediction_is_listed_with_the_reason(
    sample: TestClient,
) -> None:
    view = preview(sample)
    total = fringe_total(view)
    assert total is not None and total["source"] == "records"
    assert total["value"]["amount"] == "9000.00"  # the statement's figure, not the lease's
    line = fringe_line(view)
    assert line["status"] == "records_win" and line["source"] == "lease_derived"
    assert line["value"]["amount"] == "0.00"
    assert "income statement is recorded" in line["text"] and "$5,849.96" in line["text"]


def test_with_no_statement_the_lease_gives_the_figure_and_the_estimate_takes_it(
    sample: TestClient,
) -> None:
    view = preview(sample, without_statement(sample))
    total = fringe_total(view)
    assert total is not None and total["value"]["amount"] == PREDICTED
    assert total["source"] == "lease_derived" and total["contributions"] == []
    line = fringe_line(view)
    assert line["status"] == "counted" and line["value"]["amount"] == PREDICTED
    # traceable: the lease, the taxable value, the contribution and the rate
    for part in ("Alex novated lease (Sample Lessor)", "$9,000.00", "$6,000.02", "1.9500"):
        assert part in line["text"]
    # Jordan has no lease and so no line
    assert not [p for p in view["prefill"] if p["member_id"] == JORDAN and p["label_key"] == LABEL]


def test_an_override_beats_both_the_prediction_and_a_record(sample: TestClient) -> None:
    stated = {"op": "set", "member_id": ALEX, "label": LABEL, "amount": "1000.00"}
    over_prediction = preview(sample, without_statement(sample, (stated,)))
    total = fringe_total(over_prediction)
    assert total is not None and total["value"]["amount"] == "1000.00"
    assert total["source"] == "stated" and total["overridden"] is True
    assert fringe_line(over_prediction)["status"] == "overridden"
    applied = next(o for o in over_prediction["overrides"] if o["op"] == "set")
    assert applied["replaced"]["amount"] == PREDICTED
    over_record = preview(sample, whatif(sample, "Stated over the record", [stated]))
    total = fringe_total(over_record)
    assert total is not None and total["value"]["amount"] == "1000.00"
    assert total["source"] == "stated"


def test_the_reconciliation_balances_whichever_figure_is_in_use(sample: TestClient) -> None:
    """Fringe benefits are notional and take no part in the reconciliation: the package still
    equals the slices plus Unreconciled, to the cent, with the Record, with none and with an
    override stated in the estimate."""
    before = reconciliation(sample, YEAR)
    alex = next(m for m in before["members"] if m["member_id"] == ALEX)
    parts = sum(cents(s["amount"]) for s in alex["slices"] if s["key"] != "unreconciled")
    assert cents(alex["package"]) == parts + cents(alex["unreconciled"])
    assert alex["reportable_fringe_benefits"] == "9000.00"
    sample.post(  # an override in an estimate changes nothing in the reconciliation
        "/api/tax/estimates/preview",
        json={
            **BASE,
            "financial_year": YEAR,
            "whatif_id": whatif(
                sample,
                "Stated in passing",
                [{"op": "set", "member_id": ALEX, "label": LABEL, "amount": "1.00"}],
            ),
        },
    )
    assert reconciliation(sample, YEAR) == before


def test_the_reconciliation_shows_the_record_with_the_prediction_beside_it(
    sample: TestClient,
) -> None:
    (item,) = reconciliation(sample, YEAR)["fringe"]
    assert item["member_id"] == ALEX and item["source"] == "record"
    assert item["amount"] == "9000.00" and item["recorded"] == "9000.00"
    assert "income statement is recorded" in item["note"]
    p = item["prediction"]
    assert (p["fbt_year_start"], p["fbt_year_end"]) == ("2025-04-01", "2026-03-31")
    assert p["amount"] == PREDICTED and p["gross_up_rate"] == "1.9500"
    assert p["threshold"] == "1500.00" and p["below_threshold"] is False
    (lease,) = p["leases"]
    assert (lease["days"], lease["year_days"]) == (365, 365)
    assert (lease["taxable_value"], lease["contribution"], lease["shortfall"]) == (
        "9000.00",
        "6000.02",
        "2999.98",
    )
    assert len(item["warnings"]) == 1 and "never adjusted" in item["warnings"][0]
    figures = {f["key"]: f for f in item["figures"]}
    assert set(figures) == {"tax.fbt.gross_up_rate", "tax.fbt.reporting_threshold"}
    assert all(f["origin"] == "captured" and f["quote"] for f in figures.values())


def test_a_year_with_no_statement_shows_the_lease_derived_figure(sample: TestClient) -> None:
    body = reconciliation(sample, 2027)  # FY 2026-27: the FBT year 1 April 2026 to 31 March 2027
    assert body["members"] == []
    (item,) = body["fringe"]
    assert item["source"] == "lease_derived" and item["amount"] == PREDICTED
    assert item["recorded"] is None and item["note"] == ""
    assert item["prediction"]["fbt_year_start"] == "2026-04-01"


def test_a_year_without_captured_figures_is_not_worked_out_and_says_what_to_capture(
    sample: TestClient,
) -> None:
    (item,) = reconciliation(sample, 2029)["fringe"]  # the household has captured nothing for it
    assert item["source"] == "not_captured" and item["amount"] is None
    assert item["prediction"] is None and item["figures"] == []
    assert item["note"] == "Capture the FBT figures on Rule figures (FY 2028-29)."


def test_a_year_before_the_lease_has_no_fringe_figure(sample: TestClient) -> None:
    assert reconciliation(sample, 2024)["fringe"] == []  # FBT year ended 31 March 2024: no lease


def test_a_lease_quote_never_reaches_the_prediction(sample: TestClient) -> None:
    before = reconciliation(sample, 2027)["fringe"]
    factory: sessionmaker[Session] = sample.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session, session.begin():
        existing = session.query(ObligationLease).one()
        quote = Obligation(
            name="Quote only", kind_key="novated_lease", status="quote", member_id=ALEX
        )
        quote.lease = ObligationLease(
            income_stream_id=existing.income_stream_id,
            frequency="fortnightly",
            payment=Money(100_00, "AUD"),
            pre_tax_portion=Money(50_00, "AUD"),
            post_tax_portion=Money(50_00, "AUD"),
            residual=Money(0, "AUD"),
            taxable_value_minor=99_000_00,
            taxable_value_ccy="AUD",
        )
        session.add(quote)
    assert reconciliation(sample, 2027)["fringe"] == before


def test_a_year_the_household_has_not_captured_is_not_worked_out_even_with_a_record(
    started: TestClient,
) -> None:
    """FY 2025-26 has no captured FBT figures in the fixture: Alex's statement still gives the
    figure in use, and the lease's is not worked out."""
    (item,) = reconciliation(started, YEAR)["fringe"]
    assert item["source"] == "record" and item["amount"] == "9000.00"
    assert item["prediction"] is None and item["warnings"] == []
    line = fringe_line(preview(started))
    assert line["status"] == "records_win" and "not captured" in line["text"]
    no_statement = preview(started, without_statement(started))
    assert fringe_line(no_statement)["status"] == "not_captured"
    assert fringe_total(no_statement) is None  # nothing is counted: no guessed figure
    assert (
        "Capture the FBT figures on Rule figures (FY 2025-26)." in fringe_line(no_statement)["text"]
    )
