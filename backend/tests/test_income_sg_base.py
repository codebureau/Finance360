"""The SG base of a Salary in a projection (ADR-0037 section 5, issue #172): pure money maths.

Hand-checked goldens (invented figures). Projection year 0 is FY 2026-27 (2026-07-01 to
2027-06-30, 365 days). Alex-style salary: 100,000.00 gross, SG 12%, contributions tax 15%, no
growth, so employer super with no packaging is 100,000.00 x 0.12 x 0.85 = 10,200.00.

* A lease taking 500.00 a fortnight pre-tax packages 500.00 x 26 = 13,000.00 over the whole year.
  After packaging the base is 87,000.00 and super 87,000.00 x 0.102 = 8,874.00: **1,326.00 less**,
  exactly 13,000.00 x 0.12 x 0.85. Before packaging the base is the full gross: 10,200.00.
* The same lease from 2027-01-01 is in force 181 of 365 days: 50,000 x 26 x 181 / 365 =
  644,657.53 minor units, rounded once to 644,658 (6,446.58). Super is
  (10,000,000 - 644,658) x 0.102 = 954,244.884, so 954,245: 65,755 less than 1,020,000.
"""

from __future__ import annotations

import json
from datetime import date
from fractions import Fraction

from hypothesis import given, settings
from hypothesis import strategies as st

from finance360.capabilities.projection import income, runs
from finance360.capabilities.projection.income import LeasePackaging, RatesFor, Span, Stream
from finance360.core.money import Money, scale
from finance360.core.rate import PPM, Rate

SETTINGS = settings(max_examples=200, deadline=None)
FIRST_FY = 2027
RATES = RatesFor([Rate.from_percent("12")] * 8, [Rate.from_percent("15")] * 8)


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def lease(**over: object) -> LeasePackaging:
    fields: dict[str, object] = {
        "name": "Sample lease",
        "pre_tax": aud(50_000),
        "frequency": "fortnightly",
    }
    return LeasePackaging(**(fields | over))  # type: ignore[arg-type]


def salary(*leases: LeasePackaging, **over: object) -> Stream:
    fields: dict[str, object] = {
        "id": 1,
        "name": "Sample salary",
        "type_key": "salary",
        "member_id": 7,
        "gross_annual": aud(10_000_000),
        "take_home_annual": aud(7_800_000),
        "credit_category": "cash",
        "leases": tuple(leases),
    }
    return Stream(**(fields | over))  # type: ignore[arg-type]


def super_in(stream: Stream, t: int = 0, *, first_fy: int | None = FIRST_FY) -> int:
    out = income.flows(stream, Span(0, 8), Rate.zero(), 8, RATES, None, first_fy)
    return next(
        i.amount.amount_minor
        for i in out
        if i.category_key == "superannuation" and i.from_year == t
    )


# --- goldens: the same Salary with and without a lease -------------------------------------


def test_without_a_lease_super_is_the_gross_times_the_rate() -> None:
    assert super_in(salary()) == 1_020_000


def test_before_packaging_super_is_unchanged_by_a_lease() -> None:
    stream = salary(lease(), sg_base=income.BEFORE_PACKAGING)
    assert super_in(stream) == 1_020_000


def test_after_packaging_super_falls_by_exactly_the_rate_times_the_pre_tax_portion() -> None:
    stream = salary(lease())  # after_packaging is the default
    assert stream.sg_base == income.AFTER_PACKAGING
    assert super_in(stream) == 887_400
    assert 1_020_000 - super_in(stream) == 132_600  # 13,000.00 x 0.12 x 0.85


def test_a_part_year_lease_is_scaled_by_days_and_rounded_once() -> None:
    stream = salary(lease(start_on=date(2027, 1, 1)))
    assert income.packaging_in(stream, 2027) == aud(644_658)
    assert super_in(stream) == 954_245
    assert 1_020_000 - super_in(stream) == 65_755


def test_the_base_rises_back_by_itself_when_the_lease_ends() -> None:
    # Ends 2026-12-31: 184 of 365 days in FY 2026-27 (50,000 x 26 x 184 / 365 = 655,342.47),
    # then nothing in FY 2027-28.
    stream = salary(lease(end_on=date(2026, 12, 31)))
    assert income.packaging_in(stream, 2027) == aud(655_342)
    assert super_in(stream, 0) == 953_155  # 9,344,658 x 0.102 = 953,155.116
    assert super_in(stream, 1) == 1_020_000
    assert super_in(stream, 2) == 1_020_000


