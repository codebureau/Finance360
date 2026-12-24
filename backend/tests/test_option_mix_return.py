"""The Option-mix return, the gap and the ``signed_percent`` column kind (ADR-0040). Unit tests,
no database. Golden figures are worked by hand in each test's comment, on invented statements."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.documents import matcher, registry
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.amounts import (
    has_figure,
    parse_percent,
    parse_signed_percent,
)
from finance360.capabilities.documents.checks import evaluate
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import load_profile
from finance360.capabilities.position import super_returns as own
from finance360.core.exposure import percent_string
from finance360.core.money import Money
from finance360.core.rate import PPM, Rate


def line(name: str, minor: int, published: int | None) -> own.OptionLine:
    return own.OptionLine(name, Money(minor, "AUD"), None if published is None else Rate(published))


# --- the Option-mix return --------------------------------------------------------------------


def test_golden_a_value_weighted_return_not_a_plain_average() -> None:
    # 600.00 at 10% and 200.00 at 2%: (60,000 x 100,000 + 20,000 x 20,000) / 80,000 = 8% (80,000
    # ppm). An unweighted mean of the two would be 6%.
    got = own.option_mix_return([line("A", 60_000, 100_000), line("B", 20_000, 20_000)])
    assert got == own.OptionMixReturn(Rate(80_000), None)


def test_golden_a_negative_published_return_and_the_one_rounding() -> None:
    # 100.00 at -3.25% and 300.00 at 1.1%: (10,000 x -32,500 + 30,000 x 11,000) / 40,000 = 125
    # ppm exactly.
    got = own.option_mix_return([line("A", 10_000, -32_500), line("B", 30_000, 11_000)])
    assert got.rate == Rate(125)
    # 1.00 at 1 ppm and 2.00 at 0 ppm: 100 / 300 = 0.33 ppm, which rounds to 0 (one rounding).
    assert own.option_mix_return([line("A", 100, 1), line("B", 200, 0)]).rate == Rate(0)
    # 1.00 at 1 ppm and 1.00 at 0 ppm: 100 / 200 = 0.5, a tie, to the even 0; 3 / 2 = 1.5 to 2.
    assert own.option_mix_return([line("A", 100, 1), line("B", 100, 0)]).rate == Rate(0)
    assert own.option_mix_return([line("A", 100, 3), line("B", 100, 0)]).rate == Rate(2)


def test_an_option_with_no_value_is_ignored_and_needs_no_published_return() -> None:
    got = own.option_mix_return([line("A", 50_000, 60_000), line("Empty", 0, None)])
    assert got == own.OptionMixReturn(Rate(60_000), None)


def test_a_valued_option_with_no_published_return_is_incomplete_and_named() -> None:
    got = own.option_mix_return(
        [line("A", 50_000, 60_000), line("B", 10_000, None), line("C", 5_000, None)]
    )
    assert got == own.OptionMixReturn(None, own.INCOMPLETE, ("B", "C"))
    # Never the mean of the others, and a stated zero is a return, not a missing one.
    assert own.option_mix_return([line("A", 100, 0)]).rate == Rate(0)


def test_no_option_lines_and_no_option_value_are_their_own_reasons() -> None:
    assert own.option_mix_return([]) == own.OptionMixReturn(None, own.NO_OPTIONS)
    zero = own.option_mix_return([line("A", 0, None), line("B", 0, 5_000)])
    assert zero == own.OptionMixReturn(None, own.NO_OPTION_VALUE)
    negative = own.option_mix_return([line("A", -100, 5_000), line("B", 50, 5_000)])
    assert negative.reason == own.NO_OPTION_VALUE


@given(
    parts=st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=10**12),
            st.integers(min_value=-PPM + 1, max_value=PPM),
        ),
        min_size=1,
        max_size=8,
    )
)
def test_the_weighted_return_lies_between_the_lowest_and_highest_published_return(
    parts: list[tuple[int, int]],
) -> None:
    got = own.option_mix_return([line(f"O{i}", v, p) for i, (v, p) in enumerate(parts)])
    assert got.rate is not None
    assert min(p for _, p in parts) <= got.rate.ppm <= max(p for _, p in parts)


# --- the gap ----------------------------------------------------------------------------------


def test_the_gap_is_own_minus_option_mix_and_needs_both() -> None:
    assert own.return_gap(Rate(85_848), Rate(68_651)) == 17_197
    assert own.return_gap(Rate(38_220), Rate(40_131)) == -1_911
    assert own.return_gap(None, Rate(1)) is None
    assert own.return_gap(Rate(1), None) is None


def test_the_gap_is_flagged_only_strictly_beyond_one_percentage_point() -> None:
    assert own.RETURN_GAP_TOLERANCE == Rate(10_000)
    assert not own.gap_flagged(None)
    assert not own.gap_flagged(0)
    assert not own.gap_flagged(9_999)
    assert not own.gap_flagged(10_000)  # exactly at the tolerance: not flagged
    assert own.gap_flagged(10_001)
    assert not own.gap_flagged(-10_000)
    assert own.gap_flagged(-10_001)


def test_the_usual_causes_are_one_list() -> None:
    assert len(own.GAP_CAUSES) == 4
    assert any("lump sum" in c for c in own.GAP_CAUSES)
    assert any("option switch" in c for c in own.GAP_CAUSES)


# --- the signed_percent column kind -----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("8.5", 85_000),
        ("8.5%", 85_000),
        ("-3.25", -32_500),
        ("-3.25 %", -32_500),
        ("\u22123.25", -32_500),  # a minus sign, as a statement may print it
        ("0", 0),
        ("-0.0001", -1),
        ("100", 1_000_000),
        ("-99.9999", -999_999),
        ("-100", r.OUT_OF_RANGE),  # a Rate is above -100%
        ("100.0001", r.OUT_OF_RANGE),
        ("-3.12345", r.TOO_PRECISE),
        ("12.34567", r.TOO_PRECISE),
        ("(3.25)", r.NOT_A_PERCENT),
        ("abc", r.NOT_A_PERCENT),
        ("", r.NOT_A_PERCENT),
        ("--3", r.NOT_A_PERCENT),
    ],
)
def test_signed_percent_edges(text: str, expected: object) -> None:
    assert parse_signed_percent(text) == expected


def test_percent_still_refuses_a_negative() -> None:
    assert parse_percent("-3.25") == r.NEGATIVE


@given(ppm=st.integers(min_value=-PPM + 1, max_value=PPM), suffix=st.sampled_from(["", "%"]))
def test_signed_percent_cells_parse_back_to_the_exact_parts_per_million(
    ppm: int, suffix: str
) -> None:
    assert parse_signed_percent(percent_string(ppm) + suffix) == ppm


def test_has_figure_knows_a_signed_percent() -> None:
    assert has_figure("-3.25", "signed_percent")
    assert has_figure("-3.123456", "signed_percent")  # a figure the target would refuse
    assert not has_figure("n/a", "signed_percent")


# --- a profile table reads a negative return --------------------------------------------------

TARGET = "test.statement"


def _target() -> registry.FillTarget:
    return registry.FillTarget(
        TARGET,
        "An invented statement",
        (registry.TargetField("as_at", "date"),),
        False,
        "tax_record",
        (
            registry.RowGroup(
                "options",
                "Options",
                (
                    registry.TargetColumn("name", "text", True),
                    registry.TargetColumn("published_return", "signed_percent", False),
                ),
                (),
            ),
        ),
    )


@pytest.fixture
def registered() -> Iterator[None]:
    registry.register_target(_target())
    yield
    registry.unregister_target(TARGET)


def _document(rows: list[tuple[str, str]]) -> Document:
    lines = [("Sample statement", ""), ("As at", "30 June 2026"), ("Option", "Return")]
    lines += rows
    lines += [("Total", "")]
    words: list[Word] = []
    for i, (left, right) in enumerate(lines):
        top = 20.0 * i
        for j, part in enumerate(left.split()):
            words.append(Word(part, 10 + 40 * j, 45 + 40 * j, top, top + 10))
        for j, part in enumerate(right.split()):
            words.append(Word(part, 300 + 40 * j, 335 + 40 * j, top, top + 10))
    return Document((Page(1, 600.0, 800.0, tuple(words)),), positional=True)


def test_a_profile_table_reads_a_negative_published_return_exactly(registered: None) -> None:
    profile = load_profile(
        {
            "key": "sample-statement",
            "version": 1,
            "title": "Sample",
            "target": TARGET,
            "claim": ["Sample statement"],
            "fields": [{"key": "as_at", "type": "date", "labels": ["As at"], "pair": "same_row"}],
            "tables": [
                {
                    "key": "options",
                    "end": ["Total"],
                    "columns": [
                        {"key": "name", "type": "text", "header": ["Option"]},
                        {"key": "published_return", "type": "signed_percent", "header": ["Return"]},
                    ],
                }
            ],
        }
    )
    registry.register(profile)
    try:
        reading = evaluate(
            profile,
            matcher.match(
                _document([("Growth", "-3.25%"), ("Balanced", "5.1"), ("Cash", "1.23456")]), profile
            ),
            target=_target(),
        )
    finally:
        registry.unregister(profile.key)
    cells = [row.cells[1] for row in reading.tables[0].rows]
    assert [(c.found, c.value, c.reason) for c in cells] == [
        (True, -32_500, None),
        (True, 51_000, None),
        (False, None, r.TOO_PRECISE),
    ]
