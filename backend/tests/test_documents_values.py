"""Cell and field values (ADR-0034 section 2): exact money, decimals and percents, and dates.

Hypothesis proves the round trip: a figure printed in any of the forms a statement uses parses
back to exactly the same integer, with no float anywhere.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.amounts import (
    MAX_PERCENT_PPM,
    parse_decimal,
    parse_money,
    parse_percent,
)
from finance360.capabilities.documents.checks import parse_date, parse_fy
from finance360.core.exposure import percent_string
from finance360.core.money import Money


def grouped(whole: int) -> str:
    return f"{whole:,}"


@given(minor=st.integers(min_value=0, max_value=10**15), dollar=st.booleans(), comma=st.booleans())
def test_money_cells_parse_back_to_the_exact_minor_units(
    minor: int, dollar: bool, comma: bool
) -> None:
    whole, cents = divmod(minor, 100)
    text = f"{'$' if dollar else ''}{grouped(whole) if comma else whole}.{cents:02d}"
    assert parse_money(text) == Money(minor, "AUD")


@given(
    units=st.integers(min_value=0, max_value=10**15),
    places=st.integers(min_value=0, max_value=6),
    comma=st.booleans(),
)
def test_decimal_cells_parse_back_to_the_exact_decimal(
    units: int, places: int, comma: bool
) -> None:
    exact = Decimal(units).scaleb(-places)
    whole, _, frac = format(exact, "f").partition(".")
    text = (grouped(int(whole)) if comma else whole) + (f".{frac}" if frac else "")
    parsed = parse_decimal(text, scale=6)
    assert isinstance(parsed, Decimal) and parsed == exact
    assert -parsed.as_tuple().exponent == places  # type: ignore[operator]  # no digit gained or lost


@given(
    ppm=st.integers(min_value=0, max_value=MAX_PERCENT_PPM), suffix=st.sampled_from(["", "%", " %"])
)
def test_percent_cells_parse_back_to_the_exact_parts_per_million(ppm: int, suffix: str) -> None:
    assert parse_percent(percent_string(ppm) + suffix) == ppm


@given(places=st.integers(min_value=7, max_value=12))
def test_a_decimal_with_more_places_than_the_scale_is_too_precise_never_rounded(
    places: int,
) -> None:
    assert parse_decimal("1." + "5" * places, scale=6) == r.TOO_PRECISE


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("62.5", 625_000),
        ("62.5%", 625_000),
        ("62.5 %", 625_000),
        ("0", 0),
        ("0%", 0),
        ("100", 1_000_000),
        ("0.0001", 1),
        ("33.3333", 333_333),
        ("100.0000", 1_000_000),
        ("100.0001", r.OUT_OF_RANGE),
        ("100.5", r.OUT_OF_RANGE),
        ("12.34567", r.TOO_PRECISE),
        ("-5", r.NEGATIVE),
        ("(5)", r.NEGATIVE),
        ("abc", r.NOT_A_PERCENT),
        ("", r.NOT_A_PERCENT),
        ("5 per cent", r.NOT_A_PERCENT),
    ],
)
def test_percent_edges(text: str, expected: object) -> None:
    assert parse_percent(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234.5", Decimal("1234.5")),
        ("$2.569778", Decimal("2.569778")),
        ("0", Decimal(0)),
        ("1,23.4", r.NOT_A_NUMBER),
        ("1.2.3", r.NOT_A_NUMBER),
        ("-3", r.NEGATIVE),
        ("n/a", r.NOT_A_NUMBER),
        ("", r.NOT_A_NUMBER),
    ],
)
def test_decimal_edges(text: str, expected: object) -> None:
    assert parse_decimal(text, scale=6) == expected


def test_a_decimal_with_no_scale_declared_takes_any_number_of_places() -> None:
    assert parse_decimal("1.1234567890") == Decimal("1.1234567890")


# --- the period: wordings pinned (ADR-0034 section 2) -----


@pytest.mark.parametrize(
    ("text", "year"),
    [
        ("Year ended 30 June 2026", 2026),
        ("1 July 2025 to 30 June 2026", 2026),
        ("01/07/2025 - 30/06/2026", 2026),
        ("2025-26", 2026),
        ("2025-2026", 2026),
        ("30/06/2026", 2026),
        ("2026-06-30", 2026),
        ("31 December 2025", 2026),
        ("2026", None),  # a bare year is ambiguous (a period end versus a date)
        ("30 June", None),
        ("June 2026", None),
        ("no date here", None),
    ],
)
def test_the_financial_year_wordings_a_statement_uses(text: str, year: int | None) -> None:
    assert parse_fy(text) == year


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("30/06/2026", date(2026, 6, 30)),
        ("2026-06-30", date(2026, 6, 30)),
        ("30 June 2026", date(2026, 6, 30)),
        ("Prices as at 5 Jan 2026.", date(2026, 1, 5)),
        ("1 July 2025 to 30 June 2026", date(2026, 6, 30)),  # the last date in the text
        ("31/02/2026", None),  # impossible
        ("2026-13-01", None),
        ("June 2026", None),  # a month with no day
        ("2026", None),
        ("", None),
    ],
)
def test_a_date_is_the_last_date_in_the_text_as_an_exact_calendar_date(
    text: str, expected: date | None
) -> None:
    assert parse_date(text) == expected
