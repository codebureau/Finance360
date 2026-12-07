"""Concentration and the gap against a target allocation, pure (ADR-0030 section 9): the exact
gap maths, the sum-to-100 rejection, the top-exposure ranking and the threshold highlight, with a
Hypothesis property that the gaps sum to zero when both mixes sum to 100%."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.lookthrough.apportion import RolledLine
from finance360.capabilities.lookthrough.gap import (
    DEFAULT_CONCENTRATION_PPM,
    TOP_EXPOSURES,
    compared_value,
    gap_rows,
    is_above,
    parse_target,
    points_text,
    top_exposures,
)
from finance360.core.errors import ValidationError
from finance360.core.money import Money
from finance360.core.rate import PPM

AUD = "AUD"
LABELS = [
    ("australian_shares", "Australian shares"),
    ("international_shares", "International shares"),
    ("fixed_income", "Fixed income"),
    ("cash", "Cash"),
]
KEYS = [k for k, _ in LABELS]
NAMES = dict(LABELS)


def aud(minor: int) -> Money:
    return Money(minor, AUD)


def label(key: str, minor: int) -> RolledLine:
    return RolledLine("label", key, NAMES[key], aud(minor), None)


def explicit(kind: str, name: str, minor: int) -> RolledLine:
    return RolledLine(kind, None, name, aud(minor), None)  # type: ignore[arg-type]


# --- the target: exactly 100% ----------------------------------------------------------------


def test_a_target_that_totals_exactly_100_percent_is_accepted_in_ppm() -> None:
    got = parse_target(
        [("australian_shares", "40"), ("international_shares", "35.5"), ("cash", "24.5")], KEYS
    )
    assert got == (
        ("australian_shares", 400_000),
        ("international_shares", 355_000),
        ("cash", 245_000),
    )


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (
            [("australian_shares", "60"), ("cash", "39.9999")],
            "totals 99.9999%, 0.0001% short of 100%",
        ),
        ([("australian_shares", "60"), ("cash", "40.0001")], "totals 100.0001%, 0.0001% over 100%"),
        ([("australian_shares", "30")], "totals 30%, 70% short of 100%"),
    ],
)
def test_a_target_off_100_by_even_one_ppm_is_rejected_with_no_tolerance(
    entries: list[tuple[str, str]], message: str
) -> None:
    with pytest.raises(ValidationError) as caught:
        parse_target(entries, KEYS)
    assert [(e.field, message in e.message) for e in caught.value.errors] == [("weights", True)]


def test_blank_and_zero_entries_are_no_entry_and_an_empty_set_clears() -> None:
    assert parse_target(
        [("australian_shares", "100"), ("cash", ""), ("fixed_income", "0")], KEYS
    ) == (("australian_shares", PPM),)
    assert parse_target([("cash", " "), ("fixed_income", "0.0")], KEYS) == ()
    assert parse_target([], KEYS) == ()


@pytest.mark.parametrize(
    ("entries", "field"),
    [
        ([("gold", "100")], "weights.gold"),
        ([("cash", "50"), ("cash", "50")], "weights.cash"),
        ([("cash", "-5"), ("fixed_income", "105")], "weights.cash"),
        ([("cash", "100.00001")], "weights.cash"),
        ([("cash", "abc")], "weights.cash"),
        ([("cash", "101")], "weights.cash"),
    ],
)
def test_a_bad_entry_names_its_field(entries: list[tuple[str, str]], field: str) -> None:
    with pytest.raises(ValidationError) as caught:
        parse_target(entries, KEYS)
    assert field in [e.field for e in caught.value.errors]


# --- the gap: actual minus target, exactly -----------------------------------------------------


def test_golden_the_gap_is_actual_minus_target_per_asset_class_in_money_and_points() -> None:
    # Analysed 1,000.00: shares 450.00, international 300.01, cash 249.99.
    lines = [
        label("australian_shares", 45_000),
        label("international_shares", 30_001),
        label("cash", 24_999),
    ]
    rows = gap_rows(
        lines,
        aud(100_000),
        [("australian_shares", 300_000), ("international_shares", 400_000), ("cash", 300_000)],
        LABELS,
    )
    got = [(r.key, r.target.amount_minor, r.gap.amount_minor, r.gap_points) for r in rows]  # type: ignore[union-attr]
    # Targets 300.00 / 400.00 / 300.00: gaps +150.00, -99.99, -50.01, which sum to zero.
    assert got == [
        ("australian_shares", 30_000, 15_000, "15.00"),
        ("international_shares", 40_000, -9_999, "-10.00"),
        ("cash", 30_000, -5_001, "-5.00"),
    ]


def test_golden_an_unheld_target_class_is_a_full_shortfall_and_an_untargeted_one_all_over() -> None:
    lines = [label("australian_shares", 60_000), label("cash", 40_000)]
    rows = gap_rows(
        lines, aud(100_000), [("australian_shares", 500_000), ("fixed_income", 500_000)], LABELS
    )
    got = {
        r.key: (r.actual.amount_minor, r.target_ppm, r.gap.amount_minor, r.gap_points)
        for r in rows
        if r.gap is not None
    }
    assert got == {
        "australian_shares": (60_000, 500_000, 10_000, "10.00"),
        "fixed_income": (0, 500_000, -50_000, "-50.00"),
        "cash": (40_000, 0, 40_000, "40.00"),
    }


def test_explicit_lines_have_no_target_so_the_actual_column_reconciles_to_the_analysed_total() -> (
    None
):
    lines = [
        label("australian_shares", 50_000),
        explicit("no_profile", "No profile", 30_000),
        explicit("unallocated", "Unallocated", 20_000),
    ]
    rows = gap_rows(lines, aud(100_000), [("australian_shares", PPM)], LABELS)
    assert [(r.kind, r.target, r.gap, r.gap_points) for r in rows[1:]] == [
        ("no_profile", None, None, None),
        ("unallocated", None, None, None),
    ]
    assert sum(r.actual.amount_minor for r in rows) == 100_000


def test_value_with_no_profile_does_not_pull_every_class_below_its_target() -> None:
    # Analysed 1,000.00, of which 250.00 has no profile: the 750.00 with an asset class is split
    # exactly as the target, so there is no gap (over the analysed total both would read short).
    lines = [
        label("australian_shares", 30_000),
        label("cash", 45_000),
        explicit("no_profile", "No profile", 25_000),
    ]
    rows = gap_rows(
        lines, aud(100_000), [("australian_shares", 400_000), ("cash", 600_000)], LABELS
    )
    got = [
        (r.key, r.actual_percent, r.target.amount_minor, r.gap.amount_minor, r.gap_points)  # type: ignore[union-attr]
        for r in rows
        if r.kind == "label"
    ]
    assert got == [
        ("australian_shares", "40.00", 30_000, 0, "0.00"),
        ("cash", "60.00", 45_000, 0, "0.00"),
    ]
    assert compared_value(lines, AUD) == aud(75_000)


def test_the_points_are_rounded_once_from_the_exact_fraction() -> None:
    # 1/3 of 100.00 is 33.3333...%, against a 33% target: +0.33 points (not 0.3333 rounded twice).
    assert points_text(aud(3_333), aud(10_000), 330_000) == "0.33"
    assert points_text(aud(3_300), aud(10_000), 330_000) == "0.00"
    assert points_text(aud(0), aud(10_000), 5_000) == "-0.50"
    assert points_text(aud(1), aud(0), 0) is None


@given(
    amounts=st.lists(st.integers(min_value=0, max_value=10**9), min_size=4, max_size=4),
    weights=st.lists(st.integers(min_value=0, max_value=PPM), min_size=4, max_size=4),
)
def test_property_the_gaps_sum_to_zero_when_the_actual_and_the_target_each_sum_to_100(
    amounts: list[int], weights: list[int]
) -> None:
    total = sum(amounts)
    if total == 0 or sum(weights) == 0:
        return
    # Scale the weights to total exactly 100% (the last takes the remainder).
    scaled = [w * PPM // sum(weights) for w in weights]
    scaled[-1] += PPM - sum(scaled)
    target = [(k, w) for k, w in zip(KEYS, scaled, strict=True) if w > 0]
    lines = [label(k, a) for k, a in zip(KEYS, amounts, strict=True) if a > 0]
    rows = gap_rows(lines, aud(total), target, LABELS)
    assert sum(r.gap.amount_minor for r in rows if r.gap) == 0
    assert sum(r.target.amount_minor for r in rows if r.target) == total
    assert sum(r.actual.amount_minor for r in rows) == total
    for r in rows:
        assert r.gap is not None and r.target is not None
        assert r.gap.amount_minor == r.actual.amount_minor - r.target.amount_minor


# --- concentration -----------------------------------------------------------------------------


def test_top_exposures_are_the_label_lines_largest_first_without_the_explicit_lines() -> None:
    lines = [
        label("australian_shares", 20_000),
        label("international_shares", 50_000),
        label("fixed_income", 5_000),
        explicit("no_profile", "No profile", 60_000),
        label("cash", 0),
    ]
    got = top_exposures(lines, aud(135_000), DEFAULT_CONCENTRATION_PPM)
    assert [x.key for x in got] == ["international_shares", "australian_shares", "fixed_income"]


def test_top_exposures_are_capped_and_ties_keep_the_vocabulary_order() -> None:
    names = [f"k{i}" for i in range(8)]
    lines = [RolledLine("label", k, k, aud(1_000), None) for k in names]
    got = top_exposures(lines, aud(8_000), PPM)
    assert [x.key for x in got] == names[:TOP_EXPOSURES]


def test_a_share_is_above_the_threshold_only_when_strictly_over_in_integers() -> None:
    analysed = aud(100_000)
    assert not is_above(aud(25_000), analysed, 250_000)  # exactly 25%: not above
    assert is_above(aud(25_001), analysed, 250_000)
    assert not is_above(aud(24_999), analysed, 250_000)
    assert not is_above(aud(10), aud(0), 250_000)  # nothing analysed: nothing is concentrated


def test_the_highlight_follows_the_threshold() -> None:
    lines = [label("international_shares", 30_000), label("australian_shares", 20_000)]
    at_25 = top_exposures(lines, aud(100_000), 250_000)
    at_15 = top_exposures(lines, aud(100_000), 150_000)
    assert [x.above for x in at_25] == [True, False]
    assert [x.above for x in at_15] == [True, True]
