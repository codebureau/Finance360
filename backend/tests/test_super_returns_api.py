"""The super returns view through the API: HTTP -> service -> real temporary SQLite, on the
synthetic household (ADR-0040). The calculations are unit-tested in ``test_super_returns``."""

from __future__ import annotations

from pathlib import Path

from finance360.capabilities.position import super_returns as own
from finance360.config import Settings
from finance360.main import create_app
from support import TestClient


def _account_id(client: TestClient, name: str) -> int:
    rows = client.get("/api/accounts").json()
    return next(int(a["id"]) for a in rows if a["name"] == name)


def test_the_sample_super_fund_has_an_own_return_for_each_year_and_the_plan_return(
    started_household: TestClient,
) -> None:
    account = _account_id(started_household, "Sample Super Fund")
    res = started_household.get(f"/api/accounts/{account}/super-returns")
    assert res.status_code == 200
    body = res.json()

    assert body["account_name"] == "Sample Super Fund"
    assert [y["financial_year"] for y in body["years"]] == [2026, 2025]
    latest = body["years"][0]
    assert latest["inputs"] == {
        "opening": "189979.16",
        "contributions_in": "17400.00",
        "withdrawals": "3407.50",
        "investment_returns": "7528.34",
    }
    # 7,528.34 / (189,979.16 + (17,400.00 - 3,407.50) / 2) = 3.82197...%, one rounding.
    assert latest["own_return"] == {"ppm": 38220, "percent": "3.822", "reason": None}
    assert body["years"][1]["own_return"]["ppm"] == 85848

    plan = body["plan_return"]
    assert plan["status"] == "ok"
    assert plan["scenario_name"] == "Likely"
    assert plan["basis"] == "asset_class"
    assert plan["as_at"] == "2026-06-30"
    assert plan["rate"]["ppm"] == 72673  # the Likely return of its mix, rounded once
    assert plan["classes"], "the asset classes it was blended from are listed"
    shares = sum(c["weight_ppm"] for c in plan["classes"]) + plan["fallback_weight_ppm"]
    assert abs(shares - 1_000_000) <= len(plan["classes"]) + len(plan["fallback"]) + 1


def test_the_sample_super_fund_has_an_option_mix_return_within_tolerance_and_one_beyond_it(
    started_household: TestClient,
) -> None:
    account = _account_id(started_household, "Sample Super Fund")
    body = started_household.get(f"/api/accounts/{account}/super-returns").json()
    latest, earlier = body["years"]

    # FY2026: 4.1% on 68,250.00, 3.6% on 90,000.00, 4.6% on 53,250.01: 4.0131%, one rounding.
    assert latest["option_mix_return"] == {
        "ppm": 40131,
        "percent": "4.0131",
        "reason": None,
        "missing": [],
    }
    assert [
        (o["name"], o["value"], o["published_return"]["percent"]) for o in latest["options"]
    ] == [
        ("Growth", "68250.00", "4.1"),
        ("Balanced", "90000.00", "3.6"),
        ("High Growth", "53250.01", "4.6"),
    ]
    assert [o["weight_ppm"] for o in latest["options"]] == [322695, 425532, 251773]
    # Own 3.822% less 4.0131% is -0.1911 points: inside the one-point tolerance, so not flagged.
    assert latest["gap"]["ppm"] == -1911
    assert latest["gap"]["percent"] == "-0.1911"
    assert latest["gap"]["flagged"] is False
    assert latest["gap"]["tolerance_ppm"] == 10000

    # FY2025: Own 8.5848% against 6.8651%: 1.7197 points, beyond it, with the usual causes.
    assert earlier["option_mix_return"]["ppm"] == 68651
    assert earlier["gap"]["ppm"] == 17197
    assert earlier["gap"]["flagged"] is True
    assert earlier["gap"]["causes"] == list(own.GAP_CAUSES)


def test_an_option_with_no_published_return_makes_the_year_incomplete_and_names_it(
    started_household: TestClient,
) -> None:
    account = _account_id(started_household, "Dormant super fund (Sample Super)")
    body = started_household.get(f"/api/accounts/{account}/super-returns").json()
    year = body["years"][0]
    # That statement lists no options at all, so there is no option mix, not an incomplete one.
    assert year["option_mix_return"]["reason"] == "no_options"
    assert year["gap"] == {
        "ppm": None,
        "percent": None,
        "flagged": False,
        "tolerance_ppm": 10000,
        "causes": list(own.GAP_CAUSES),
    }

    statements = started_household.get(f"/api/accounts/{account}/super-statements").json()
    corrected = {
        **statements[0],
        "closing": "1000.00",
        "withdrawals": "71950.00",
        "options": [
            {"name": "Growth", "value": "600.00", "published_return": "5"},
            {"name": "Cash", "value": "400.00"},
            {"name": "Empty", "value": "0.00"},
        ],
        "ticked_checks": [],
    }
    res = started_household.put(f"/api/super-statements/{statements[0]['id']}", json=corrected)
    assert res.status_code == 200, res.text
    mix = started_household.get(f"/api/accounts/{account}/super-returns").json()["years"][0][
        "option_mix_return"
    ]
    assert mix == {"ppm": None, "percent": None, "reason": "incomplete", "missing": ["Cash"]}


def test_an_account_that_is_not_super_is_refused_and_an_unknown_one_is_404(
    started_household: TestClient,
) -> None:
    cash = _account_id(started_household, "Everyday account (Sample Bank)")
    refused = started_household.get(f"/api/accounts/{cash}/super-returns")
    assert refused.status_code == 422
    assert refused.json()["errors"][0]["field"] == "account_id"
    assert started_household.get("/api/accounts/999999/super-returns").status_code == 404


def test_the_view_needs_a_signed_in_owner(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", port=8000, git_sha="dev", static_dir=None)
    with TestClient(create_app(settings)) as anonymous:
        assert anonymous.get("/api/accounts/1/super-returns").status_code == 401
