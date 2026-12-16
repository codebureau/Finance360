"""Lease quotes (ADR-0037, issue #181) against a real temporary SQLite database holding the
synthetic household: Alex's Salary has the fixture's existing lease and two invented quotes
("Quote A", "Quote B") that differ in payment, split, residual and term.

The invariant: a quote reaches no household figure. ``test_a_quote_reaches_no_household_figure``
reads every figure a lease feeds (the Position's commitment note, the Income reconciliation with its
fringe benefits and modelled pay, the Tax estimate prefill and the projection's SG base) with the
quotes in place and again with them deleted, and requires the two to be equal.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker
from test_fringe_service import capture_fbt
from test_income_streams import live

from finance360.capabilities.projection import obligations
from finance360.core.audit import AuditContext
from support import TestClient

ALEX, JORDAN = 1, 2
YEAR = 2026
CTX = AuditContext("owner", "login:1", "api")


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    return started_household


def factory_of(client: TestClient) -> sessionmaker[Session]:
    return client.app.state.session_factory  # type: ignore[attr-defined, no-any-return]


def stream_id(client: TestClient, member: str) -> int:
    streams = client.get("/api/income-streams").json()
    return next(s["id"] for s in streams if s["owners"][0]["member_name"] == member)


def payload(client: TestClient, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "Quote C (Sample Lessor)",
        "income_stream_id": stream_id(client, "Jordan Sample"),
        "frequency": "fortnightly",
        "payment": "400.00",
        "pre_tax_portion": "250.00",
        "post_tax_portion": "150.00",
        "residual": "15000.00",
        "start_on": "2027-01-05",
        "end_on": "2030-01-04",
    }
    return base | changes


def test_the_fixture_gives_alex_two_quotes_that_differ(sample: TestClient) -> None:
    quotes = sample.get("/api/lease-quotes").json()
    assert [q["name"] for q in quotes] == ["Quote A (Sample Lessor)", "Quote B (Sample Financier)"]
    assert {q["status"] for q in quotes} == {"quote"}
    a, b = quotes
    assert (a["payment"], a["pre_tax_portion"], a["post_tax_portion"], a["residual"]) == (
        "380.00",
        "240.00",
        "140.00",
        "18000.00",
    )
    assert (b["payment"], b["pre_tax_portion"], b["post_tax_portion"], b["residual"]) == (
        "455.00",
        "155.00",
        "300.00",
        "26500.00",
    )
    assert (a["end_on"], b["end_on"]) == ("2031-01-31", "2030-01-31")
    assert a["flow"]["pre_tax"] == "240.00" and a["term"]["state"] == "not_started"
    assert [x["name"] for x in sample.get("/api/leases").json()] == [
        "Alex novated lease (Sample Lessor)"
    ]
    alex = stream_id(sample, "Alex Sample")
    only = sample.get("/api/lease-quotes", params={"income_stream_id": alex}).json()
    assert len(only) == 2
    assert sample.get("/api/lease-quotes", params={"income_stream_id": 99999}).json() == []


def test_create_edit_and_delete_a_quote_are_each_audited_as_an_obligation(
    sample: TestClient,
) -> None:
    made = sample.post("/api/lease-quotes", json=payload(sample))
    assert made.status_code == 201, made.text
    quote = made.json()
    assert (quote["status"], quote["member_name"]) == ("quote", "Jordan Sample")
    edited = sample.put(
        f"/api/lease-quotes/{quote['id']}", json=payload(sample, residual="14999.99")
    )
    assert edited.status_code == 200 and edited.json()["status"] == "quote"
    assert sample.delete(f"/api/lease-quotes/{quote['id']}").status_code == 204

    trail = sample.get(
        "/api/audit", params={"entity_type": "obligation", "entity_id": quote["id"]}
    ).json()["items"]
    assert [(e["action"], e["summary"]) for e in trail] == [
        ("delete", "Deleted lease quote 'Quote C (Sample Lessor)' (400.00 a fortnight)"),
        ("update", "Edited lease quote 'Quote C (Sample Lessor)' (400.00 a fortnight)"),
        (
            "create",
            "Added lease quote 'Quote C (Sample Lessor)' (400.00 a fortnight) on "
            "Jordan salary (Sample Employer)",
        ),
    ]
    assert trail[1]["changes"] == [
        {"field": "Residual", "before": "AUD 15000.00", "after": "AUD 14999.99"}
    ]


def test_a_split_that_disagrees_warns_on_a_quote_as_on_a_lease(sample: TestClient) -> None:
    res = sample.post("/api/lease-quotes", json=payload(sample, post_tax_portion="140.00"))
    assert res.status_code == 201, res.text
    assert res.json()["warnings"] and res.json()["post_tax_portion"] == "140.00"


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": " "}, "name"),
        ({"payment": "abc"}, "payment"),
        ({"income_stream_id": 99999}, "income_stream_id"),
    ],
)
def test_a_quote_that_cannot_be_read_is_rejected_with_the_field(
    sample: TestClient, changes: dict[str, Any], field: str
) -> None:
    res = sample.post("/api/lease-quotes", json=payload(sample, **changes))
    assert res.status_code == 422
    assert field in {e["field"] for e in res.json()["errors"]}


def test_a_quote_and_a_lease_are_not_found_through_each_others_routes(sample: TestClient) -> None:
    quote = sample.get("/api/lease-quotes").json()[0]
    existing = sample.get("/api/leases").json()[0]
    assert sample.get(f"/api/leases/{quote['id']}").status_code == 404
    assert sample.put(f"/api/leases/{quote['id']}", json=payload(sample)).status_code == 404
    assert sample.delete(f"/api/leases/{quote['id']}").status_code == 404
    assert (
        sample.put(f"/api/lease-quotes/{existing['id']}", json=payload(sample)).status_code == 404
    )
    assert sample.delete(f"/api/lease-quotes/{existing['id']}").status_code == 404
    assert sample.get("/api/leases").json()[0] == existing  # untouched


def test_a_salary_with_a_quote_cannot_be_deleted_until_it_is(sample: TestClient) -> None:
    jordan = stream_id(sample, "Jordan Sample")
    quote = sample.post("/api/lease-quotes", json=payload(sample)).json()
    assert sample.delete(f"/api/income-streams/{jordan}").status_code == 422
    assert sample.delete(f"/api/lease-quotes/{quote['id']}").status_code == 204
    assert sample.delete(f"/api/income-streams/{jordan}").status_code == 204


def test_the_service_keeps_the_status_and_lists_quotes_apart(sample: TestClient) -> None:
    with factory_of(sample).begin() as s:
        names = [r.name for r in obligations.list_quotes(s)]
        assert names == ["Quote A (Sample Lessor)", "Quote B (Sample Financier)"]
        assert [r.name for r in obligations.list_leases(s)] == [
            "Alex novated lease (Sample Lessor)"
        ]
        assert len(obligations.list_leases(s, include_quotes=True)) == 3
        assert obligations.lease_count_for_stream(s, stream_id(sample, "Alex Sample")) == 3


# --- the leakage invariant -----------------------------------------------------------------


def without_alex_statement(client: TestClient) -> int:
    records = client.get("/api/tax/records", params={"financial_year": YEAR}).json()
    statement = next(
        r["id"]
        for r in records
        if r["record_type"] == "income_statement" and r["member_id"] == ALEX
    )
    res = client.post(
        "/api/tax/whatifs",
        json={
            "name": "No statement",
            "financial_year": YEAR,
            "overrides": [{"op": "exclude_record", "record_id": statement}],
        },
    )
    assert res.status_code == 201, res.text
    return int(res.json()["id"])


def household_figures(client: TestClient, whatif_id: int) -> dict[str, Any]:
    """Every figure a lease feeds, as the routes return them."""
    estimate = client.post(
        "/api/tax/estimates/preview",
        json={
            "dependants": 0,
            "member_ids": [ALEX, JORDAN],
            "financial_year": YEAR,
            "whatif_id": whatif_id,
        },
    )
    assert estimate.status_code == 200, estimate.text
    figures: dict[str, Any] = {
        "position_commitment_source": client.get("/api/leases").json(),
        "tax_estimate_prefill": estimate.json(),
        "projection": live(client),
    }
    for year in (YEAR, YEAR + 1):  # the reconciliation carries the fringe benefits and modelled pay
        res = client.get("/api/tax/income-reconciliation", params={"financial_year": year})
        assert res.status_code == 200, res.text
        figures[f"reconciliation_{year}"] = res.json()
    return figures


def test_a_quote_reaches_no_household_figure(sample: TestClient) -> None:
    capture_fbt(sample, YEAR)  # so the lease-derived fringe benefit is worked out, not skipped
    whatif_id = without_alex_statement(sample)  # so the prefill (not the statement) is the figure
    with_quotes = household_figures(sample, whatif_id)
    assert len(sample.get("/api/lease-quotes").json()) == 2
    for quote in sample.get("/api/lease-quotes").json():
        assert sample.delete(f"/api/lease-quotes/{quote['id']}").status_code == 204
    without = household_figures(sample, whatif_id)
    changed = [name for name, figure in with_quotes.items() if figure != without[name]]
    assert changed == [], f"a quote changed: {changed}"
    # the figures above are the existing lease's, so the comparison is not of empty things
    assert without["position_commitment_source"][0]["residual"] == "21500.00"
    assert without["reconciliation_2027"]["fringe"]


# --- accepting a quote (#185) --------------------------------------------------------------


def accept(client: TestClient, quote_id: int) -> Any:
    return client.post(f"/api/lease-quotes/{quote_id}/accept")


def quote_named(client: TestClient, name: str) -> dict[str, Any]:
    return next(q for q in client.get("/api/lease-quotes").json() if q["name"].startswith(name))


def test_accepting_a_quote_changes_only_its_status_and_is_audited(sample: TestClient) -> None:
    quote = quote_named(sample, "Quote A")
    current = sample.get("/api/leases").json()[0]
    res = accept(sample, quote["id"])
    assert res.status_code == 200, res.text
    accepted = res.json()["lease"]
    assert accepted | {"status": "quote"} == quote  # nothing but the status changed
    assert accepted["status"] == "existing"
    assert quote["id"] not in [q["id"] for q in sample.get("/api/lease-quotes").json()]
    leases = sample.get("/api/leases").json()
    assert [x["id"] for x in leases] == [current["id"], quote["id"]]
    assert leases[0] == current  # the current Lease is not ended or edited

    trail = sample.get(
        "/api/audit", params={"entity_type": "obligation", "entity_id": quote["id"]}
    ).json()["items"]
    assert trail[0]["action"] == "update"
    assert trail[0]["summary"] == "Accepted lease quote 'Quote A (Sample Lessor)' as a lease"
    assert trail[0]["changes"] == [{"field": "Status", "before": "quote", "after": "existing"}]


def test_accepting_warns_of_an_overlap_with_the_current_lease_and_still_accepts(
    sample: TestClient,
) -> None:
    quote = quote_named(sample, "Quote A")
    current = sample.get("/api/leases").json()[0]
    assert current["end_on"] >= quote["start_on"]  # the fixture's lease runs into the quote
    preview = sample.get(f"/api/lease-quotes/{quote['id']}/acceptance")
    assert preview.status_code == 200
    assert [(w["kind"], w["lease_id"]) for w in preview.json()["warnings"]] == [
        ("overlap", current["id"])
    ]
    assert quote["id"] in [
        q["id"] for q in sample.get("/api/lease-quotes").json()
    ]  # a preview writes nothing
    res = accept(sample, quote["id"])
    assert res.status_code == 200
    assert res.json()["warnings"] == preview.json()["warnings"]


def test_a_quote_on_another_salary_or_after_the_lease_ends_does_not_warn(
    sample: TestClient,
) -> None:
    other = sample.post("/api/lease-quotes", json=payload(sample)).json()  # Jordan has no lease
    assert accept(sample, other["id"]).json()["warnings"] == []


@pytest.mark.parametrize("method", ["post", "get"])
def test_an_unknown_id_and_an_existing_lease_are_not_found_to_accept(
    sample: TestClient, method: str
) -> None:
    existing = sample.get("/api/leases").json()[0]
    for target in (99999, existing["id"]):
        suffix = "accept" if method == "post" else "acceptance"
        res = getattr(sample, method)(f"/api/lease-quotes/{target}/{suffix}")
        assert res.status_code == 404
    assert sample.get("/api/leases").json()[0] == existing


def alex_prefill(figures: dict[str, Any], label_key: str) -> dict[str, Any]:
    rows = figures["tax_estimate_prefill"]["prefill"]
    return next(p for p in rows if p["member_id"] == ALEX and p["label_key"] == label_key)


def test_after_acceptance_the_residual_is_beside_the_position_and_the_prefill_includes_it(
    sample: TestClient,
) -> None:
    capture_fbt(sample, YEAR)
    whatif_id = without_alex_statement(sample)
    # a quote in force for the whole of FY 2025-26: 100.00 pre-tax and 50.00 post-tax a fortnight
    made = sample.post(
        "/api/lease-quotes",
        json=payload(
            sample,
            name="Quote D (Sample Lessor)",
            income_stream_id=stream_id(sample, "Alex Sample"),
            payment="150.00",
            pre_tax_portion="100.00",
            post_tax_portion="50.00",
            residual="9000.00",
            start_on="2025-07-01",
            end_on="2027-12-31",
        ),
    )
    assert made.status_code == 201, made.text
    quote_id = made.json()["id"]
    before = household_figures(sample, whatif_id)  # the quote is not accepted: it counts nowhere
    assert [x["residual"] for x in before["position_commitment_source"]] == ["21500.00"]
    assert alex_prefill(before, "salary")["value"]["amount"] == "114999.94"
    assert alex_prefill(before, "novated_lease_post_tax")["value"]["amount"] == "6000.02"

    assert accept(sample, quote_id).status_code == 200
    after = household_figures(sample, whatif_id)
    # the Position's commitment note sums the residuals the route lists: 21,500.00 and 9,000.00
    assert [x["residual"] for x in after["position_commitment_source"]] == ["21500.00", "9000.00"]
    # 120,000.00 less both leases' pre-tax pay: 5,000.06 and 100.00 x 26 = 2,600.00
    salary = alex_prefill(after, "salary")
    assert salary["value"]["amount"] == "112399.94"
    assert "Quote D (Sample Lessor)" in salary["text"]
    # 6,000.02 and 50.00 x 26 = 1,300.00 of post-tax lease cost
    assert alex_prefill(after, "novated_lease_post_tax")["value"]["amount"] == "7300.02"
