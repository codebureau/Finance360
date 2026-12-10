"""The novated lease's pure rules (ADR-0037): the split check, one pay period's flow and the
remaining term. Unit tests on in-memory values, no database. Invented figures only.

Worked by hand: a fortnightly lease of 423.08 split 192.31 pre-tax and 230.77 post-tax adds up to
exactly the payment. A Salary of 120,000.00 gross and 91,000.00 take-home is 4,615.38 and 3,500.00
a fortnight (120,000.00 / 26 = 4,615.3846..., 91,000.00 / 26 = 3,500 exactly), so the balance
(tax and other) is 4,615.38 - 192.31 - 230.77 - 3,500.00 = 692.30.
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.projection import lease
from finance360.core.money import Money


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def figures(
    payment: int = 42308,
    pre: int = 19231,
    post: int = 23077,
    costs: int | None = 11000,
    frequency: str = "fortnightly",
) -> lease.LeaseFigures:
    return lease.LeaseFigures(
        frequency,
        aud(payment),
        aud(pre),
        aud(post),
        None if costs is None else aud(costs),
        date(2024, 11, 25),
        date(2028, 11, 24),
    )


def test_only_the_novated_lease_is_a_registered_kind() -> None:
    assert list(lease.KINDS) == ["novated_lease"]


def test_the_periods_in_a_year_are_those_of_the_pay_frequencies() -> None:
    assert lease.PERIODS_PER_YEAR == {"weekly": 52, "fortnightly": 26, "monthly": 12}


def test_a_split_that_adds_up_does_not_warn() -> None:
    assert lease.split_difference(figures()) == 0
    assert lease.warnings(figures()) == []


@pytest.mark.parametrize("gap", [-lease.LEASE_SPLIT_TOLERANCE, lease.LEASE_SPLIT_TOLERANCE])
def test_a_split_within_the_tolerance_does_not_warn(gap: int) -> None:
    assert lease.warnings(figures(pre=19231 + gap)) == []


@pytest.mark.parametrize(
    "gap", [-(lease.LEASE_SPLIT_TOLERANCE + 1), lease.LEASE_SPLIT_TOLERANCE + 1]
)
def test_a_split_beyond_the_tolerance_warns_and_says_by_how_much(gap: int) -> None:
    [warning] = lease.warnings(figures(pre=19231 + gap))
    assert f"{(lease.LEASE_SPLIT_TOLERANCE + 1) / 100:.2f}" in warning
    assert ("more" if gap > 0 else "less") + " than the payment" in warning
    assert "kept as you entered them" in warning


def test_running_costs_are_part_of_the_payment_so_more_than_it_warns() -> None:
    assert lease.warnings(figures(costs=42308)) == []
    [warning] = lease.warnings(figures(costs=42309))
    assert "part of it" in warning


def test_the_flow_balances_exactly_and_the_balance_is_tax_and_other() -> None:
    flow = lease.pay_flow("fortnightly", aud(12_000_000), aud(9_100_000), aud(19231), aud(23077))
    assert flow.gross == aud(461538)
    assert flow.take_home == aud(350000)
    assert flow.tax_and_other == aud(69230)
    assert flow.consistent
    assert (
        flow.gross.amount_minor
        - flow.pre_tax.amount_minor
        - flow.tax_and_other.amount_minor
        - flow.post_tax.amount_minor
        - flow.take_home.amount_minor
        == 0
    )


def test_a_take_home_above_pay_less_packaging_is_flagged_not_hidden() -> None:
    flow = lease.pay_flow("monthly", aud(6_000_000), aud(5_900_000), aud(50000), aud(30000))
    assert flow.tax_and_other == aud(500000 - 50000 - 30000 - 491667)
    assert flow.tax_and_other.amount_minor < 0
    assert not flow.consistent


@given(
    gross=st.integers(1, 5_000_000_000),
    take_home=st.integers(0, 5_000_000_000),
    pre=st.integers(0, 10_000_000),
    post=st.integers(0, 10_000_000),
    frequency=st.sampled_from(sorted(lease.PERIODS_PER_YEAR)),
)
def test_every_flow_adds_up_to_the_cent_in_integers(
    gross: int, take_home: int, pre: int, post: int, frequency: str
) -> None:
    """Whatever is entered, gross = pre-tax + balance + post-tax + take-home exactly, and every
    figure is a whole number of cents (Money holds nothing else)."""
    flow = lease.pay_flow(frequency, aud(gross), aud(take_home), aud(pre), aud(post))
    parts = (flow.pre_tax, flow.tax_and_other, flow.post_tax, flow.take_home)
    assert all(isinstance(m.amount_minor, int) for m in (flow.gross, *parts))
    assert sum(m.amount_minor for m in parts) == flow.gross.amount_minor
    # one period is the annual figure over the periods, rounded once
    periods = lease.PERIODS_PER_YEAR[frequency]
    assert abs(flow.gross.amount_minor * periods - gross) * 2 <= periods


@given(
    payment=st.integers(1, 10_000_000),
    pre=st.integers(0, 10_000_000),
    post=st.integers(0, 10_000_000),
)
def test_a_warning_never_changes_a_stated_figure(payment: int, pre: int, post: int) -> None:
    f = lease.LeaseFigures(
        "weekly", aud(payment), aud(pre), aud(post), None, date(2026, 1, 1), date(2029, 1, 1)
    )
    lease.warnings(f)
    assert (f.payment, f.pre_tax_portion, f.post_tax_portion) == (aud(payment), aud(pre), aud(post))
    assert (abs(lease.split_difference(f)) > lease.LEASE_SPLIT_TOLERANCE) == bool(lease.warnings(f))


@pytest.mark.parametrize(
    ("frequency", "start", "end", "expected"),
    [
        ("weekly", date(2026, 1, 1), date(2026, 1, 29), 4),
        ("weekly", date(2026, 1, 1), date(2026, 1, 28), 3),
        ("fortnightly", date(2026, 1, 1), date(2026, 1, 29), 2),
        ("fortnightly", date(2026, 1, 1), date(2026, 1, 28), 1),
        ("monthly", date(2026, 1, 31), date(2026, 3, 31), 2),
        ("monthly", date(2026, 1, 31), date(2026, 3, 30), 1),
        ("monthly", date(2026, 1, 15), date(2027, 1, 15), 12),
        ("weekly", date(2026, 1, 1), date(2026, 1, 1), 0),
        ("monthly", date(2026, 2, 1), date(2026, 1, 1), 0),
    ],
)
def test_whole_pay_periods_between_two_dates(
    frequency: str, start: date, end: date, expected: int
) -> None:
    assert lease.periods_between(frequency, start, end) == expected


def test_the_term_of_a_lease_in_force() -> None:
    t = lease.term("fortnightly", date(2024, 11, 25), date(2028, 11, 24), date(2026, 11, 24))
    assert t.state == "in_force"
    assert t.payments_total == (date(2028, 11, 24) - date(2024, 11, 25)).days // 14
    assert t.payments_left == (date(2028, 11, 24) - date(2026, 11, 24)).days // 14


def test_a_lease_not_started_has_all_its_payments_left_and_an_ended_one_has_none() -> None:
    before = lease.term("monthly", date(2027, 1, 1), date(2030, 1, 1), date(2026, 6, 1))
    assert (before.state, before.payments_left, before.payments_total) == ("not_started", 36, 36)
    after = lease.term("monthly", date(2020, 1, 1), date(2023, 1, 1), date(2026, 6, 1))
    assert (after.state, after.payments_left, after.payments_total) == ("ended", 0, 36)


def test_a_lease_without_both_dates_has_no_term() -> None:
    assert lease.term("weekly", None, date(2030, 1, 1), date(2026, 1, 1)).state == "undated"
