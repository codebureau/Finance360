"""The novated lease in the Tax estimate's prefill and the Income reconciliation (ADR-0037
sections 2 and 3, issue #171): pure logic, no database. Every figure is invented.

Goldens: a fortnightly lease of 192.31 pre-tax and 230.77 post-tax is 26 periods a year, so
500,006 and 600,002 minor units over a whole year, and 247,948 and 297,535 for the 181 days from
1 January to 30 June 2026 (rounded once, with ``core.money.scale``).
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.tax import prefill, reconcile
from finance360.capabilities.tax.prefill import LeaseFacts, StreamFacts
from finance360.core import packaging
from finance360.core.money import Money
from finance360.core.rate import PPM

ALEX, JORDAN = 1, 2
GROSS = 120_000_00
FY = 2026


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def a_lease(
    name: str = "Sample lease",
    frequency: str = "fortnightly",
    pre_tax: int = 192_31,
    post_tax: int = 230_77,
    start_on: date | None = date(2024, 11, 25),
    end_on: date | None = date(2028, 11, 24),
) -> LeaseFacts:
    return LeaseFacts(name, frequency, aud(pre_tax), aud(post_tax), start_on, end_on)


def a_stream(
    leases: tuple[LeaseFacts, ...] = (),
    gross: int = GROSS,
    start_on: date | None = None,
    end_on: date | None = None,
    take_home: int | None = 91_000_00,
) -> StreamFacts:
    return StreamFacts(
        1,
        "Alex salary",
        "salary",
        aud(gross),
        ((ALEX, 10000),),
        start_on,
        end_on,
        False,
        leases,
        None if take_home is None else aud(take_home),
    )


# --- core.packaging -----------------------------------------------------------------------------


def test_days_in_force_is_the_overlap_of_every_span_with_the_year() -> None:
    assert packaging.days_in_force(FY) == 365
    assert packaging.days_in_force(FY, (date(2026, 1, 1), None)) == 181
    assert packaging.days_in_force(FY, (date(2026, 1, 1), None), (None, date(2026, 3, 31))) == 90
    assert packaging.days_in_force(FY, (date(2026, 7, 1), None)) == 0  # after the year
    assert packaging.days_in_force(2024, (None, None)) == 366  # a leap year


def test_annual_amount_is_one_rounded_step_golden() -> None:
    whole = packaging.annual_amount(aud(192_31), "fortnightly", 365, 365)
    part = packaging.annual_amount(aud(192_31), "fortnightly", 181, 365)
    assert whole == aud(500_006)
    assert part == aud(247_948)  # 19231 x 26 x 181 / 365, rounded once
    assert packaging.annual_amount(aud(100_00), "monthly", 365, 365) == aud(1_200_00)
    assert packaging.annual_amount(aud(100_00), "weekly", 365, 365) == aud(5_200_00)


# --- the prefill: salary netted of the pre-tax portion ------------------------------------------


def test_the_salary_prefill_is_gross_less_the_pre_tax_portion_for_the_whole_year() -> None:
    lines = prefill.forecast([a_stream((a_lease(),))], FY, [ALEX])
    salary = next(line for line in lines if line.label == "salary")
    assert salary.amount == aud(GROSS - 500_006)  # 114,999.94
    assert salary.source == prefill.SOURCE_LEASE and salary.status == prefill.COUNTED
    # traceable: the text names the lease, both portions, the periods and the days
    assert "Sample lease" in salary.text and "$192.31" in salary.text
    assert "26 periods a year" in salary.text and "365 of 365 days" in salary.text
    assert "$5,000.06" in salary.text and "less pre-tax packaging" in salary.text


def test_golden_a_part_year_lease_scales_by_the_days_in_force() -> None:
    lease = a_lease(start_on=date(2026, 1, 1), end_on=date(2028, 11, 24))
    lines = prefill.forecast([a_stream((lease,))], FY, [ALEX])
    salary = next(line for line in lines if line.label == "salary")
    post = next(line for line in lines if line.label == prefill.POST_TAX_LABEL)
    assert salary.amount == aud(GROSS - 247_948)  # 119,752.52: 181 of 365 days of the lease
    assert "181 of 365 days" in salary.text
    assert post.amount == aud(297_535)  # the post-tax portion, same scaling
    assert post.source == prefill.SOURCE_LEASE and post.status == prefill.COUNTED


def test_a_lease_that_ends_in_the_year_and_a_stream_part_way_scale_together() -> None:
    # the lease ends 31 March (90 days from 1 Jan); the stream starts 1 January too (181 days)
    lease = a_lease(start_on=date(2025, 1, 1), end_on=date(2026, 3, 31))
    stream = a_stream((lease,), start_on=date(2026, 1, 1))
    salary = next(line for line in prefill.forecast([stream], FY, [ALEX]) if line.label == "salary")
    pre = packaging.annual_amount(aud(192_31), "fortnightly", 90, 365)
    gross = Money(round(GROSS * 181 / 365), "AUD")
    assert salary.amount == gross - pre


def test_a_lease_not_in_force_in_the_year_changes_nothing() -> None:
    later = a_lease(start_on=date(2026, 7, 1), end_on=date(2029, 6, 30))
    lines = prefill.forecast([a_stream((later,))], FY, [ALEX])
    assert [line.label for line in lines] == ["salary"]
    assert lines[0].amount == aud(GROSS) and lines[0].source == prefill.SOURCE_STREAM
    assert "less pre-tax" not in lines[0].text


def test_no_lease_leaves_the_prefill_exactly_as_it_was() -> None:
    (line,) = prefill.forecast([a_stream()], FY, [ALEX])
    assert line.amount == aud(GROSS) and line.source == prefill.SOURCE_STREAM
    assert line.text == "Income stream 'Alex salary': stated annual amount $120,000.00"


def test_packaging_more_than_the_pay_floors_the_salary_at_nil_and_says_so() -> None:
    (line, *_) = prefill.forecast([a_stream((a_lease(),), gross=1_000_00)], FY, [ALEX])
    assert line.amount == aud(0)
    assert "shown as nil" in line.text


def test_two_leases_on_one_salary_add_each_rounded_once() -> None:
    first = a_lease("First", pre_tax=100_00, post_tax=0)
    second = a_lease("Second", frequency="monthly", pre_tax=200_00, post_tax=50_00)
    lines = prefill.forecast([a_stream((first, second))], FY, [ALEX])
    salary = next(line for line in lines if line.label == "salary")
    assert salary.amount == aud(GROSS - 2_600_00 - 2_400_00)  # 26 x 100.00 and 12 x 200.00
    post = next(line for line in lines if line.label == prefill.POST_TAX_LABEL)
    assert post.amount == aud(600_00)  # 12 x 50.00


# --- Records win per Member and year ------------------------------------------------------------


def test_an_income_statement_for_the_member_means_no_lease_line_counts_but_each_is_listed() -> None:
    lines = prefill.forecast([a_stream((a_lease(),))], FY, [ALEX])
    # the statement feeds the salary and post-tax labels, but the rule holds with no label held too
    decided = prefill.decide(lines, recorded=[], statement_members=[ALEX])
    assert {line.status for line in decided} == {prefill.RECORDS_WIN}
    assert prefill.totals(decided) == {}
    for line in decided:
        assert line.amount == aud(0)
        assert "income statement is recorded" in line.text and "the lease is not used" in line.text
    salary = next(line for line in decided if line.label == "salary")
    assert "less pre-tax packaging $5,000.06" in salary.text  # the lease is still listed


def test_a_statement_for_another_member_does_not_suppress_this_members_lease() -> None:
    lines = prefill.forecast([a_stream((a_lease(),))], FY, [ALEX])
    decided = prefill.decide(lines, [], statement_members=[JORDAN])
    assert prefill.totals(decided) == {
        (ALEX, "salary"): aud(GROSS - 500_006),
        (ALEX, prefill.POST_TAX_LABEL): aud(600_002),
    }


def test_the_unit_is_the_member_not_the_label() -> None:
    """A stream line with no lease stays label by label; a statement alone does not stop it."""
    plain = prefill.forecast([a_stream()], FY, [ALEX])
    assert prefill.totals(prefill.decide(plain, [], statement_members=[ALEX])) == {
        (ALEX, "salary"): aud(GROSS)
    }


# --- year_pay (what the reconciliation models) ---------------------------------------------------


def test_year_pay_scales_gross_and_take_home_and_carries_both_portions() -> None:
    pay = prefill.year_pay(a_stream((a_lease(),)), FY)
    assert pay is not None
    assert (pay.gross, pay.take_home) == (aud(GROSS), aud(91_000_00))
    assert (pay.pre_tax, pay.post_tax) == (aud(500_006), aud(600_002))
    assert prefill.year_pay(a_stream(), FY) is None  # no lease: nothing to model
    assert prefill.year_pay(a_stream((a_lease(),), take_home=None), FY) is not None


# --- the reconciliation -------------------------------------------------------------------------


def totals(**figures: int) -> dict[str, Money]:
    return {label: aud(minor) for label, minor in figures.items()}


def test_golden_the_package_gains_a_packaging_slice_and_still_balances() -> None:
    """Gross 120,000.00 (after packaging) + 5,000.00 packaging + 14,400.00 super = 139,400.00."""
    result = reconcile.reconcile(
        totals(
            salary=120_000_00,
            pre_tax_packaging=5_000_00,
            employer_super=14_400_00,
            tax_withheld=28_500_00,
            novated_lease_post_tax=6_000_00,
            payroll_other_deductions=1_200_00,
            net_pay_received=84_100_00,
        )
    )
    assert result.total_pay == aud(125_000_00)
    assert result.package == aud(139_400_00)
    amounts = {s.key: s.amount for s in result.slices}
    assert amounts["packaging"] == aud(5_000_00) and amounts["lease"] == aud(6_000_00)
    assert [s.key for s in result.slices] == [
        "tax",
        "super",
        "packaging",
        "lease",
        "other",
        "take_home",
        "unreconciled",
    ]
    assert result.unreconciled == aud(200_00)  # unchanged by the packaging that is on both sides
    assert sum(s.share_ppm or 0 for s in result.slices) == PPM


def test_without_packaging_the_slices_are_what_they_always_were() -> None:
    result = reconcile.reconcile(totals(salary=100_000_00, employer_super=12_000_00))
    assert "packaging" not in {s.key for s in result.slices}
    assert result.package == aud(112_000_00) and result.pre_tax_packaging == aud(0)


amounts = st.integers(min_value=0, max_value=10**11)


@given(
    gross=amounts,
    packaging_amount=amounts,
    super_=amounts,
    tax=amounts,
    lease=amounts,
    other=amounts,
    net=amounts,
)
def test_the_reconciliation_always_balances_to_the_cent(
    gross: int, packaging_amount: int, super_: int, tax: int, lease: int, other: int, net: int
) -> None:
    result = reconcile.reconcile(
        totals(
            salary=gross,
            pre_tax_packaging=packaging_amount,
            employer_super=super_,
            tax_withheld=tax,
            novated_lease_post_tax=lease,
            payroll_other_deductions=other,
            net_pay_received=net,
        )
    )
    parts = sum(s.amount.amount_minor for s in result.slices if s.key != reconcile.UNRECONCILED)
    # package = the slices + Unreconciled, signed, to the cent, whether or not the gap is drawn
    assert result.package.amount_minor == parts + result.unreconciled.amount_minor
    assert result.package.amount_minor == gross + packaging_amount + super_
    assert result.total_pay.amount_minor == gross + packaging_amount
    drawn = sum(s.share_ppm or 0 for s in result.slices)
    assert drawn in (0, PPM)


# --- the modelled take-home ---------------------------------------------------------------------


def test_golden_modelled_take_home_and_both_differences_are_signed() -> None:
    m = reconcile.model_pay(
        ALEX,
        total_pay=aud(120_000_00),
        pre_tax=aud(5_000_06),
        post_tax=aud(6_000_02),
        tax=aud(27_588_00),
        tax_note="",
        entered_take_home=aud(91_000_00),
        net_pay_received=aud(84_100_00),
    )
    assert m.taxable_salary == aud(114_999_94)
    assert m.take_home == aud(81_411_92)  # 114,999.94 - 27,588.00 - 6,000.02
    assert m.unreconciled_vs_received == aud(2_688_08)  # 84,100.00 - 81,411.92
    assert m.unreconciled_vs_entered == aud(9_588_08)
    # received less than modelled is negative, never hidden
    low = reconcile.model_pay(ALEX, aud(1000), aud(0), aud(0), aud(100), "", None, aud(500))
    assert low.unreconciled_vs_received == aud(-400) and low.unreconciled_vs_entered is None


def test_without_tax_nothing_is_modelled_and_the_note_stays() -> None:
    m = reconcile.model_pay(ALEX, aud(1000), aud(0), aud(0), None, "No Rule pack.", aud(5), aud(5))
    assert m.take_home is None and m.tax_note == "No Rule pack."
    assert m.unreconciled_vs_received is None and m.unreconciled_vs_entered is None


@given(
    total=amounts,
    pre=amounts,
    post=amounts,
    tax=amounts,
    entered=amounts,
    received=amounts,
)
def test_the_modelled_flow_adds_up_exactly(
    total: int, pre: int, post: int, tax: int, entered: int, received: int
) -> None:
    m = reconcile.model_pay(
        ALEX, aud(total), aud(pre), aud(post), aud(tax), "", aud(entered), aud(received)
    )
    assert m.take_home is not None
    taxable = max(total - pre, 0)
    assert m.take_home.amount_minor == taxable - tax - post
    assert m.unreconciled_vs_received == aud(received) - m.take_home
    assert m.unreconciled_vs_entered == aud(entered) - m.take_home


@pytest.mark.parametrize("frequency", sorted(packaging.PERIODS_PER_YEAR))
def test_every_frequency_scales_a_whole_year_to_its_periods(frequency: str) -> None:
    periods = packaging.PERIODS_PER_YEAR[frequency]
    assert packaging.annual_amount(aud(1_00), frequency, 365, 365) == aud(periods * 1_00)


# --- the income statement Record gains the pre-tax packaging figure -----------------------------


def _statement(**extra: object) -> object:
    from finance360.capabilities.tax.record_types import income_statement

    body: dict[str, object] = {
        "gross_payments": {"minor": 120_000_00, "ccy": "AUD"},
        "tax_withheld": {"minor": 28_500_00, "ccy": "AUD"},
        "employer_super": {"minor": 14_400_00, "ccy": "AUD"},
    }
    body.update(extra)
    return income_statement.parse(body)


def test_pre_tax_packaging_feeds_its_memo_label_only_when_stated() -> None:
    from finance360.capabilities.tax.record_types import income_statement
    from finance360.capabilities.tax.record_types.base import Record

    def labels_of(value: object) -> dict[str, Money]:
        record = Record(1, ALEX, "income_statement", date(2025, 7, 1), date(2026, 6, 30), value)
        return {c.label: c.value for c in income_statement.contributions(record, FY, None)}  # type: ignore[arg-type]

    stated = labels_of(_statement(pre_tax_packaging={"minor": 5_000_00, "ccy": "AUD"}))
    assert stated["pre_tax_packaging"] == aud(5_000_00)
    assert "pre_tax_packaging" not in labels_of(_statement())  # an older statement adds nothing
    # it survives the payload round trip
    value = _statement(pre_tax_packaging={"minor": 5_000_00, "ccy": "AUD"})
    assert income_statement.parse(income_statement.to_payload(value)) == value  # type: ignore[arg-type]
