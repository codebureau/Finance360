"""Asset-class returns feed the projection (ADR-0030 section 10), end to end on the synthetic
household: a real database, the real look-through and the real saved run. Integration tests; the
blend's arithmetic is unit-tested in ``test_projection_returns.py``."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from unittest import mock

from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.lookthrough import mix as lookthrough_mix
from finance360.core.models.projection_run import ProjectionRun
from support import TestClient

AS_AT = "2026-10-25"


def factory_of(client: TestClient) -> sessionmaker[Session]:
    return client.app.state.session_factory  # type: ignore[attr-defined, no-any-return]


def scenario_id(client: TestClient, name: str = "Likely") -> int:
    return next(s["id"] for s in client.get("/api/scenarios").json() if s["name"] == name)


def project(client: TestClient, name: str = "Likely") -> dict[str, Any]:
    res = client.get(
        f"/api/projection/scenarios/{scenario_id(client, name)}", params={"as_at": AS_AT}
    )
    assert res.status_code == 200, res.text
    return res.json()


def set_basis(client: TestClient, value: str) -> None:
    res = client.put(
        "/api/assumptions",
        json={
            "changes": [
                {"key": "return_basis", "scope_type": "household", "scope_ref": "", "value": value}
            ]
        },
    )
    assert res.status_code == 200, res.text


def line_of(out: dict[str, Any], member: int, category: str) -> dict[str, Any]:
    return next(
        x
        for x in out["returns"]["lines"]
        if (x["member_id"], x["category_key"]) == (member, category)
    )


def test_the_household_projects_on_asset_class_returns_and_the_category_basis_differs(
    started_household: TestClient,
) -> None:
    by_class = project(started_household)
    assert (by_class["returns"]["basis"], by_class["returns"]["basis_layer"]) == (
        "asset_class",
        "household",
    )
    set_basis(started_household, "category")
    by_category = project(started_household)
    assert (by_category["returns"]["basis"], by_category["returns"]["basis_layer"]) == (
        "category",
        "household",
    )
    # On the Category basis no line has a mix to show, and each has one return all the way.
    assert all(not x["detailed"] and len(x["spans"]) == 1 for x in by_category["returns"]["lines"])
    # The super lines blend asset-class returns, so the balances differ from one Category return.
    assert by_class["rows"] != by_category["rows"]
    assert by_class["rows"][0]["opening"] == by_category["rows"][0]["opening"]  # same start
    # Unstated, the basis is the Category's (the default).
    started_household.put(
        "/api/assumptions",
        json={
            "changes": [
                {"key": "return_basis", "scope_type": "household", "scope_ref": "", "value": None}
            ]
        },
    ).raise_for_status()
    assert project(started_household)["returns"]["basis_layer"] == "default"


def test_a_lines_parts_and_fallback_add_up_to_its_money_and_say_why_money_fell_back(
    started_household: TestClient,
) -> None:
    out = project(started_household)
    for line in out["returns"]["lines"]:
        if not line["detailed"]:
            continue
        parts = [Decimal(c["amount"]) for c in line["classes"]]
        fallback = [Decimal(f["amount"]) for f in line["fallback"]]
        assert sum(parts) + sum(fallback) == Decimal(line["start"]), line["category_key"]
    super_line = line_of(out, 1, "superannuation")
    reasons = {f["reason"] for f in super_line["fallback"]}
    # A fund with no profile, the part of an Account no part of the profile covers, and an asset
    # class with no stated return (infrastructure, alternatives) all take the Category return.
    assert {"no_profile", "unallocated", "no_return"} <= reasons
    assert all(f["reason_text"] for f in super_line["fallback"])
    # An Account with no look-through at all is Not analysed, in full, at the Category return.
    cash = line_of(out, 1, "cash")
    assert {f["reason"] for f in cash["fallback"]} == {"not_analysed"}
    assert cash["classes"] == [] and cash["spans"] == [
        {"from_year": 0, "until_year": 55, "rate": cash["category_rate"]}
    ]


def test_a_lifecycle_option_changes_its_return_when_the_glide_path_moves_band(
    started_household: TestClient,
) -> None:
    out = project(started_household)
    jordan = line_of(out, 2, "superannuation")
    assert len(jordan["spans"]) > 1
    rates = [Decimal(s["rate"]) for s in jordan["spans"]]
    assert rates == sorted(rates, reverse=True)  # de-risking: each band earns less
    # Each band change is the start of a new span, and the span years are contiguous.
    starts = {s["from_year"] for s in jordan["spans"]}
    assert {b["year"] for b in jordan["band_changes"]} == starts - {0}
    assert [s["from_year"] for s in jordan["spans"][1:]] == [
        s["until_year"] for s in jordan["spans"][:-1]
    ]
    assert jordan["spans"][0]["from_year"] == 0
    assert jordan["spans"][-1]["until_year"] == len(out["rows"])


def test_a_saved_run_keeps_its_spans_and_reproduces_without_reading_a_profile(
    started_household: TestClient,
) -> None:
    live = project(started_household)
    saved = started_household.post(
        "/api/projection/runs", json={"scenario_id": scenario_id(started_household), "as_at": AS_AT}
    )
    assert saved.status_code == 201, saved.text
    run_id = saved.json()["id"]
    with factory_of(started_household)() as session:
        row = session.get(ProjectionRun, run_id)
        assert row is not None
        stored = json.loads(row.input_json)
    # The spans are in the saved input itself: no return_rate, and a varying line has several.
    assert all("return_rate" not in x and x["returns"] for x in stored["lines"])
    assert any(len(x["returns"]) > 1 for x in stored["lines"])

    # Change the basis, and refuse every read of a profile: the saved run still opens as it was.
    set_basis(started_household, "category")
    with mock.patch.object(
        lookthrough_mix, "projection_mix", side_effect=AssertionError("read a profile")
    ):
        opened = started_household.get(f"/api/projection/runs/{run_id}")
        assert opened.status_code == 200, opened.text
    assert opened.json()["returns"] == live["returns"]
    assert opened.json()["rows"] == live["rows"]
