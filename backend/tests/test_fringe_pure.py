"""Reportable fringe benefits by the employee contribution method (ADR-0037 section 4, issue #14):
pure logic, no database. Every figure and rate is invented.

Goldens: a fortnightly lease with a 230.77 post-tax portion (26 periods, 600,002 minor units over a
whole FBT year) against an annual taxable value of 9,000.00, with an invented gross-up rate of
1.9500 and an invented reporting threshold of 1,500.00. The shortfall is 2,999.98 and, grossed up,
5,849.96 (299,998 x 19,500 / 10,000 = 584,996.1, rounded once).
"""

from __future__ import annotations

from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.tax import fringe
from finance360.capabilities.tax.fringe import FbtRules, FringeLease
from finance360.core import packaging
from finance360.core.money import Money

RULES = FbtRules(19_500, Money(1_500_00, "AUD"))


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def a_lease(
    taxable: int | None = 9_000_00,
    post_tax: int = 230_77,
    start_on: date | None = date(2024, 11, 25),
    end_on: date | None = date(2028, 11, 24),
    name: str = "Sample lease",
    stream_end_on: date | None = None,
) -> FringeLease:
    return FringeLease(
        name,
        "fortnightly",
        aud(post_tax),
        None if taxable is None else aud(taxable),
        start_on,
        end_on,
        None,
        stream_end_on,
    )


def work(*leases: FringeLease, fy: int = 2026, rules: FbtRules = RULES) -> fringe.Reportable:
    result = fringe.reportable_fringe_benefits(leases, fy, rules)
    assert result is not None
    return result


# --- the FBT year ----------------------------------------------------------------------------


def test_the_fbt_year_ending_in_a_financial_year_is_april_to_march() -> None:
    assert packaging.fbt_year_bounds(2026) == (date(2025, 4, 1), date(2026, 3, 31))
    assert packaging.fbt_year_bounds(2028) == (date(2027, 4, 1), date(2028, 3, 31))


def test_days_between_is_inclusive_and_stops_at_every_span() -> None:
    first, last = packaging.fbt_year_bounds(2026)
    assert packaging.days_between(first, last) == 365
    assert packaging.days_between(first, last, (date(2026, 3, 31), None)) == 1
    assert packaging.days_between(first, last, (date(2026, 4, 1), None)) == 0
    assert packaging.days_between(first, last, (None, date(2025, 3, 31))) == 0
    assert (
        packaging.days_between(first, last, (None, date(2025, 4, 30)), (date(2025, 4, 10), None))
        == 21
    )


def test_the_financial_year_days_are_unchanged_by_the_shared_helper() -> None:
    assert packaging.days_in_force(2026) == 365
    assert packaging.days_in_force(2026, (date(2026, 1, 1), None)) == 181


# --- goldens ---------------------------------------------------------------------------------


def test_golden_taxable_value_less_contribution_grossed_up() -> None:
    result = work(a_lease())
    (lease,) = result.benefits
    assert (lease.days, lease.year_days) == (365, 365)
    assert lease.taxable_value == aud(9_000_00)
    assert lease.contribution == aud(6_000_02)
    assert lease.shortfall == aud(2_999_98)
    assert result.taxable_after_contribution == aud(2_999_98)
    assert not result.below_threshold
    assert result.amount == aud(5_849_96)


def test_a_shortfall_is_stated_with_a_warning_and_never_adjusted() -> None:
    result = work(a_lease())
    (warning,) = result.warnings
    assert "$6,000.02" in warning and "$2,999.98" in warning and "$9,000.00" in warning
    assert "never adjusted" in warning
    assert result.benefits[0].shortfall == aud(2_999_98)  # the figure itself is not touched


def test_the_working_in_words_names_every_input() -> None:
    text = fringe.how(work(a_lease()))
    for part in (
        "2025-04-01 to 2026-03-31",
        "$9,000.00",
        "365 of 365",
        "$6,000.02",
        "1.9500",
        "$5,849.96",
    ):
        assert part in text


def test_a_fully_covering_contribution_gives_nil_without_a_warning() -> None:
    result = work(a_lease(post_tax=400_00))  # 26 x 400.00 = 10,400.00, more than 9,000.00
    assert result.amount == aud(0) and result.taxable_after_contribution == aud(0)
    assert result.warnings == ()
    assert "covers the taxable value" in result.benefits[0].note


def test_exactly_covering_gives_nil() -> None:
    result = work(a_lease(taxable=6_000_02))
    assert result.amount == aud(0) and result.warnings == ()


def test_below_the_reporting_threshold_nothing_is_reported_but_the_shortfall_is_still_stated() -> (
    None
):
    result = work(a_lease(taxable=7_000_00))  # shortfall 999.98, threshold 1,500.00
    assert result.below_threshold and result.amount == aud(0)
    assert result.taxable_after_contribution == aud(999_98)
    assert len(result.warnings) == 1


