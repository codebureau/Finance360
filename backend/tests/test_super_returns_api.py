"""The super returns view through the API: HTTP -> service -> real temporary SQLite, on the
synthetic household (ADR-0040). The calculations are unit-tested in ``test_super_returns``."""

from __future__ import annotations

from pathlib import Path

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
