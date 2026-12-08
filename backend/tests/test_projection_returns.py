"""The asset-class return of a line and its year spans (ADR-0030 section 10).

Unit tests, no database: the blend (weighted, with the Category return as the fallback, one
rounding), the spans it makes, what a run keeps, and the input's contract for spans (version 4 and
the upcast of a version 3 payload).
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finance360.capabilities.projection import input as pinput
from finance360.capabilities.projection import returns as r
from finance360.capabilities.projection.engine import project
from finance360.capabilities.projection.input import (
    InputError,
    Line,
    MemberRef,
    ProjectionInput,
    RateSpan,
)
from finance360.core.money import Money
from finance360.core.rate import Rate

AUD = "AUD"


def aud(minor: int) -> Money:
    return Money(minor, AUD)


def mix(classes: dict[str, int], fallback: int = 0, reason: str = r.NO_PROFILE) -> r.YearMix:
    items = (r.FallbackItem(reason, "Sample account", "x", aud(fallback)),) if fallback else ()
    return r.YearMix(tuple((k, aud(v)) for k, v in classes.items()), items)


# --- the blend -------------------------------------------------------------------------------


def test_golden_a_line_blends_each_class_and_the_category_return_by_amount() -> None:
    # 600.00 in Australian shares at 9%, 200.00 in cash at 4%, 200.00 with no profile at the
    # Category's 7%: (60,000 x 90,000 + 20,000 x 40,000 + 20,000 x 70,000) / 100,000 = 76,000 ppm.
    rated = {"australian_shares": Rate(90_000), "cash": Rate(40_000)}
    one = mix({"australian_shares": 60_000, "cash": 20_000}, fallback=20_000)
    assert r.blended_rate(one, rated, Rate(70_000)) == Rate(76_000)


def test_the_blend_rounds_once_for_the_line_not_once_for_each_part() -> None:
    # Three minor units, each in its own class at 1 ppm: 3 / 3 = 1 ppm. Rounding each part's
    # one-third share to a whole ppm first would give 0.
    rated = {"a": Rate(1), "b": Rate(1), "c": Rate(1)}
    assert r.blended_rate(mix({"a": 1, "b": 1, "c": 1}), rated, Rate(0)) == Rate(1)


def test_the_blend_rounds_half_to_even() -> None:
    rated = {"a": Rate(1), "b": Rate(2)}  # (1 + 2) / 2 = 1.5 -> 2 (even)
    assert r.blended_rate(mix({"a": 1, "b": 1}), rated, Rate(0)) == Rate(2)
    rated = {"a": Rate(2), "b": Rate(3)}  # 2.5 -> 2 (even)
    assert r.blended_rate(mix({"a": 1, "b": 1}), rated, Rate(0)) == Rate(2)


def test_an_asset_class_with_no_stated_return_takes_the_category_return() -> None:
    one = mix({"australian_shares": 50_000, "infrastructure": 50_000})
    rated = {"australian_shares": Rate(100_000)}
    # Infrastructure has no return: it blends at the Category's 4%, so (10% + 4%) / 2 = 7%.
    assert r.blended_rate(one, rated, Rate(40_000)) == Rate(70_000)
    classes, unrated = r.split_unrated(one, rated)
    assert list(classes) == ["australian_shares"]
    assert [(u.reason, u.detail) for u in unrated] == [(r.NO_RETURN, "infrastructure")]


def test_a_line_with_nothing_in_it_takes_the_category_return() -> None:
    assert r.blended_rate(r.YearMix((), ()), {"cash": Rate(1)}, Rate(55_000)) == Rate(55_000)


def test_a_line_that_is_all_fallback_is_exactly_the_category_return() -> None:
    one = mix({}, fallback=12_345, reason=r.NOT_ANALYSED)
    assert r.blended_rate(one, {"cash": Rate(1)}, Rate(31_415)) == Rate(31_415)


@settings(max_examples=200, deadline=None)
@given(
    amounts=st.lists(st.integers(1, 10**12), min_size=1, max_size=6),
    rates=st.lists(st.integers(-500_000, 500_000), min_size=6, max_size=6),
    fallback=st.integers(0, 10**12),
    category=st.integers(-500_000, 500_000),
)
def test_the_blend_lies_between_the_lowest_and_highest_return_it_blends(
    amounts: list[int], rates: list[int], fallback: int, category: int
) -> None:
    keys = [f"c{i}" for i in range(len(amounts))]
    rated = {k: Rate(rates[i]) for i, k in enumerate(keys)}
    got = r.blended_rate(
        mix(dict(zip(keys, amounts, strict=True)), fallback=fallback), rated, Rate(category)
    )
    used = [rates[i] for i in range(len(amounts))] + ([category] if fallback else [])
    assert min(used) <= got.ppm <= max(used)


# --- spans -----------------------------------------------------------------------------------


def test_equal_consecutive_years_are_one_span() -> None:
    rates = [Rate(1), Rate(1), Rate(2), Rate(2), Rate(2), Rate(1)]
    assert r.spans_of(rates) == (
        RateSpan(0, 2, Rate(1)),
        RateSpan(2, 5, Rate(2)),
        RateSpan(5, 6, Rate(1)),
    )


@settings(max_examples=200, deadline=None)
@given(st.lists(st.integers(-5, 5), min_size=1, max_size=60))
def test_spans_cover_every_year_once_and_rebuild_the_rates(ppms: list[int]) -> None:
    rates = [Rate(p) for p in ppms]
    spans = r.spans_of(rates)
    assert spans[0].from_year == 0 and spans[-1].until_year == len(rates)
    for a, b in zip(spans, spans[1:], strict=False):
        assert a.until_year == b.from_year and a.rate != b.rate  # no gap, no overlap, merged
    rebuilt = [s.rate for s in spans for _ in range(s.from_year, s.until_year)]
    assert rebuilt == rates


def test_a_mix_that_repeats_is_worked_out_once_and_a_changing_one_makes_spans() -> None:
    growth = mix({"australian_shares": 60, "fixed_income": 40})
    safe = mix({"australian_shares": 20, "fixed_income": 80})
    rated = {"australian_shares": Rate(90_000), "fixed_income": Rate(50_000)}
    spans = r.line_spans([growth, growth, safe, safe, safe], rated, Rate(0))
    # 0.6 x 9% + 0.4 x 5% = 7.4%; 0.2 x 9% + 0.8 x 5% = 5.8%
    assert spans == (RateSpan(0, 2, Rate(74_000)), RateSpan(2, 5, Rate(58_000)))


def test_band_text_says_the_band_in_words() -> None:
    assert r.band_text(55, 59, False) == "age 55 to 59"
    assert r.band_text(60, None, False) == "age 60 and over"
    assert "first band" in r.band_text(40, 49, True)


def test_what_a_run_keeps_round_trips_exactly() -> None:
    used = r.ReturnsUsed(
        "asset_class",
        "household",
        (
            r.LineUsed(
                1,
                "superannuation",
                Rate(70_000),
                (
                    r.ClassUsed(
                        "australian_shares",
                        "Australian shares",
                        aud(1_234_567),
                        612_345,
                        Rate(90_000),
                        "scenario",
                    ),
                ),
                (
                    r.FallbackItem(r.NO_PROFILE, "Sample fund", "No profile: Sample", aud(100)),
                    r.FallbackItem(r.NO_RETURN, "", "Infrastructure", aud(200)),
                ),
                387_655,
                (
                    r.ProfileUsed(
                        "Sample fund", "Sample Lifecycle", date(2026, 6, 30), False, "age 40 to 49"
                    ),
                ),
                (r.BandChange(6, 50, "Sample fund", "Sample Lifecycle", "age 50 to 59"),),
            ),
        ),
    )
    payload = r.to_payload(used)
    assert r.from_payload(json.loads(json.dumps(payload))) == used
    assert pinput.reject_floats(payload) is None


def test_weights_are_parts_per_million_rounded_once() -> None:
    assert r.weight_ppm(aud(1), aud(3)) == 333_333
    assert r.weight_ppm(aud(5), aud(0)) == 0


# --- the input's spans (version 4) -------------------------------------------------------------


def base(**changes: Any) -> ProjectionInput:
    fields: dict[str, Any] = {
        "input_version": pinput.INPUT_VERSION,
        "as_at": date(2026, 1, 1),
        "currency": AUD,
        "members": (MemberRef(1, date(1980, 1, 1)),),
        "years": 4,
        "inflation": Rate(0),
        "lines": (Line(1, "cash", aud(100), (RateSpan(0, 4, Rate(10_000)),), 0),),
        "inflows": (),
        "outflows": (),
        "drawdown_order": ("cash",),
    }
    fields.update(changes)
    return ProjectionInput(**fields)


def line_with(*spans: RateSpan) -> tuple[Line, ...]:
    return (Line(1, "cash", aud(100), tuple(spans), 0),)


@pytest.mark.parametrize(
    "spans",
    [
        (),  # no return at all
        (RateSpan(0, 3, Rate(1)),),  # stops short of the horizon
        (RateSpan(0, 5, Rate(1)),),  # runs past it
        (RateSpan(1, 4, Rate(1)),),  # a gap at the start
        (RateSpan(0, 2, Rate(1)), RateSpan(3, 4, Rate(2))),  # a gap between
        (RateSpan(0, 3, Rate(1)), RateSpan(2, 4, Rate(2))),  # an overlap
        (RateSpan(0, 2, Rate(1)), RateSpan(2, 4, Rate(1))),  # equal neighbours not merged
        (RateSpan(0, 0, Rate(1)), RateSpan(0, 4, Rate(2))),  # an empty span
    ],
)
def test_spans_that_do_not_cover_the_horizon_exactly_are_rejected(
    spans: tuple[RateSpan, ...],
) -> None:
    with pytest.raises(InputError):
        base(lines=line_with(*spans))


def test_a_line_may_change_its_return_by_year_and_the_engine_grows_each_year_by_its_own() -> None:
    steps = line_with(RateSpan(0, 2, Rate(100_000)), RateSpan(2, 4, Rate(0)))
    result = project(base(lines=steps))
    # 100.00 grows 10% twice (110, 121), then 0% twice.
    assert [x.closing.amount_minor for row in result.years for x in row.lines] == [
        110,
        121,
        121,
        121,
    ]


def test_a_version_3_payload_is_one_span_over_the_whole_horizon() -> None:
    v3 = {
        "age_pension": None,
        "as_at": "2026-01-01",
        "currency": AUD,
        "debits": [],
        "drawdown_order": ["cash"],
        "inflation": "0",
        "inflows": [],
        "input_version": 3,
        "lines": [
            {
                "accessible_from_year": 0,
                "category_key": "cash",
                "member_id": 1,
                "return_rate": "10",
                "start": {"ccy": AUD, "minor": 100},
            }
        ],
        "members": [{"born_on": "1980-01-01", "member_id": 1}],
        "outflows": [],
        "years": 4,
    }
    upcast = pinput.from_json(json.dumps(v3))
    assert upcast.input_version == 4
    assert upcast.lines[0].returns == (RateSpan(0, 4, Rate(100_000)),)
    # The same input gives the same result (ENGINE_VERSION stays 3): 110, 121, 133, 146 at 10%.
    closings = [x.closing.amount_minor for row in project(upcast).years for x in row.lines]
    assert closings == [110, 121, 133, 146]
    assert pinput.from_json(pinput.to_json(upcast)) == upcast