def test_at_the_threshold_nothing_is_reported_and_one_cent_above_it_is() -> None:
    at = work(a_lease(taxable=7_500_02))  # shortfall exactly 1,500.00
    assert at.taxable_after_contribution == aud(1_500_00)
    assert at.below_threshold and at.amount == aud(0)
    above = work(a_lease(taxable=7_500_03))  # 150,001 x 19,500 / 10,000 = 292,501.95 -> 292,502
    assert not above.below_threshold and above.amount == aud(2_925_02)


def test_an_absent_taxable_value_is_nil_and_says_so() -> None:
    result = work(a_lease(taxable=None))
    assert result.amount == aud(0) and result.warnings == ()
    assert "No taxable value is entered" in result.benefits[0].note
    assert result.benefits[0].annual_taxable_value is None


def test_a_nil_taxable_value_is_nil_and_says_so() -> None:
    result = work(a_lease(taxable=0))  # an exempt vehicle is stated by entering nil
    assert result.amount == aud(0) and "taxable value is nil" in result.benefits[0].note


def test_leases_add_their_shortfalls_before_the_threshold_and_a_cover_does_not_offset_another() -> (
    None
):
    result = work(a_lease(), a_lease(taxable=2_000_00, name="Second"))  # second is fully covered
    assert result.taxable_after_contribution == aud(2_999_98)
    assert result.amount == aud(5_849_96)
    two = work(
        a_lease(taxable=6_500_00), a_lease(taxable=6_700_00, name="Second")
    )  # 499.98 + 699.98
    assert two.taxable_after_contribution == aud(1_199_96)


# --- the FBT year and the financial year -----------------------------------------------------


def test_a_part_year_lease_scales_both_taxable_value_and_contribution_by_days() -> None:
    result = work(a_lease(start_on=date(2026, 2, 1)))  # 1 Feb to 31 Mar 2026: 59 of 365 days
    (lease,) = result.benefits
    assert (lease.days, lease.year_days) == (59, 365)
    assert lease.taxable_value == aud(1_454_79)  # 900,000 x 59 / 365 = 145,479.45
    assert lease.contribution == aud(969_87)  # 23,077 x 26 x 59 / 365 = 96,987.0
    assert lease.shortfall == aud(484_92)
    assert result.amount == aud(0)  # under the threshold


def test_a_lease_starting_after_31_march_contributes_nothing_to_that_financial_year() -> None:
    late = a_lease(start_on=date(2026, 4, 1))
    assert fringe.reportable_fringe_benefits([late], 2026, RULES) is None
    # and a full year to the next one, whose FBT year starts that day
    assert work(late, fy=2027).benefits[0].days == 365


def test_a_lease_that_ended_before_the_fbt_year_contributes_nothing() -> None:
    assert (
        fringe.reportable_fringe_benefits([a_lease(end_on=date(2025, 3, 31))], 2026, RULES) is None
    )


def test_the_lease_stops_with_its_salary() -> None:
    result = work(a_lease(stream_end_on=date(2025, 6, 30)))  # Salary ends 30 June 2025: 91 days
    assert result.benefits[0].days == 91


def test_a_leap_fbt_year_has_366_days() -> None:
    result = work(a_lease(), fy=2028)
    assert result.benefits[0].year_days == 366 and result.benefits[0].days == 366


def test_no_lease_in_force_gives_nothing_to_say() -> None:
    assert fringe.reportable_fringe_benefits([], 2026, RULES) is None


def test_the_gross_up_rate_prints_as_a_decimal() -> None:
    assert fringe.gross_up_text(20_802) == "2.0802"
    assert fringe.gross_up_text(19_500) == "1.9500"


# --- properties ------------------------------------------------------------------------------


@given(
    taxable=st.integers(0, 5_000_000),
    post_tax=st.integers(0, 200_000),
    gross_up=st.integers(10_000, 30_000),
    threshold=st.integers(0, 500_000),
)
def test_the_result_is_never_negative(
    taxable: int, post_tax: int, gross_up: int, threshold: int
) -> None:
    result = work(
        a_lease(taxable=taxable, post_tax=post_tax), rules=FbtRules(gross_up, aud(threshold))
    )
    assert result.amount.amount_minor >= 0
    assert result.taxable_after_contribution.amount_minor >= 0
    assert all(b.shortfall.amount_minor >= 0 for b in result.benefits)


@given(
    taxable=st.integers(0, 5_000_000),
    low=st.integers(0, 200_000),
    extra=st.integers(0, 200_000),
    gross_up=st.integers(10_000, 30_000),
    threshold=st.integers(0, 500_000),
)
def test_more_contribution_never_raises_the_amount(
    taxable: int, low: int, extra: int, gross_up: int, threshold: int
) -> None:
    rules = FbtRules(gross_up, aud(threshold))
    less = work(a_lease(taxable=taxable, post_tax=low), rules=rules)
    more = work(a_lease(taxable=taxable, post_tax=low + extra), rules=rules)
    assert more.amount.amount_minor <= less.amount.amount_minor
    assert (
        more.taxable_after_contribution.amount_minor <= less.taxable_after_contribution.amount_minor
    )
