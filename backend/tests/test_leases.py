"""Existing novated leases (ADR-0037, issue #32): the service and API against a real temporary
SQLite database and the synthetic household. The household: Alex's salary (120,000.00 gross before
packaging, 91,000.00 take-home) has the fixture's invented lease, fortnightly, 423.08 split 192.31
and 230.77; Jordan's salary (85,000.00 gross, 66,000.00 take-home) has none.

Hand-checked (Jordan, a fortnight): 85,000.00 / 26 = 3,269.2307... so 3,269.23; 66,000.00 / 26 =
2,538.4615... so 2,538.46. With a 250.00 pre-tax and 150.00 post-tax split the balance (tax and
other) is 3,269.23 - 250.00 - 150.00 - 2,538.46 = 330.77.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.documents import registry as document_registry
from finance360.capabilities.library import registry as link_kinds
from finance360.capabilities.projection import obligations
from finance360.core.audit import AuditContext
from finance360.core.models.audit import AuditEvent
from finance360.core.models.obligation import Obligation, ObligationLease
from support import TestClient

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
        "name": "Jordan lease (Sample Lessor)",
        "income_stream_id": stream_id(client, "Jordan Sample"),
        "frequency": "fortnightly",
        "payment": "400.00",
        "pre_tax_portion": "250.00",
        "post_tax_portion": "150.00",
        "running_costs": "90.00",
        "residual": "15000.00",
        "taxable_value": "8000.00",
        "start_on": "2026-01-05",
        "end_on": "2029-01-04",
    }
    return base | changes


def errors_of(res: Any) -> dict[str, str]:
    assert res.status_code == 422, res.text
    return {e["field"]: e["message"] for e in res.json()["errors"]}


def test_the_fixture_gives_alex_one_existing_lease_on_the_salary(sample: TestClient) -> None:
    [lease] = sample.get("/api/leases").json()
    assert (lease["name"], lease["status"], lease["member_name"]) == (
        "Alex novated lease (Sample Lessor)",
        "existing",
        "Alex Sample",
    )
    assert lease["income_stream_id"] == stream_id(sample, "Alex Sample")
    assert (lease["payment"], lease["pre_tax_portion"], lease["post_tax_portion"]) == (
        "423.08",
        "192.31",
        "230.77",
    )
    assert (lease["running_costs"], lease["residual"], lease["taxable_value"]) == (
        "110.00",
        "21500.00",
        "9000.00",
    )
    assert lease["warnings"] == [] and lease["term"]["state"] == "in_force"
    assert lease["flow"] == {
        "gross": "4615.38",
        "pre_tax": "192.31",
        "tax_and_other": "692.30",
        "post_tax": "230.77",
        "take_home": "3500.00",
        "consistent": True,
    }
    assert sample.get(f"/api/leases/{lease['id']}").json() == lease
    assert sample.get("/api/leases", params={"income_stream_id": 99999}).json() == []


def test_create_edit_and_delete_are_each_audited_with_the_lease_as_stored(
    sample: TestClient,
) -> None:
    made = sample.post("/api/leases", json=payload(sample, notes="  Invented.  "))
    assert made.status_code == 201, made.text
    lease = made.json()
    assert (lease["notes"], lease["status"], lease["kind_key"]) == (
        "Invented.",
        "existing",
        "novated_lease",
    )
    assert lease["member_name"] == "Jordan Sample"
    assert lease["flow"]["tax_and_other"] == "330.77"

    edited = sample.put(
        f"/api/leases/{lease['id']}", json=payload(sample, notes="Invented.", residual="14999.99")
    )
    assert edited.status_code == 200 and edited.json()["residual"] == "14999.99"
    assert sample.delete(f"/api/leases/{lease['id']}").status_code == 204
    assert sample.get(f"/api/leases/{lease['id']}").status_code == 404

    trail = sample.get(
        "/api/audit", params={"entity_type": "obligation", "entity_id": lease["id"]}
    ).json()["items"]
    assert [(e["action"], e["summary"]) for e in trail] == [
        ("delete", "Deleted lease 'Jordan lease (Sample Lessor)' (400.00 a fortnight)"),
        ("update", "Edited lease 'Jordan lease (Sample Lessor)' (400.00 a fortnight)"),
        (
            "create",
            "Added lease 'Jordan lease (Sample Lessor)' (400.00 a fortnight) on "
            "Jordan salary (Sample Employer)",
        ),
    ]
    assert trail[1]["changes"] == [
        {"field": "Residual", "before": "AUD 15000.00", "after": "AUD 14999.99"}
    ]


def test_an_edit_that_changes_nothing_writes_no_audit_event(sample: TestClient) -> None:
    lease = sample.post("/api/leases", json=payload(sample)).json()
    assert sample.put(f"/api/leases/{lease['id']}", json=payload(sample)).status_code == 200
    trail = sample.get(
        "/api/audit", params={"entity_type": "obligation", "entity_id": lease["id"]}
    ).json()["items"]
    assert [e["action"] for e in trail] == ["create"]


def test_a_split_that_disagrees_warns_but_is_saved_exactly_as_entered(sample: TestClient) -> None:
    res = sample.post("/api/leases", json=payload(sample, post_tax_portion="140.00"))
    assert res.status_code == 201, res.text
    lease = res.json()
    assert (lease["payment"], lease["pre_tax_portion"], lease["post_tax_portion"]) == (
        "400.00",
        "250.00",
        "140.00",
    )
    [warning] = lease["warnings"]
    assert "10.00 less than the payment" in warning
    # the same warning on a later read: the figures were not adjusted
    assert sample.get(f"/api/leases/{lease['id']}").json()["warnings"] == [warning]


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"name": "  "}, "name", "name"),
        ({"income_stream_id": 99999}, "income_stream_id", "does not exist"),
        ({"frequency": "daily"}, "frequency", "weekly, fortnightly or monthly"),
        ({"payment": ""}, "payment", "Enter an amount"),
        ({"payment": "0"}, "payment", "above 0"),
        ({"payment": "12.345"}, "payment", ""),
        ({"pre_tax_portion": "-1.00"}, "pre_tax_portion", "0 or more"),
        ({"residual": "abc"}, "residual", ""),
        ({"start_on": None}, "start_on", "starts"),
        ({"end_on": "2026-01-05"}, "end_on", "after the start"),
    ],
)
def test_a_lease_that_cannot_be_read_is_rejected_with_the_field(
    sample: TestClient, changes: dict[str, Any], field: str, message: str
) -> None:
    errors = errors_of(sample.post("/api/leases", json=payload(sample, **changes)))
    assert field in errors and message.lower() in errors[field].lower()
    assert sample.get("/api/leases").json()[0]["name"].startswith("Alex")  # nothing was saved
    assert len(sample.get("/api/leases").json()) == 1


def test_an_unknown_lease_is_not_found(sample: TestClient) -> None:
    assert sample.get("/api/leases/99999").status_code == 404
    assert sample.put("/api/leases/99999", json=payload(sample)).status_code == 404
    assert sample.delete("/api/leases/99999").status_code == 404


def test_a_salary_with_a_lease_cannot_be_deleted_until_the_lease_is(sample: TestClient) -> None:
    alex = stream_id(sample, "Alex Sample")
    errors = errors_of(sample.delete(f"/api/income-streams/{alex}"))
    assert "lease" in errors["income_stream"]
    lease = sample.get("/api/leases").json()[0]
    assert sample.delete(f"/api/leases/{lease['id']}").status_code == 204
    for quote in sample.get("/api/lease-quotes").json():  # the fixture's quotes block it too
        assert sample.delete(f"/api/lease-quotes/{quote['id']}").status_code == 204
    assert sample.delete(f"/api/income-streams/{alex}").status_code == 204


def test_a_quote_is_never_listed_unless_asked_for(sample: TestClient) -> None:
    """The ``quote`` status is in the schema (#174 builds on it); nothing creates one yet, so one is
    written straight to the table here. Every read the household's figures use must skip it."""
    factory = factory_of(sample)
    with factory.begin() as s:
        jordan = stream_id(sample, "Jordan Sample")
        row = Obligation(
            name="Quote only", kind_key="novated_lease", status="quote", member_id=2,
            start_on=date(2027, 1, 1), end_on=date(2030, 1, 1),
        )  # fmt: skip
        row.lease = ObligationLease(
            income_stream_id=jordan, frequency="weekly",
            payment=_aud(30000), pre_tax_portion=_aud(20000), post_tax_portion=_aud(10000),
            residual=_aud(1000000),
        )  # fmt: skip
        s.add(row)
    assert [x["name"] for x in sample.get("/api/leases").json()] == [
        "Alex novated lease (Sample Lessor)"
    ]
    with factory() as s:
        assert [r.name for r in obligations.list_leases(s)] == [
            "Alex novated lease (Sample Lessor)"
        ]
        assert "Quote only" in [r.name for r in obligations.list_leases(s, include_quotes=True)]
        assert (
            obligations.lease_count_for_stream(s, jordan) == 1
        )  # still blocks the Salary's delete


def _aud(minor: int) -> Any:
    from finance360.core.money import Money

    return Money(minor, "AUD")


def test_the_lease_is_stored_in_integer_minor_units_with_its_currency(sample: TestClient) -> None:
    lease = sample.post("/api/leases", json=payload(sample, payment="400.05")).json()
    with factory_of(sample)() as s:
        terms = s.get(ObligationLease, lease["id"])
        assert terms is not None
        assert (terms.payment_minor, terms.payment_ccy) == (40005, "AUD")
        assert isinstance(terms.residual_minor, int) and terms.residual_minor == 1_500_000
        assert (terms.taxable_value_minor, terms.running_costs_minor) == (800_000, 9000)


def test_a_service_edit_keeps_the_status_and_follows_the_salary_to_its_member(
    sample: TestClient,
) -> None:
    lease = sample.get("/api/leases").json()[0]
    jordan = stream_id(sample, "Jordan Sample")
    moved = sample.put(
        f"/api/leases/{lease['id']}", json=payload(sample, income_stream_id=jordan)
    ).json()
    assert (moved["member_name"], moved["status"]) == ("Jordan Sample", "existing")
    with factory_of(sample)() as s:
        assert s.scalars(select(AuditEvent).where(AuditEvent.entity_type == "obligation")).first()


def test_the_lease_form_is_a_registered_fill_target_and_a_link_kind(sample: TestClient) -> None:
    """ADR-0037: a lease schedule or quote profile (#173) is then data, needing no code."""
    target = document_registry.get_target("projection.lease")
    assert target is not None and target.link_kind == "obligation"
    assert {f.key for f in target.fields} == {
        "frequency",
        "payment",
        "pre_tax_portion",
        "post_tax_portion",
        "running_costs",
        "residual",
        "taxable_value",
        "start_on",
        "end_on",
    }
    kind = link_kinds.get("obligation")
    assert kind is not None
    with factory_of(sample)() as s:
        lease_id = obligations.list_leases(s)[0].id
        assert kind.exists(s, lease_id) and not kind.exists(s, 99999)
        assert kind.describe(s, [lease_id])[lease_id].removed is False
        assert kind.describe(s, [99999])[99999].removed is True
        assert [i for i, _ in kind.candidates(s, "novated")] == [lease_id]