def test_a_salary_ending_mid_year_stops_its_lease_with_it() -> None:
    ends = salary(lease(), end_on=date(2026, 12, 31))
    same = salary(lease(end_on=date(2026, 12, 31)))
    assert income.packaging_in(ends, 2027) == income.packaging_in(same, 2027) == aud(655_342)


def test_two_leases_add_and_each_is_rounded_once() -> None:
    stream = salary(lease(), lease(name="Second", pre_tax=aud(10_000), frequency="monthly"))
    assert income.packaging_in(stream, 2027) == aud(1_300_000 + 120_000)


def test_packaging_more_than_the_pay_leaves_no_base_never_a_negative() -> None:
    stream = salary(lease(pre_tax=aud(1_000_000)), gross_annual=aud(5_000_000))
    out = income.flows(stream, Span(0, 2), Rate.zero(), 2, RATES, None, FIRST_FY)
    assert [i for i in out if i.category_key == "superannuation"] == []


def test_with_no_financial_year_nothing_is_taken_off() -> None:
    assert super_in(salary(lease()), first_fy=None) == 1_020_000


# --- properties ----------------------------------------------------------------------------

money_minor = st.integers(0, 10**12)
growths = st.builds(Rate, st.integers(-50_000, 100_000))
unit_rates = st.builds(Rate, st.integers(0, PPM))


@SETTINGS
@given(money_minor, money_minor, growths, st.integers(0, 40), unit_rates, unit_rates)
def test_contributions_never_exceed_the_rate_times_the_base_and_the_base_never_the_gross(
    gross: int, packaging: int, growth: Rate, t: int, sg: Rate, tax: Rate
) -> None:
    grown = income.grown(aud(gross), growth, t)
    base = income.base_amount(aud(gross), growth, t, aud(packaging))
    contribution = income.super_contribution(aud(gross), growth, t, sg, tax, aud(packaging))
    assert 0 <= base.amount_minor <= grown.amount_minor
    # Rounding once from the exact figure is monotone, so the bound holds on whole cents.
    assert 0 <= contribution.amount_minor <= scale(base, sg.ppm, PPM).amount_minor + 1


@SETTINGS
@given(money_minor, money_minor, growths, st.integers(0, 40), unit_rates, unit_rates)
def test_a_contribution_with_packaging_is_the_exact_figure_rounded_once(
    gross: int, packaging: int, growth: Rate, t: int, sg: Rate, tax: Rate
) -> None:
    exact = max(
        Fraction(0), Fraction(gross * (PPM + growth.ppm) ** t, PPM**t) - packaging
    ) * Fraction(sg.ppm * (PPM - tax.ppm), PPM * PPM)
    got = income.super_contribution(aud(gross), growth, t, sg, tax, aud(packaging))
    assert got.amount_minor == round(exact)  # Fraction rounds half to even, as scale does


@SETTINGS
@given(st.integers(1, 10**9), st.integers(0, 10**8), unit_rates, unit_rates)
def test_the_fall_is_the_rate_times_the_portion_to_the_cent(
    gross: int, packaging: int, sg: Rate, tax: Rate
) -> None:
    if packaging > gross:
        return  # the base is floored at nil, covered by its own test
    without = income.super_contribution(aud(gross), Rate.zero(), 0, sg, tax)
    with_it = income.super_contribution(aud(gross), Rate.zero(), 0, sg, tax, aud(packaging))
    fall = Fraction(packaging * sg.ppm * (PPM - tax.ppm), PPM * PPM)
    assert abs((without.amount_minor - with_it.amount_minor) - fall) <= 1


# --- saved runs ----------------------------------------------------------------------------


def _used(stream: Stream) -> income.IncomeUsed:
    return income.IncomeUsed((income.StreamUsed(stream, Span(0, 8), Rate.zero()),), ())


def test_the_base_and_leases_round_trip_through_a_saved_run() -> None:
    stream = salary(lease(start_on=date(2027, 1, 1), end_on=date(2028, 3, 31)))
    payload = runs._income_payload(_used(stream))  # pyright: ignore[reportPrivateUsage]
    back = runs._income_from({"income": json.loads(json.dumps(payload))})  # pyright: ignore[reportPrivateUsage]
    assert back is not None and back.streams[0].stream == stream


def test_a_run_saved_before_the_setting_existed_reads_as_full_pay_with_no_leases() -> None:
    payload = runs._income_payload(_used(salary(lease())))  # pyright: ignore[reportPrivateUsage]
    for entry in payload["streams"]:
        entry.pop("sg_base")
        entry.pop("leases")
    back = runs._income_from({"income": payload})  # pyright: ignore[reportPrivateUsage]
    assert back is not None
    old = back.streams[0].stream
    assert (old.sg_base, old.leases) == (income.BEFORE_PACKAGING, ())
