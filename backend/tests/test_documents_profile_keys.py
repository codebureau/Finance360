"""The four profile keys of ADR-0035 (issue #148), on in-memory Documents: ``skip`` on a table
column, ``printed_negative`` and ``nth`` on a money field, and the ``in_sentence`` pair. Plus the
row rule (a Line is a row only when a figure sits in a figure column) and the new reason codes.

Every value is invented. No database: a profile and a Document in, a Reading out.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.documents import loader, matcher
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.checks import evaluate
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import (
    PAIRS,
    ProfileError,
    load_profile,
    to_json,
)
from finance360.core.money import BASE_CURRENCY, Money


def field(key: str, labels: list[str], **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": "money", "labels": labels, "pair": "same_row", **extra}


def spec(*fields: dict[str, Any], tables: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": "sample",
        "version": 1,
        "title": "Sample",
        "target": "sample.form",
        "claim": ["Sample statement"],
        "fields": list(fields),
    }
    if tables is not None:
        out["tables"] = tables
    return out


def read_text(text: str, *fields: dict[str, Any]) -> r.Reading:
    profile = load_profile(spec(*fields))
    return evaluate(profile, matcher.match(loader.load_text("Sample statement\n" + text), profile))


def aud(minor: int) -> Money:
    return Money(minor, BASE_CURRENCY)


def value(reading: r.Reading, key: str) -> object:
    return next(f.value for f in reading.found if f.key == key)


def reason(reading: r.Reading, key: str) -> str:
    return next(n.reason for n in reading.not_found if n.key == key)


# --- nth ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("nth", "minor"), [(1, 45_000), (2, 6_750), (3, 38_250)])
def test_nth_takes_that_figure_after_the_label(nth: int, minor: int) -> None:
    reading = read_text(
        "Fees summary $450.00 $67.50 $382.50\n", field("fee", ["Fees summary"], nth=nth)
    )
    assert value(reading, "fee") == aud(minor)


def test_nth_skips_words_that_are_not_figures_and_joins_a_lone_prefix() -> None:
    reading = read_text(
        "Fees summary n/a $ 450.00 see note $ 67.50\n", field("fee", ["Fees summary"], nth=2)
    )
    assert value(reading, "fee") == aud(6_750)


def test_fewer_figures_than_nth_is_too_few_figures_and_left_to_type() -> None:
    reading = read_text("Fees summary $450.00 $67.50\n", field("fee", ["Fees summary"], nth=3))
    assert reason(reading, "fee") == r.TOO_FEW_FIGURES
    assert not reading.found


def test_a_label_with_words_but_no_figure_is_too_few_figures_not_no_value() -> None:
    reading = read_text("Fees summary none this year\n", field("fee", ["Fees summary"], nth=1))
    assert reason(reading, "fee") == r.TOO_FEW_FIGURES


def test_a_label_with_nothing_beside_it_is_still_no_value() -> None:
    reading = read_text("Fees summary\n", field("fee", ["Fees summary"], nth=1))
    assert reason(reading, "fee") == r.NO_VALUE


def test_nth_also_works_on_the_next_line() -> None:
    reading = read_text(
        "Fees summary\n$450.00 $67.50\n", field("fee", ["Fees summary"], nth=2, pair="next_line")
    )
    assert value(reading, "fee") == aud(6_750)


def test_without_nth_the_first_word_is_taken_exactly_as_before() -> None:
    reading = read_text("Fees summary n/a $450.00\n", field("fee", ["Fees summary"]))
    assert reason(reading, "fee") == r.NOT_AN_AMOUNT


def test_nth_picks_the_nth_figure_on_each_row_before_rows_are_added() -> None:
    reading = read_text(
        "Fee $1.00 $9.00\nFee $2.00 $9.00\n", field("fee", ["Fee"], nth=1, repeats=True)
    )
    assert value(reading, "fee") == aud(300)


# --- printed_negative ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "minor"),
    [("-$1,234.56", 123_456), ("($1,234.56)", 123_456), ("-1,234.56", 123_456), ("-0.00", 0)],
)
def test_printed_negative_stores_the_absolute_value(printed: str, minor: int) -> None:
    reading = read_text(
        f"Withdrawals {printed}\n", field("w", ["Withdrawals"], printed_negative=True)
    )
    assert value(reading, "w") == aud(minor)


def test_printed_negative_reads_a_printed_zero_as_zero() -> None:
    reading = read_text("Withdrawals $0.00\n", field("w", ["Withdrawals"], printed_negative=True))
    assert value(reading, "w") == aud(0)


def test_printed_negative_fails_a_positive_print_and_leaves_it_to_type() -> None:
    reading = read_text("Withdrawals $1.00\n", field("w", ["Withdrawals"], printed_negative=True))
    assert reason(reading, "w") == r.NOT_NEGATIVE
    assert not reading.found


def test_a_negative_print_without_the_key_is_still_refused() -> None:
    reading = read_text("Withdrawals -$1.00\n", field("w", ["Withdrawals"]))
    assert reason(reading, "w") == r.NEGATIVE


def test_sums_see_the_stored_positive_amount() -> None:
    profile = load_profile(
        {
            **spec(
                field("opening", ["Opening"]),
                field("w", ["Withdrawals"], printed_negative=True),
                field("closing", ["Closing"]),
            ),
            "sums": [{"total": "closing", "plus": ["opening"], "minus": ["w"]}],
        }
    )
    doc = loader.load_text(
        "Sample statement\nOpening $100.00\nWithdrawals -$30.00\nClosing $70.00\n"
    )
    [check] = evaluate(profile, matcher.match(doc, profile)).checks
    assert check.status == r.AGREE


def test_printed_negative_flips_each_repeated_row_before_adding() -> None:
    reading = read_text(
        "Fee -$1.00\nFee -$2.00\n", field("fee", ["Fee"], printed_negative=True, repeats=True)
    )
    assert value(reading, "fee") == aud(300)
    [fee] = reading.found
    assert [p.value for p in fee.parts] == [aud(100), aud(200)]


def test_printed_negative_combines_with_nth() -> None:
    reading = read_text(
        "Contributions $6,000.00 -$900.00 $5,100.00\n",
        field("tax", ["Contributions"], nth=2, printed_negative=True),
    )
    assert value(reading, "tax") == aud(90_000)


@given(minor=st.integers(min_value=0, max_value=10**12))
def test_property_printed_negative_stores_exactly_the_absolute_value(minor: int) -> None:
    printed = f"-${minor // 100:,}.{minor % 100:02d}"
    reading = read_text(f"Total {printed}\n", field("t", ["Total"], printed_negative=True))
    assert value(reading, "t") == aud(minor)
    assert abs(value(reading, "t").amount_minor) == minor  # type: ignore[attr-defined]


@given(minor=st.integers(min_value=1, max_value=10**12))
def test_property_a_printed_positive_is_never_stored(minor: int) -> None:
    printed = f"${minor // 100:,}.{minor % 100:02d}"
    reading = read_text(f"Total {printed}\n", field("t", ["Total"], printed_negative=True))
    assert not reading.found
    assert reason(reading, "t") == r.NOT_NEGATIVE


# --- in_sentence --------------------------------------------------------------------------------

SENTENCE = field("conc", ["The total concessional contributions received"], pair="in_sentence")


def test_in_sentence_reads_an_amount_wrapped_to_the_next_line_with_its_full_stop() -> None:
    reading = read_text(
        "The total concessional contributions received in the year were\n"
        "a total of $12,345.67. Keep this for your records.\n",
        SENTENCE,
    )
    assert value(reading, "conc") == aud(1_234_567)


def test_in_sentence_reads_an_amount_on_the_labels_own_line() -> None:
    reading = read_text(
        "The total concessional contributions received were $9.50, as stated.\nNext line $1.00\n",
        SENTENCE,
    )
    assert value(reading, "conc") == aud(950)


@pytest.mark.parametrize("mark", [".", ",", ";"])
def test_in_sentence_drops_one_trailing_mark(mark: str) -> None:
    reading = read_text(
        f"The total concessional contributions received\nwere $5.00{mark}\n", SENTENCE
    )
    assert value(reading, "conc") == aud(500)


def test_in_sentence_drops_only_one_mark_and_leaves_a_bracketed_negative() -> None:
    reading = read_text("The total concessional contributions received\nwere $5.00..\n", SENTENCE)
    assert reason(reading, "conc") == r.NO_VALUE
    bracket = read_text(
        "The total concessional contributions received\nwere (5.00)\n",
        {**SENTENCE, "negative_ok": True},
    )
    assert value(bracket, "conc") == aud(-500)


def test_in_sentence_looks_no_further_than_the_next_line() -> None:
    reading = read_text(
        "The total concessional contributions received\nwere not stated\nit was $5.00\n", SENTENCE
    )
    assert reason(reading, "conc") == r.NO_VALUE


def test_in_sentence_takes_the_nth_figure_in_the_window() -> None:
    reading = read_text(
        "The total concessional contributions received were $5.00 of\n$7.00 and $9.00.\n",
        {**SENTENCE, "nth": 3},
    )
    assert value(reading, "conc") == aud(900)
    short = read_text(
        "The total concessional contributions received were $5.00 of\n$7.00.\n",
        {**SENTENCE, "nth": 3},
    )
    assert reason(short, "conc") == r.TOO_FEW_FIGURES


def test_in_sentence_still_needs_the_label_to_start_its_line() -> None:
    reading = read_text(
        "Note: the total concessional contributions received were $5.00.\n", SENTENCE
    )
    assert reason(reading, "conc") == r.LABEL_NOT_FOUND


def test_in_sentence_combines_with_printed_negative() -> None:
    reading = read_text(
        "The total concessional contributions received\nwere -$5.00.\n",
        {**SENTENCE, "printed_negative": True},
    )
    assert value(reading, "conc") == aud(500)


# --- the profile: shapes, defaults, errors, round trip --------------------------------------------


def test_every_key_absent_reads_as_before_and_round_trips() -> None:
    profile = load_profile(spec(field("a", ["A"])))
    [f] = profile.fields
    assert (f.printed_negative, f.nth) == (False, None)
    assert "nth" not in to_json(profile)["fields"][0]
    assert load_profile(to_json(profile)) == profile


def test_the_new_keys_round_trip_through_to_json() -> None:
    column = {"key": "future", "skip": True, "header": ["Future %"]}
    table = {
        "key": "options",
        "end": ["Total"],
        "columns": [{"key": "value", "type": "money", "header": ["Value"]}, column],
    }
    profile = load_profile(
        spec(
            field("a", ["A"], printed_negative=True, nth=2),
            field("b", ["B"], pair="in_sentence"),
            tables=[table],
        )
    )
    again = load_profile(to_json(profile))
    assert again == profile
    assert to_json(profile)["tables"][0]["columns"][1] == column
    assert "type" not in to_json(profile)["tables"][0]["columns"][1]


def test_in_sentence_is_a_pair_the_schema_offers() -> None:
    assert PAIRS == ("same_row", "next_line", "in_sentence")


@pytest.mark.parametrize(
    "bad",
    [
        field("a", ["A"], printed_negative=True, negative_ok=True),
        field("a", ["A"], nth=0),
        field("a", ["A"], nth=6),
        field("a", ["A"], nth=1.5),
        {**field("a", ["A"]), "type": "text", "nth": 1},
        {**field("a", ["A"]), "type": "text", "printed_negative": True},
        {**field("a", ["A"]), "type": "fy", "pair": "in_sentence"},
        {**field("a", ["A"]), "type": "date", "pair": "in_sentence"},
        {**field("a", ["A"]), "type": "text", "pair": "in_sentence"},
    ],
)
def test_an_invalid_field_combination_is_a_profile_error(bad: dict[str, Any]) -> None:
    with pytest.raises(ProfileError):
        load_profile(spec(bad))


def _table(*columns: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"key": "options", "end": ["Total"], "columns": list(columns)}]


VALUE = {"key": "value", "type": "money", "header": ["Value"]}


@pytest.mark.parametrize(
    "columns",
    [
        [VALUE, {"key": "f", "skip": True, "type": "money", "header": ["F"]}],
        [VALUE, {"key": "f", "skip": True, "header": ["F"], "map": [{"text": "x", "to": "y"}]}],
        [{"key": "f", "skip": True, "header": ["F"]}],  # nothing left to read
        [VALUE, {"key": "f", "header": ["F"]}],  # a column that is not skipped needs a type
        [VALUE, {"key": "value", "skip": True, "header": ["F"]}],  # a repeated key
        [VALUE, {"key": "f", "skip": "yes", "header": ["F"]}],
    ],
)
def test_an_invalid_skipped_column_is_a_profile_error(columns: list[dict[str, Any]]) -> None:
    with pytest.raises(ProfileError):
        load_profile(spec(field("a", ["A"]), tables=_table(*columns)))


def test_a_skipped_column_may_sit_anywhere_and_its_header_holds_no_value() -> None:
    profile = load_profile(
        spec(
            field("a", ["A"]),
            tables=_table({"key": "f", "skip": True, "header": ["F"]}, VALUE),
        )
    )
    assert [c.skip for c in profile.tables[0].columns] == [True, False]
    with pytest.raises(ProfileError):
        load_profile(
            spec(
                field("a", ["A"]),
                tables=_table({"key": "f", "skip": True, "header": ["Code 12345678"]}, VALUE),
            )
        )


# --- tables: skip, and a row needs a figure -------------------------------------------------------

#: Column x ranges on the invented page: name, units, value, then a trailing column the form skips.
NAME, UNITS, VALUE_X, FUTURE = (10, 100), (150, 190), (250, 300), (350, 400)
COLUMNS = [
    {"key": "name", "type": "text", "header": ["Option"]},
    {"key": "units", "type": "decimal", "header": ["Units"]},
    {"key": "value", "type": "money", "header": ["Value"]},
]
SKIP = {"key": "future", "skip": True, "header": ["Future %"]}


def line(top: float, *cells: tuple[str, tuple[int, int]]) -> list[Word]:
    out: list[Word] = []
    for text, (x0, x1) in cells:
        parts = text.split()
        step = (x1 - x0) / len(parts)
        out += [
            Word(p, x0 + i * step, x0 + (i + 1) * step - 1, top, top + 10)
            for i, p in enumerate(parts)
        ]
    return out


def document(rows: list[list[Word]]) -> Document:
    return Document((Page(1, 600.0, 800.0, tuple(w for row in rows for w in row)),), True)


def read_table(doc: Document, columns: list[dict[str, Any]]) -> r.Reading:
    profile = load_profile(spec(field("a", ["Total"]), tables=_table(*columns)))
    return evaluate(profile, matcher.match(doc, profile))


HEADER = line(
    0,
    ("Option", NAME),
    ("Units", UNITS),
    ("Value", VALUE_X),
    ("Future %", FUTURE),
)
TOTAL = line(90, ("Total $5.00", (10, 60)))


def test_without_skip_a_trailing_column_falls_into_the_last_bands_cell() -> None:
    doc = document(
        [
            HEADER,
            line(20, ("Alpha", NAME), ("1.5", UNITS), ("$2.00", VALUE_X), ("20%", FUTURE)),
            TOTAL,
        ]
    )
    # The "Future %" header is not in the profile, so its words fall in the Value band.
    reading = read_table(doc, COLUMNS)
    [row] = reading.tables[0].rows
    value_cell = next(c for c in row.cells if c.key == "value")
    assert (value_cell.found, value_cell.reason) == (False, r.NOT_AN_AMOUNT)


def test_a_skipped_column_keeps_its_words_out_of_the_neighbours_and_makes_no_cell() -> None:
    doc = document(
        [
            HEADER,
            line(20, ("Alpha", NAME), ("1.5", UNITS), ("$2.00", VALUE_X), ("20%", FUTURE)),
            TOTAL,
        ]
    )
    reading = read_table(doc, [*COLUMNS, SKIP])
    [row] = reading.tables[0].rows
    assert [c.key for c in row.cells] == ["name", "units", "value"]
    assert [c.value for c in row.cells] == ["Alpha", Decimal("1.5"), aud(200)]


def test_a_skipped_column_in_the_middle_is_read_past_too() -> None:
    columns = [COLUMNS[0], SKIP, COLUMNS[1], COLUMNS[2]]
    header = line(0, ("Option", NAME), ("Future %", UNITS), ("Units", VALUE_X), ("Value", FUTURE))
    doc = document(
        [
            header,
            line(20, ("Alpha", NAME), ("20%", UNITS), ("1.5", VALUE_X), ("$2.00", FUTURE)),
            TOTAL,
        ]
    )
    [row] = read_table(doc, columns).tables[0].rows
    assert [c.key for c in row.cells] == ["name", "units", "value"]
    assert row.cells[2].found


def test_a_skipped_column_must_have_its_header_on_the_header_line() -> None:
    doc = document([line(0, ("Option", NAME), ("Units", UNITS), ("Value", VALUE_X)), TOTAL])
    reading = read_table(doc, [*COLUMNS, SKIP])
    assert reading.tables[0].reason == r.HEADER_NOT_FOUND


def test_a_skipped_columns_words_never_make_a_line_a_row() -> None:
    doc = document(
        [
            HEADER,
            line(20, ("Alpha", NAME), ("1.5", UNITS), ("$2.00", VALUE_X)),
            line(40, ("20%", FUTURE)),
            TOTAL,
        ]
    )
    table = read_table(doc, [*COLUMNS, SKIP]).tables[0]
    assert (len(table.rows), table.skipped_lines) == (1, 1)


def test_a_wrapped_note_with_a_word_in_a_figure_band_is_not_a_row() -> None:
    note = line(
        40,
        ("see the note", (10, 120)),
        ("below for how", (140, 200)),
        ("this is priced", (240, 320)),
    )
    doc = document(
        [HEADER, line(20, ("Alpha", NAME), ("1.5", UNITS), ("$2.00", VALUE_X)), note, TOTAL]
    )
    table = read_table(doc, COLUMNS).tables[0]
    assert (len(table.rows), table.skipped_lines) == (1, 1)


def test_a_row_with_a_figure_in_one_column_and_text_in_another_is_still_a_row() -> None:
    doc = document([HEADER, line(20, ("Alpha", NAME), ("n/a", UNITS), ("$2.00", VALUE_X)), TOTAL])
    [row] = read_table(doc, COLUMNS).tables[0].rows
    assert [c.reason for c in row.cells] == [None, r.NOT_A_NUMBER, None]


def test_a_figure_the_target_would_refuse_still_makes_the_row_and_is_named() -> None:
    doc = document([HEADER, line(20, ("Alpha", NAME), ("-5", UNITS)), TOTAL])
    [row] = read_table(doc, COLUMNS).tables[0].rows
    assert row.cells[1].reason == r.NEGATIVE
