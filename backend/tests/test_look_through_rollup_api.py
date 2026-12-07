"""The Household look-through roll-up through the real app on the synthetic household (integration).

The joint investment account holds, on 2026-09-30, the Broad Market ETF (33 units), the Mining share
(151), the Diversified Fund (2,000, a fund of funds) and cash: 9,951.01 in all, an odd cent, held
50/50 by Alex and Jordan, so the Member split has a cent to place. Alex's sole Super account is
analysed too (from its Super statement); everything else is Not analysed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from finance360.capabilities.imports import commit, service
from finance360.core.audit import AuditContext
from finance360.core.models.account import Account
from support import TestClient

CTX = AuditContext("owner", "owner", "api")
REPO = Path(__file__).resolve().parents[2]
IMPORTS = REPO / "fixtures" / "sample_household" / "imports"
JOINT = "Joint investment account (Sample Brokerage)"
SUPER = "Sample Super Fund"
ON = "2026-09-30"


@pytest.fixture
def client(started_household: TestClient) -> TestClient:
    return started_household


def _commit_joint_history(c: TestClient) -> None:
    """Commit the fixture's trades and cash for the joint Account, as the review steps do."""
    with c.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        joint = s.scalars(select(Account).where(Account.name == JOINT)).one()
        for name in (
            "investment_transactions_accSAMPLE-PI-0002_03-Aug-2026_30-Sep-2026.csv",
            "cash_transactions_accSAMPLE-PI-0002_01-Jul-2026_30-Sep-2026.csv",
        ):
            staged = service.stage(s, CTX, (IMPORTS / name).read_bytes(), name, joint.id)
            commit.commit(s, CTX, staged.import_.id)


def _commit_short_cash(c: TestClient) -> None:
    """The short cash file the fixture commits at first run (not loaded by this started app)."""
    with c.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        joint_id = s.scalars(select(Account.id).where(Account.name == JOINT)).one()
        name = "cash_transactions_accSAMPLE-PI-0002_02-Jul-2026_02-Jul-2026.csv"
        staged = service.stage(s, CTX, (IMPORTS / name).read_bytes(), name, joint_id)
        commit.commit(s, CTX, staged.import_.id)


@pytest.fixture
def rolled(client: TestClient) -> dict[str, Any]:
    _commit_joint_history(client)
    res = client.get("/api/look-through", params={"on": ON})
    assert res.status_code == 200, res.text
    return res.json()


def _minor(figure: dict[str, Any]) -> int:
    return figure["amount_minor"]


def test_golden_the_joint_account_is_split_between_its_members_and_the_levels_match_the_position(
    client: TestClient, rolled: dict[str, Any]
) -> None:
    """The route wiring and the fixture's facts. The apportioning and the "every level adds up"
    arithmetic are test_lookthrough_rollup_pure.py (the goldens and the two properties)."""
    joint = next(a for a in rolled["accounts"] if a["name"] == JOINT)
    assert (joint["ownership"], _minor(joint["figures"]["total"])) == ("joint", 995101)
    alex, jordan = rolled["members"][0], rolled["members"][1]
    assert (alex["name"], jordan["name"]) == ("Alex Sample", "Jordan Sample")
    # Each Member's own lifecycle Super Account is analysed from its statement (#6)
    lifecycle = {
        who: _minor(
            next(a for a in rolled["accounts"] if a["name"] == f"Sample Lifecycle Super ({who})")[
                "figures"
            ]["total"]
        )
        for who in ("Alex", "Jordan")
    }
    assert lifecycle == {"Alex": 3_000_000, "Jordan": 2_200_000}
    # Jordan has half of 9,951.01 (the odd cent to Alex, the first owner, as the Position
    # allocates it) and the lifecycle Account
    assert _minor(jordan["figures"]["analysed"]) == 497550 + lifecycle["Jordan"]
    # Alex has the other 4,975.51, the lifecycle Account and the Super Account, which is analysed
    # from its statement
    super_ = next(a for a in rolled["accounts"] if a["name"] == SUPER)
    assert _minor(alex["figures"]["analysed"]) == (
        497551 + lifecycle["Alex"] + _minor(super_["figures"]["total"])
    )
    # the roll-up is built on the Position's own figures
    position = client.get("/api/position", params={"on": ON}).json()
    assert rolled["position_net"]["amount"] == position["net"]["household"]
    assert _minor(rolled["household"]["total"]) == _minor(rolled["position_net"])
    shares = {m["member_id"]: m["total"] for m in position["net"]["members"]}
    for m in rolled["members"]:
        assert m["figures"]["total"]["amount"] == shares[m["member_id"]]


def test_accounts_with_no_look_through_are_listed_as_not_analysed_with_their_values(
    rolled: dict[str, Any],
) -> None:
    listed = {n["name"]: n for n in rolled["not_analysed"]}
    assert listed["Family Home"]["value"] is not None
    # Its kind has no look-through, which the screen says once per Category.
    assert listed["Family Home"]["reason"] is None
    assert _minor(listed["Sample Home Loan"]["value"]) < 0  # a loan counts negative, as in Position
    assert JOINT not in listed and SUPER not in listed


def test_the_default_date_is_where_the_imports_reach_and_a_dimension_can_be_chosen(
    client: TestClient,
) -> None:
    _commit_joint_history(client)
    default = client.get("/api/look-through").json()
    assert default["as_at"] == ON and default["dimension_key"] == "asset_class"
    region = client.get("/api/look-through", params={"dimension": "region"}).json()
    assert region["dimension_key"] == "region" and region["dimension_name"] == "Region"
    # a fund-of-funds resolves through its underlying funds: the joint Account has Australia
    joint = next(a for a in region["accounts"] if a["name"] == JOINT)
    assert any(x["key"] == "australia" for x in joint["figures"]["lines"])
    assert region["position_net"] == default["position_net"]


def test_an_unknown_dimension_is_a_validation_error(client: TestClient) -> None:
    res = client.get("/api/look-through", params={"dimension": "galaxies"})
    assert res.status_code == 422 and res.json()["errors"][0]["field"] == "dimension"


def test_with_no_holdings_history_the_joint_account_is_not_analysed_and_the_total_still_holds(
    client: TestClient,
) -> None:
    _commit_short_cash(client)
    res = client.get("/api/look-through", params={"on": ON}).json()
    joint = next(n for n in res["not_analysed"] if n["name"] == JOINT)
    assert "no committed Import" in joint["reason"]
    # the trade Stream is missing, the cash Stream stale, in that order, each with where to fix it
    # and the Valuation the Position uses instead
    assert [(i["stream"], i["kind"], i["link"]) for i in joint["issues"]] == [
        ("trade", "missing", "/imports"),
        ("cash", "stale", "/imports"),
    ]
    assert "Coverage ends 2026-07-02" in joint["issues"][1]["message"]
    assert joint["valuation_as_at"] == "2026-07-02"
    assert _minor(joint["value"]) == 0  # opened empty: its one Valuation is 0.00
    assert _minor(res["household"]["total"]) == _minor(res["position_net"])


def test_the_short_cash_file_then_the_full_history_leave_the_joint_figures_unchanged(
    client: TestClient,
) -> None:
    _commit_short_cash(client)
    _commit_joint_history(client)
    res = client.get("/api/look-through", params={"on": ON}).json()
    assert all(n["name"] != JOINT for n in res["not_analysed"])
    joint = next(a for a in res["accounts"] if a["name"] == JOINT)
    assert _minor(joint["figures"]["total"]) == 995101  # 9,951.01: the deposit is counted once
