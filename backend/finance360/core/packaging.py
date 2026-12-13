"""Salary packaging as pure rules shared by Tax and the projection (ADR-0037 section 2).

It lives in ``core`` for the reason ``income_types`` does: the lease's pay-period table and its
annualisation are used by Tax (the prefill and the Income reconciliation) and by the projection's
lease rules, and Tax cannot import projection, which sits above it (ADR-0019 section 1). No I/O.

A lease's per-period portion becomes a figure for one financial year as ``portion x periods in a
year``, scaled by the days the lease is in force over the days in the year, **rounded once** with
``core.money.scale`` (never per period, never twice). A part-year lease needs no special case: it is
simply fewer days.
"""

from __future__ import annotations

from datetime import date

from finance360.core.money import Money, scale

#: ``frequency -> pay periods in a year`` (the periods a lease is deducted in).
PERIODS_PER_YEAR: dict[str, int] = {"weekly": 52, "fortnightly": 26, "monthly": 12}


def fy_bounds(financial_year: int) -> tuple[date, date]:
    """First and last day of the financial year ending 30 June ``financial_year``."""
    return date(financial_year - 1, 7, 1), date(financial_year, 6, 30)


def days_in_year(financial_year: int) -> int:
    """Days in the financial year (366 when it contains 29 February)."""
    first, last = fy_bounds(financial_year)
    return (last - first).days + 1


def fbt_year_bounds(financial_year: int) -> tuple[date, date]:
    """First and last day of the FBT year **ending in** the financial year ending 30 June
    ``financial_year``: 1 April to 31 March (ADR-0037 section 4). Structural, not a Rule figure."""
    return date(financial_year - 1, 4, 1), date(financial_year, 3, 31)


def days_between(first: date, last: date, *spans: tuple[date | None, date | None]) -> int:
    """Days from ``first`` to ``last`` (both inclusive) on which every given span is in force.
    A missing date is open on that side."""
    start, end = first, last
    for span_start, span_end in spans:
        if span_start is not None:
            start = max(start, span_start)
        if span_end is not None:
            end = min(end, span_end)
    return max(0, (end - start).days + 1)


def days_in_force(financial_year: int, *spans: tuple[date | None, date | None]) -> int:
    """Days of the financial year on which every given ``(start_on, end_on)`` span is in force.

    A missing date is open on that side. The spans are the lease's and its Salary's own, so a lease
    packaged from a Salary that ends mid-year stops with it.
    """
    return days_between(*fy_bounds(financial_year), *spans)


def annual_amount(per_period: Money, frequency: str, days: int, year_days: int) -> Money:
    """``per_period`` for the part of the year in force: periods in a year, then days over the
    year's days, as one rounded step."""
    return scale(per_period, PERIODS_PER_YEAR[frequency] * days, year_days)
