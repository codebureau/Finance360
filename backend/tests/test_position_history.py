"""The Position history series: dates (unit), equality with the single-date Position (Hypothesis),
and the sample household's golden points through the API on a real temporary SQLite database.

Golden answers are the ones hand-calculated in ``test_position_golden``; this file only checks the
series reproduces them at the same dates.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_position_calculation import ALL, CATEGORIES, PROP, accounts_st, days, fx_st

from finance360.capabilities.position.calculation import (
    AccountFacts,
    compute_history,
    compute_position,
    history_dates,
)
from finance360.core.fx import FxPoint
from support import TestClient

REPO = Path(__file__).resolve().parents[2]


# --- dates -------------------------------------------------------------------------------


def test_month_ends_then_the_end_date_when_it_is_not_one() -> None:
    assert history_dates(date(2026, 1, 15), date(2026, 4, 10)) == [
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 10),
    ]


def test_an_end_that_is_a_month_end_is_not_repeated_and_leap_february_is_right() -> None:
    assert history_dates(date(2028, 1, 31), date(2028, 3, 31)) == [
        date(2028, 1, 31),
        date(2028, 2, 29),
        date(2028, 3, 31),
    ]


def test_a_range_inside_one_month_is_just_its_end_and_a_backwards_range_is_empty() -> None:
    assert history_dates(date(2026, 5, 3), date(2026, 5, 9)) == [date(2026, 5, 9)]
    assert history_dates(date(2026, 5, 9), date(2026, 5, 3)) == []


def test_quarter_step_takes_every_third_month_end_across_a_year_boundary() -> None:
    assert history_dates(date(2025, 11, 30), date(2026, 6, 30), "quarter") == [
        date(2025, 11, 30),
        date(2026, 2, 28),
        date(2026, 5, 31),
        date(2026, 6, 30),
    ]


# --- Hypothesis: a point is the single-date Position -------------------------------------


@PROP
@given(accounts_st(), fx_st, st.lists(days, max_size=6), st.sampled_from([None, "x", "y"]))
def test_each_history_point_equals_the_direct_single_date_position(
    accounts: list[AccountFacts], fx: list[FxPoint], dates: list[date], tag: str | None
) -> None:
    history = compute_history(
        dates=dates, accounts=accounts, categories=CATEGORIES, member_ids=ALL, fx=fx, tag=tag
    )
    assert len(history) == len(dates)
    for on, point in zip(dates, history, strict=True):
        direct = compute_position(
            on=on, accounts=accounts, categories=CATEGORIES, member_ids=ALL, fx=fx, tag=tag
        )
        assert point == direct


# --- Golden, through the API -------------------------------------------------------------


@pytest.fixture
def sample(started_household: TestClient) -> TestClient:
    return started_household


def history(client: TestClient, **params: str) -> dict[str, Any]:
    res = client.get("/api/position/history", params=params)
    assert res.status_code == 200, res.text
    return res.json()


def point(body: dict[str, Any], on: str) -> dict[str, Any]:
    return next(p for p in body["points"] if p["on"] == on)


def test_each_history_point_equals_the_position_route_on_the_same_date(sample: TestClient) -> None:
    """The route wiring: a point is what ``/api/position`` says for its date, at a date with every
    Account valued and at one with four unvalued (flagged, not zeroed). The hand-worked figures
    are test_position_golden.py's; the same equality over any input is the Hypothesis test above."""
    for on, flagged in (("2026-09-30", 0), ("2024-10-20", 4)):
        p = point(history(sample, **{"from": on, "to": on}), on)
        direct = sample.get("/api/position", params={"on": on}).json()
        assert p["flagged"] == direct["flagged"] == flagged
        assert p["net"] == direct["net"]
        assert p["assets"] == direct["classes"][0]["figures"]
        assert p["liabilities"] == direct["classes"][1]["figures"]


def test_month_ends_before_a_late_account_is_valued_are_flagged(sample: TestClient) -> None:
    # Sample Term Deposit opened 2025-01-01 and is first valued 2025-03-15: Jan and Feb 2025 are
    # incomplete, Mar 2025 onwards complete (nothing else is unvalued by then).
    body = history(sample, **{"from": "2025-01-31", "to": "2025-04-30"})
    assert [(p["on"], p["flagged"]) for p in body["points"]] == [
        ("2025-01-31", 1),
        ("2025-02-28", 1),
        ("2025-03-31", 0),
        ("2025-04-30", 0),
    ]


def test_the_tag_filter_narrows_every_point(sample: TestClient) -> None:
    body = history(sample, **{"from": "2026-09-30", "to": "2026-09-30", "tag": "retirement"})
    assert body["tag"] == "retirement"
    assert body["points"][0]["net"]["household"] == "356304.66"
    assert body["points"][0]["liabilities"]["household"] == "0.00"


def test_the_default_range_spans_the_data_to_today(sample: TestClient) -> None:
    # Its speed is checked in the slow tier (test_position_history_timing.py).
    body = history(sample)
    dates = [p["on"] for p in body["points"]]
    assert dates[0] == "2024-10-31" and len(dates) >= 24
    assert dates == sorted(set(dates))
    assert [m["name"] for m in body["members"]] == ["Alex Sample", "Jordan Sample"]
    assert "retirement" in body["tags"]


def test_bad_input_is_refused_in_the_usual_error_shape(sample: TestClient) -> None:
    assert sample.get("/api/position/history", params={"step": "fortnight"}).status_code == 422
    assert sample.get("/api/position/history", params={"from": "soon"}).status_code == 422
    huge = sample.get("/api/position/history", params={"from": "1900-01-01", "to": "2900-01-01"})
    assert huge.status_code == 422
    assert huge.json() == {
        "errors": [{"field": "from", "message": "Too many points: narrow the range."}]
    }


def test_a_reversed_range_is_a_422_not_an_empty_series(sample: TestClient) -> None:
    res = sample.get("/api/position/history", params={"from": "2026-01-31", "to": "2025-01-31"})
    assert res.status_code == 422
    assert res.json()["errors"][0]["field"] == "from"
    same = sample.get("/api/position/history", params={"from": "2026-01-31", "to": "2026-01-31"})
    assert same.status_code == 200 and len(same.json()["points"]) == 1
