"""The SG base end to end (ADR-0037 section 5, issue #172): the Salary setting through the API and
service, the live projection on the synthetic household, and saved runs. Real temporary SQLite.

The household: Alex's salary (120,000.00 gross) has the fixture's invented fortnightly lease, 192.31
pre-tax a period (26 x 192.31 = 5,000.06 a full year), from 2024-11-25 to 2028-11-24. Jordan has
no lease. Projection year 0 is FY 2026-27, SG 12%, contributions tax 15%.

* after packaging, year 0: (12,000,000 - 500,006) x 0.102 = 1,172,999 (Alex); 867,000 (Jordan).
* before packaging, year 0: 12,000,000 x 0.102 = 1,224,000 (Alex).
* the lease ends 2028-11-24, so FY 2029-30 (year 3) has no packaging: Alex 1,224,000 again.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker
from test_income_streams import AS_AT, credited, live, scenario_id, streams_of

from finance360.core.models.obligation import Obligation
from support import TestClient

JORDAN_SUPER = 867_000


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    return started_household


def factory_of(client: TestClient) -> sessionmaker[Session]:
    return client.app.state.session_factory  # type: ignore[attr-defined, no-any-return]


def alex(client: TestClient) -> dict[str, Any]:
    return streams_of(client)["Alex Sample"]


def put_base(client: TestClient, sg_base: str) -> Any:
    stream = alex(client)
    body = {
        k: stream[k]
        for k in (
            "name",
            "type_key",
            "ownership",
            "gross_annual",
            "take_home_annual",
            "start_on",
            "start_event",
            "end_on",
            "end_event",
            "credit_category",
            "notes",
        )
    } | {"owners": [{"member_id": stream["owners"][0]["member_id"]}], "sg_base": sg_base}
    return client.put(f"/api/income-streams/{stream['id']}", json=body)


def super_of(client: TestClient, year: int = 0) -> int:
    return credited(live(client)["rows"][year], "superannuation")


def test_the_default_is_after_packaging_and_it_lowers_the_year_it_is_in_force(
    sample: TestClient,
) -> None:
    assert alex(sample)["sg_base"] == "after_packaging"
    assert super_of(sample, 0) == 1_172_999 + JORDAN_SUPER


def test_before_packaging_pays_super_on_full_pay_and_the_edit_is_audited(
    sample: TestClient,
) -> None:
    res = put_base(sample, "before_packaging")
    assert res.status_code == 200 and res.json()["sg_base"] == "before_packaging"
    assert super_of(sample, 0) == 1_224_000 + JORDAN_SUPER
    trail = sample.get(
        "/api/audit", params={"entity_type": "income_stream", "entity_id": alex(sample)["id"]}
    ).json()["items"]
    assert trail[0]["action"] == "update"
    assert trail[0]["changes"] == [
        {"field": "Sg base", "before": "after_packaging", "after": "before_packaging"}
    ]


def test_an_unknown_base_is_refused_with_a_field_error_and_nothing_changes(
    sample: TestClient,
) -> None:
    res = put_base(sample, "sometimes")
    assert res.status_code == 422
    assert [e["field"] for e in res.json()["errors"]] == ["sg_base"]
    assert alex(sample)["sg_base"] == "after_packaging"


def test_the_base_rises_back_by_itself_in_the_first_year_after_the_lease_ends(
    sample: TestClient,
) -> None:
    rows = live(sample)["rows"]
    after = [credited(r, "superannuation") for r in rows[:5]]
    # Years 0 to 2 (FY 2026-27 to 2028-29) carry packaging; the lease ends 2028-11-24, so year 2
    # is partly packaged and year 3 (FY 2029-30) is not.
    assert after[0] == 1_172_999 + JORDAN_SUPER
    assert after[1] == after[0]
    assert after[0] < after[2] < 1_224_000 + JORDAN_SUPER
    assert after[3] == after[4] == 1_224_000 + JORDAN_SUPER


def test_a_quote_never_feeds_the_base(sample: TestClient) -> None:
    with factory_of(sample).begin() as session:
        session.execute(update(Obligation).values(status="quote"))
    assert super_of(sample, 0) == 1_224_000 + JORDAN_SUPER


def test_the_run_states_the_base_and_leases_it_used(sample: TestClient) -> None:
    streams = {s["name"]: s for s in live(sample)["income"]["streams"]}
    used = streams["Alex salary (Sample Employer)"]
    assert used["sg_base"] == "after_packaging"
    assert [(x["name"], x["pre_tax_portion"], x["frequency"]) for x in used["leases"]] == [
        ("Alex novated lease (Sample Lessor)", "192.31", "fortnightly")
    ]
    assert streams["Jordan salary (Sample Employer)"]["leases"] == []


def test_a_saved_run_keeps_the_base_it_used_and_reproduces(sample: TestClient) -> None:
    saved = sample.post(
        "/api/projection/runs", json={"scenario_id": scenario_id(sample), "as_at": AS_AT}
    )
    assert saved.status_code == 201, saved.text
    run_id = saved.json()["id"]
    before = sample.get(f"/api/projection/runs/{run_id}").json()
    assert credited(before["rows"][0], "superannuation") == 1_172_999 + JORDAN_SUPER

    put_base(sample, "before_packaging")  # the live projection moves...
    assert super_of(sample, 0) == 1_224_000 + JORDAN_SUPER
    assert sample.get(f"/api/projection/runs/{run_id}").json() == before  # ...the saved run not
