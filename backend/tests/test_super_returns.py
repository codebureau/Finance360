"""The Own return and the Plan return derivation (ADR-0040). Unit tests, no database.

Golden figures are worked by hand in each test's comment, on invented statements.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.lookthrough.apportion import MixItem
from finance360.capabilities.position import super_returns as own
from finance360.capabilities.projection import assumptions
from finance360.capabilities.projection import returns as asset_returns
from finance360.capabilities.projection import super_returns as plan
from finance360.core.money import Money
from finance360.core.rate import PPM, Rate

AUD = "AUD"


def aud(minor: int) -> Money:
    return Money(minor, AUD)


def inputs(
    opening: int, contributions_in: int, withdrawals: int, returns: int
) -> own.OwnReturnInputs:
    return own.OwnReturnInputs(aud(opening), aud(contributions_in), aud(withdrawals), aud(returns))


# --- the Own return -----------------------------------------------------------------------------


def test_golden_a_typical_year() -> None:
    # Opening 100,000.00, in 12,000.00, out 4,000.00, earned 7,800.00 (minor units below).
    # Base = 100,000.00 + (12,000.00 - 4,000.00) / 2 = 104,000.00; 7,800.00 / 104,000.00 = 7.5%.
    got = own.own_return(inputs(10_000_000, 1_200_000, 400_000, 780_000))
    assert got == own.OwnReturn(Rate(75_000), None)


def test_golden_a_negative_return() -> None:
    # Opening 50,000.00, no money in or out, lost 4,500.00: -4,500 / 50,000 = -9%.
    got = own.own_return(inputs(5_000_000, 0, 0, -450_000))
    assert got == own.OwnReturn(Rate(-90_000), None)


def test_golden_the_one_rounding_is_half_to_even() -> None:
    # Base = 2 x 1,000.00 + 0 = 2,000.00 doubled; 1 cent earned over 1,000.00 is exactly 10 ppm.
    assert own.own_return(inputs(100_000, 0, 0, 1)).rate == Rate(10)
    # 1 cent over 3,000.00 = 3.33 ppm, which rounds to 3.
    assert own.own_return(inputs(300_000, 0, 0, 1)).rate == Rate(3)
    # 1 cent over 800.00 = 12.5 ppm: a tie, to the even 12; 3 cents = 37.5 ppm: a tie, to 38.
    assert own.own_return(inputs(80_000, 0, 0, 1)).rate == Rate(12)
    assert own.own_return(inputs(80_000, 0, 0, 3)).rate == Rate(38)


def test_opening_nil_is_not_calculated_whatever_else_is_stated() -> None:
    got = own.own_return(inputs(0, 25_000_00, 0, 1_000_00))
    assert got == own.OwnReturn(None, own.NO_OPENING)


def test_a_zero_denominator_is_not_calculated() -> None:
    # 2 x 1,000.00 + 0 - 2,000.00 = 0.
    got = own.own_return(inputs(100_000, 0, 200_000, 5_000))
    assert got == own.OwnReturn(None, own.DENOMINATOR_NOT_POSITIVE)


def test_a_negative_denominator_is_not_calculated() -> None:
    # 2 x 1,000.00 + 0 - 5,000.00 < 0: the money out was larger than the base.
    got = own.own_return(inputs(100_000, 0, 500_000, 5_000))
    assert got == own.OwnReturn(None, own.DENOMINATOR_NOT_POSITIVE)


def test_a_result_at_or_beyond_100_percent_is_not_meaningful() -> None:
    # Earned 150.00 on a base of 100.00 is +150%.
    assert own.own_return(inputs(10_000, 0, 0, 15_000)) == own.OwnReturn(None, own.OUT_OF_RANGE)
    # Exactly +100% and exactly -100% are both outside the open range the card calls meaningful.
    assert own.own_return(inputs(10_000, 0, 0, 10_000)).reason == own.OUT_OF_RANGE
    assert own.own_return(inputs(10_000, 0, 0, -10_000)).reason == own.OUT_OF_RANGE
    # Just inside is a rate.
    assert own.own_return(inputs(1_000_000, 0, 0, 999_999)).rate == Rate(999_999)


def test_the_four_inputs_must_share_a_currency() -> None:
    with pytest.raises(ValueError):
        own.OwnReturnInputs(aud(1), aud(1), aud(1), Money(1, "USD"))


@given(
    opening=st.integers(1, 10**12),
    flow_in=st.integers(0, 10**11),
    flow_out=st.integers(0, 10**11),
    earned=st.integers(-(10**11), 10**11),
)
def test_a_worked_return_is_exact_and_within_one_ppm_of_the_ratio(
    opening: int, flow_in: int, flow_out: int, earned: int
) -> None:
    got = own.own_return(inputs(opening, flow_in, flow_out, earned))
    base2 = 2 * opening + flow_in - flow_out
    if base2 <= 0:
        assert got.reason == own.DENOMINATOR_NOT_POSITIVE
    elif got.rate is not None:
        # |ppm - earned x 2 x PPM / base2| <= 1/2: the one rounding, no drift.
        assert abs(got.rate.ppm * base2 - earned * 2 * PPM) * 2 <= base2
    else:
        assert got.reason == own.OUT_OF_RANGE and abs(earned * 2 * PPM) >= base2 * PPM - base2


# --- the Plan return ----------------------------------------------------------------------------


def src(key: str, ppm: int, layer: str = "household") -> assumptions.Source:
    return assumptions.Source("asset_class_return", "asset_class", key, Rate(ppm), layer)


def item(kind: str, key: str | None, minor: int, name: str = "x") -> MixItem:
    return MixItem(kind, key, 1, "Sample Super", name, aud(minor))  # type: ignore[arg-type]


RATED = {
    "australian_shares": src("australian_shares", 90_000),
    "cash": src("cash", 40_000, "scenario"),
}
NAMES = {"australian_shares": "Australian shares", "cash": "Cash", "property": "Property"}
CATEGORY = Rate(70_000)


def test_golden_plan_return_blends_classes_and_the_category_return_by_amount() -> None:
    # 600.00 in Australian shares at 9%, 200.00 in cash at 4%, 200.00 with no profile at the
    # Category's 7%: (600 x 9 + 200 x 4 + 200 x 7) / 1,000 = 7.6%.
    items = [
        item("label", "australian_shares", 60_000),
        item("label", "cash", 20_000),
        item("no_profile", None, 20_000, "No profile: Sample option"),
    ]
    got = plan.derive_plan_return(items, RATED, CATEGORY, NAMES)
    assert got.rate == Rate(76_000)
    assert [(c.asset_class, c.name, c.weight_ppm, c.rate, c.layer) for c in got.classes] == [
        ("australian_shares", "Australian shares", 600_000, Rate(90_000), "household"),
        ("cash", "Cash", 200_000, Rate(40_000), "scenario"),
    ]
    assert got.fallback_weight_ppm == 200_000
    assert [(f.reason, f.detail) for f in got.fallback] == [
        (asset_returns.NO_PROFILE, "No profile: Sample option")
    ]


def test_an_asset_class_with_no_stated_return_takes_the_category_return_and_says_so() -> None:
    got = plan.derive_plan_return([item("label", "property", 10_000)], RATED, CATEGORY, NAMES)
    assert got.rate == CATEGORY
    assert got.classes == ()
    assert [(f.reason, f.detail) for f in got.fallback] == [(asset_returns.NO_RETURN, "Property")]
    assert got.fallback_weight_ppm == PPM


def test_an_account_with_nothing_in_it_takes_the_category_return() -> None:
    got = plan.derive_plan_return([], RATED, CATEGORY, NAMES)
    assert got.rate == CATEGORY
    assert got.classes == () and got.fallback == () and got.fallback_weight_ppm == 0


def test_the_plan_return_is_the_projections_own_blend() -> None:
    # The same mix through the engine's function gives the same figure: no second formula.
    items = [item("label", "australian_shares", 33_333), item("label", "cash", 66_667)]
    mix = asset_returns.YearMix((("australian_shares", aud(33_333)), ("cash", aud(66_667))), ())
    rates = {"australian_shares": Rate(90_000), "cash": Rate(40_000)}
    assert plan.derive_plan_return(items, RATED, CATEGORY, NAMES).rate == (
        asset_returns.blended_rate(mix, rates, CATEGORY)
    )
