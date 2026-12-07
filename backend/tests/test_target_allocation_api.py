"""The target allocation, threshold and gap routes through the real app on the synthetic household
(API): shape, the 100% rejection and that the gap is actual minus target, exactly. The arithmetic is
test_lookthrough_gap_pure.py."""

from __future__ import annotations

from typing import Any

import pytest

from support import TestClient


@pytest.fixture
def client(started_household: TestClient) -> TestClient:
    return started_household


def _put(c: TestClient, weights: dict[str, str]) -> Any:
    body = {"weights": [{"label_key": k, "percent": v} for k, v in weights.items()]}
    return c.put("/api/target-allocation", json=body)


def test_the_fixture_target_and_the_default_threshold_are_read(client: TestClient) -> None:
    got = client.get("/api/target-allocation").json()
    assert got["dimension_key"] == "asset_class"
    assert got["threshold"] == {"percent": "25", "is_default": True}
    assert {w["label_key"]: w["percent"] for w in got["weights"]} == {
        "australian_shares": "25",
        "international_shares": "30",
        "property": "10",
        "infrastructure": "5",
        "fixed_income": "20",
        "cash": "5",
        "alternatives": "5",
    }


def test_a_target_that_does_not_total_100_percent_is_rejected_and_the_old_one_stands(
    client: TestClient,
) -> None:
    res = _put(client, {"australian_shares": "60", "cash": "39.5"})
    assert res.status_code == 422
    assert res.json()["errors"] == [
        {
            "field": "weights",
            "message": "The target totals 99.5%, 0.5% short of 100%. It must total exactly 100%.",
        }
    ]
    assert len(client.get("/api/target-allocation").json()["weights"]) == 7


def test_the_gap_is_actual_minus_target_exactly_and_the_write_is_audited(
    client: TestClient,
) -> None:
    assert _put(client, {"australian_shares": "60", "cash": "40"}).status_code == 200
    gap = client.get("/api/look-through/gap").json()
    assert gap["target_set"] is True
    analysed = gap["analysed"]["amount_minor"]
    rows = {r["key"] or r["kind"]: r for r in gap["rows"]}
    for r in gap["rows"]:
        if r["kind"] == "label":
            assert (
                r["gap"]["amount_minor"]
                == r["actual"]["amount_minor"] - r["target"]["amount_minor"]
            )
        else:
            assert (r["target"], r["gap"], r["gap_points"], r["target_percent"]) == (
                None,
                None,
                None,
                None,
            )
    # The target splits the compared value (the part with an asset class); the actual column,
    # explicit lines included, still adds up to the analysed value.
    compared = gap["compared"]["amount_minor"]
    assert 0 < compared < analysed
    assert sum(r["target"]["amount_minor"] for r in gap["rows"] if r["target"]) == compared
    assert sum(r["actual"]["amount_minor"] for r in gap["rows"] if r["kind"] == "label") == compared
    assert sum(r["actual"]["amount_minor"] for r in gap["rows"]) == analysed
    assert gap["left_out_percent"] is not None
    assert rows["australian_shares"]["target_percent"] == "60"
    # A held class with no target is all over; the explicit lines are listed with no target.
    assert rows["international_shares"]["target_percent"] == "0"
    assert rows["international_shares"]["gap"] == rows["international_shares"]["actual"]
    assert "no_profile" in rows
    events = client.get("/api/audit", params={"entity_type": "target_allocation"}).json()
    # The fixture's own load is the first event (source fixture); this write is the second.
    assert sorted((e["summary"], e["source"]) for e in events["items"]) == [
        ("Changed the target allocation", "api"),
        ("Set the target allocation", "fixture"),
    ]


def test_with_no_target_the_gap_says_so_and_holds_nothing_else(client: TestClient) -> None:
    assert _put(client, {}).status_code == 200
    gap = client.get("/api/look-through/gap").json()
    assert (gap["target_set"], gap["rows"]) == (False, [])
    assert client.get("/api/target-allocation").json()["weights"] == []


def test_the_roll_up_lists_the_top_exposures_and_the_threshold_decides_the_highlight(
    client: TestClient,
) -> None:
    first = client.get("/api/look-through").json()["concentration"]
    assert first["threshold_percent"] == "25" and first["threshold_is_default"] is True
    top = first["top"]
    assert [x["key"] for x in top][:2] == ["international_shares", "australian_shares"]
    # International shares 26.28% is above the default 25%, Australian shares 23.27% is not: the
    # two lifecycle accounts add shares to the analysed value (the roll-up's own denominator).
    assert [(x["key"], x["percent"], x["above"]) for x in top][:2] == [
        ("international_shares", "26.28", True),
        ("australian_shares", "23.27", False),
    ]
    res = client.put("/api/concentration-threshold", json={"percent": "20"})
    assert res.json() == {"percent": "20", "is_default": False}
    second = client.get("/api/look-through").json()["concentration"]
    assert [(x["key"], x["above"]) for x in second["top"]][:3] == [
        ("international_shares", True),
        ("australian_shares", True),
        ("fixed_income", False),
    ]
    bad = client.put("/api/concentration-threshold", json={"percent": "150"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "percent"
