"""A Member's age in whole years on a date (ADR-0015): the one rule, shared.

A birthday counts from the day it falls. A date of birth on 29 February falls on 28 February in a
year that has none, so ``anniversary`` serves both a birthday and the anniversary of an as-at date
(where each Projection year starts).
"""

from __future__ import annotations

from datetime import date


def anniversary(day: date, year: int) -> date:
    """``day`` moved to ``year``; 29 February becomes 28 February in a year without one."""
    try:
        return day.replace(year=year)
    except ValueError:
        return date(year, 2, 28)


def age_on(born_on: date, on: date) -> int:
    """Whole years from ``born_on`` to ``on`` (a birthday counts from the day it falls)."""
    return on.year - born_on.year - (1 if on < anniversary(born_on, on.year) else 0)
