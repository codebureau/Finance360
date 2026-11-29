"""Tables in a Document profile, on in-memory Documents (ADR-0034, issue #106).

Every outcome the ADR names: rows read with their page, a missing table, an unmatched or ambiguous
header, an unparseable or too-precise cell, a partial row, skipped lines, a table that crosses a
page, pasted text (no positions), too many rows, and the row check with its residual.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest

from finance360.capabilities.documents import loader, matcher, registry
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.checks import evaluate
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import MAX_ROWS, Profile, load_profile
from finance360.core.money import Money
from support import register_super_statement_target

TARGET = "position.super_statement"

#: Where each column's words sit on the invented page (x0, x1).
NAME, UNITS, PRICE, VALUE = (10, 150), (200, 260), (300, 360), (420, 480)
HEADER = [
    ("Investment option", 10, 120),
    ("Units", 230, 260),
    ("Unit price", 320, 360),
    ("Value", 450, 480),
]

Cell = tuple[str, int, int]


def spec(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "key": "sample-statement",
        "version": 1,
        "title": "Sample",
        "target": TARGET,
        "claim": ["Sample statement"],
        "sections": [{"key": "opts", "start": "Your options", "end": "Important"}],
        "fields": [
            {
                "key": "closing",
                "type": "money",
                "labels": ["Closing balance"],
                "pair": "same_row",
                "required": True,
            }
        ],
        "tables": [
            {
                "key": "options",
                "required": True,
                "section": "opts",
                "end": ["Total investment"],
                "columns": [
                    {"key": "name", "type": "text", "header": ["Investment option"]},
                    {"key": "units", "type": "decimal", "header": ["Units"]},
                    {"key": "unit_price", "type": "decimal", "header": ["Unit price"]},
                    {"key": "value", "type": "money", "header": ["Value"]},
                ],
            }
        ],
    }
    base.update(overrides)
    return base


def words(cells: list[Cell], top: float) -> list[Word]:
    """One Line of words at ``top``; each cell's text is spread across its x range."""
    out: list[Word] = []
    for text, x0, x1 in cells:
        parts = text.split()
        step = (x1 - x0) / len(parts)
        for i, part in enumerate(parts):
            out.append(Word(part, x0 + i * step, x0 + (i + 1) * step - 1, top, top + 10))
    return out


def option(name: str, units: str, price: str, value: str) -> list[Cell]:
    return [(name, *NAME), (units, *UNITS), (price, *PRICE), (value, *VALUE)]


def one(*cells: tuple[str, int, int]) -> list[Cell]:
    return list(cells)


def page(number: int, lines: list[list[Cell]]) -> Page:
    ws: list[Word] = []
    for i, cells in enumerate(lines):
        ws.extend(words(cells, 20.0 * i))
    return Page(number, 600.0, 800.0, tuple(ws))


def document(*pages: list[list[Cell]], positional: bool = True) -> Document:
    return Document(tuple(page(i, lines) for i, lines in enumerate(pages, start=1)), positional)


TOP = [one(("Sample statement", 10, 100)), one(("Closing balance", 10, 80), ("$300.00", 440, 480))]
OPENING = [one(("Your options", 10, 100)), HEADER]
ROWS = [
    option("Alpha Fund", "100.5", "1.5", "$150.75"),
    option("Beta Fund", "50", "2.5", "$125.00"),
    option("Gamma Fund", "10", "2.425", "$24.25"),
]
TOTAL = [one(("Total investment", 10, 100), ("$300.00", 440, 480))]
CLOSE = [one(("Important", 10, 60))]
GOOD = document([*TOP, *OPENING, *ROWS, *TOTAL, *CLOSE])


@pytest.fixture(autouse=True)
def target() -> Iterator[None]:
    register_super_statement_target()
    yield
    registry.unregister_target(TARGET)


def read(doc: Document, profile: Profile | None = None) -> r.Reading:
    profile = profile or load_profile(spec())
    assert matcher.claims(doc, profile)
    return evaluate(
        profile, matcher.match(doc, profile), target=registry.get_target(profile.target)
    )


def table(reading: r.Reading) -> r.TableRead:
    return reading.tables[0]


def cell(row: r.RowRead, key: str) -> r.Cell:
    return next(c for c in row.cells if c.key == key)


def rows_of(reading: r.Reading) -> list[dict[str, object]]:
    return [{c.key: c.value for c in row.cells} for row in table(reading).rows]


# --- reading rows -----


def test_rows_are_read_exactly_with_their_page_and_the_check_agrees() -> None:
    reading = read(GOOD)
    assert reading.outcome == r.OK
    t = table(reading)
    assert (t.status, t.reason, t.skipped_lines, t.crosses_page) == (r.TABLE_READ, None, 0, False)
    assert rows_of(reading) == [
        {
            "name": "Alpha Fund",
            "units": Decimal("100.5"),
            "unit_price": Decimal("1.5"),
            "value": Money(15075, "AUD"),
        },
        {
            "name": "Beta Fund",
            "units": Decimal("50"),
            "unit_price": Decimal("2.5"),
            "value": Money(12500, "AUD"),
        },
        {
            "name": "Gamma Fund",
            "units": Decimal("10"),
            "unit_price": Decimal("2.425"),
            "value": Money(2425, "AUD"),
        },
    ]
    assert [row.page for row in t.rows] == [1, 1, 1]
    assert [row.index for row in t.rows] == [0, 1, 2]
    first = t.rows[0]
    assert cell(first, "value").text == "$150.75" and cell(first, "value").box is not None
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual, check.tolerance, check.unit) == (r.AGREE, 0, 3, "minor")


def test_units_and_prices_are_exact_decimals_never_floats() -> None:
    row = table(read(GOOD)).rows[2]
    assert cell(row, "units").value == Decimal("10")
    assert cell(row, "unit_price").value == Decimal("2.425")
    assert isinstance(cell(row, "unit_price").value, Decimal)


def test_a_table_header_may_have_its_columns_in_any_order_on_the_page() -> None:
    # The profile lists name, units, price, value; the document prints value first.
    swapped = [
        [("Value", 40, 70), ("Investment option", 200, 310)],
    ]
    rows = [[("$9.99", 30, 70), ("Zeta Fund", 200, 260)]]
    doc = document([*TOP, one(("Your options", 10, 100)), *swapped, *rows, *CLOSE])
    profile = load_profile(
        spec(
            tables=[
                {
                    "key": "options",
                    "section": "opts",
                    "columns": [
                        {"key": "name", "type": "text", "header": ["Investment option"]},
                        {"key": "value", "type": "money", "header": ["Value"]},
                    ],
                }
            ]
        )
    )
    reading = read(doc, profile)
    assert rows_of(reading) == [{"name": "Zeta Fund", "value": Money(999, "AUD")}]


# --- not found, never a guess -----


def test_a_document_without_the_table_reports_the_header_not_found() -> None:
    doc = document([*TOP, one(("Your options", 10, 100)), *CLOSE])
    reading = read(doc)
    assert table(reading).status == r.TABLE_NOT_FOUND
    assert table(reading).reason == r.HEADER_NOT_FOUND
    assert table(reading).rows == ()
    assert reading.outcome == r.NEEDS_REPAIR  # the table is required
    assert [c.status for c in reading.checks if c.kind == "rows"] == [r.SKIPPED]


def test_an_optional_table_not_found_is_a_warning_not_a_repair() -> None:
    profile = load_profile(spec(tables=[{**spec()["tables"][0], "required": False}]))
    doc = document([*TOP, one(("Your options", 10, 100)), *CLOSE])
    reading = read(doc, profile)
    assert table(reading).status == r.TABLE_NOT_FOUND
    assert reading.outcome == r.WARNINGS


def test_a_missing_section_reports_section_not_found() -> None:
    doc = document([*TOP, HEADER, *ROWS, *TOTAL])
    assert table(read(doc)).reason == r.SECTION_NOT_FOUND


def test_a_header_that_is_missing_one_column_is_not_found() -> None:
    no_price = [("Investment option", 10, 120), ("Units", 230, 260), ("Value", 450, 480)]
    doc = document([*TOP, one(("Your options", 10, 100)), no_price, *ROWS, *TOTAL, *CLOSE])
    assert table(read(doc)).reason == r.HEADER_NOT_FOUND


def test_two_matching_headers_are_ambiguous_and_nothing_is_read() -> None:
    doc = document([*TOP, *OPENING, *ROWS[:1], HEADER, *ROWS[1:], *TOTAL, *CLOSE])
    t = table(read(doc))
    assert (t.status, t.reason, t.rows) == (r.TABLE_NOT_FOUND, r.AMBIGUOUS, ())


def test_pasted_text_has_no_positions_so_a_table_is_not_found() -> None:
    text = "\n".join(
        [
            "Sample statement",
            "Closing balance $300.00",
            "Your options",
            "Investment option   Units   Unit price   Value",
            "Alpha Fund   100.5   1.5   $150.75",
            "Total investment   $300.00",
            "Important",
        ]
    )
    pasted = loader.load_text(text)
    assert pasted.positional is False
    reading = read(pasted)
    assert (table(reading).status, table(reading).reason) == (r.TABLE_NOT_FOUND, r.NO_POSITIONS)
    assert reading.outcome == r.NEEDS_REPAIR
    # The labelled figure is still read: only the position-dependent table is left alone.
    assert [f.key for f in reading.found] == ["closing"]


def test_a_header_with_no_row_beneath_is_no_rows() -> None:
    doc = document([*TOP, *OPENING, *TOTAL, *CLOSE])
    assert table(read(doc)).reason == r.NO_ROWS


def test_more_than_the_row_cap_is_too_many_rows() -> None:
    many = [option(f"Fund {i}", "1", "1", "$1.00") for i in range(MAX_ROWS + 1)]
    doc = document([*TOP, *OPENING, *many, *TOTAL, *CLOSE])
    t = table(read(doc))
    assert (t.status, t.reason, t.rows) == (r.TABLE_NOT_FOUND, r.TOO_MANY_ROWS, ())
    exactly = document([*TOP, *OPENING, *many[:MAX_ROWS], *TOTAL, *CLOSE])
    assert len(table(read(exactly)).rows) == MAX_ROWS


# --- cells: partial rows, never completed -----


def test_an_unparseable_cell_makes_a_partial_row_and_the_rest_is_still_read() -> None:
    rows = [ROWS[0], option("Beta Fund", "50", "2.5", "n/a"), ROWS[2]]
    reading = read(document([*TOP, *OPENING, *rows, *TOTAL, *CLOSE]))
    bad = table(reading).rows[1]
    assert bad.partial
    assert (cell(bad, "value").found, cell(bad, "value").reason) == (False, r.NOT_AN_AMOUNT)
    assert cell(bad, "value").text == "n/a"  # shown as printed, never guessed
    assert cell(bad, "name").found and cell(bad, "units").found  # found cells are kept
    assert not table(reading).rows[0].partial
    assert reading.outcome == r.NEEDS_REPAIR  # the target requires a value cell
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert check.status == r.SKIPPED and check.residual is None  # never failed, never zero


def test_a_unit_count_with_more_places_than_the_target_takes_is_not_rounded() -> None:
    too_fine = option("Alpha Fund", "100.1234567", "1.5", "$150.75")  # 7 places; units take 6
    reading = read(document([*TOP, *OPENING, too_fine, *ROWS[1:], *TOTAL, *CLOSE]))
    units = cell(table(reading).rows[0], "units")
    assert (units.found, units.reason, units.value) == (False, r.TOO_PRECISE, None)
    assert reading.outcome == r.WARNINGS  # units are optional on the form


def test_an_empty_cell_is_not_found_and_is_not_taken_from_a_neighbour() -> None:
    blank_units = [("Alpha Fund", *NAME), ("1.5", *PRICE), ("$150.75", *VALUE)]
    reading = read(document([*TOP, *OPENING, blank_units, *ROWS[1:], *TOTAL, *CLOSE]))
    row = table(reading).rows[0]
    assert (cell(row, "units").found, cell(row, "units").reason) == (False, r.EMPTY)
    assert cell(row, "unit_price").value is not None and cell(row, "value").found


def test_a_negative_or_text_amount_is_not_read_as_a_figure() -> None:
    rows = [option("Alpha Fund", "-5", "1.5", "-$1.00")]
    row = table(read(document([*TOP, *OPENING, *rows, *TOTAL, *CLOSE]))).rows[0]
    assert cell(row, "units").reason == r.NEGATIVE
    assert cell(row, "value").reason == r.NEGATIVE


def test_lines_that_are_not_rows_are_counted_and_never_read() -> None:
    sub = one(("Super sub-heading", *NAME))
    wrapped = one(("(continued name)", *NAME))
    doc = document([*TOP, *OPENING, ROWS[0], sub, ROWS[1], wrapped, ROWS[2], *TOTAL, *CLOSE])
    reading = read(doc)
    assert table(reading).skipped_lines == 2
    assert [c.value for row in table(reading).rows for c in row.cells if c.key == "name"] == [
        "Alpha Fund",
        "Beta Fund",
        "Gamma Fund",
    ]


# --- page breaks -----


def test_a_table_that_continues_on_the_next_page_is_reported_and_its_check_skipped() -> None:
    first = [*TOP, *OPENING, ROWS[0], ROWS[1]]
    second = [ROWS[2], *TOTAL, *CLOSE]
    reading = read(document(first, second))
    t = table(reading)
    assert t.crosses_page is True
    assert len(t.rows) == 2  # the header's page only
    assert reading.outcome == r.WARNINGS
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert check.status == r.SKIPPED and "next page" in check.message


def test_a_table_that_ends_on_the_header_page_does_not_cross() -> None:
    reading = read(document([*TOP, *OPENING, *ROWS, *TOTAL], [*CLOSE]))
    assert table(reading).crosses_page is False
    assert len(table(reading).rows) == 3


# --- the row check: tolerance, residual, never normalised -----


def test_each_line_may_be_a_cent_out_and_the_residual_is_reported() -> None:
    # Closing 300.00; the lines add to 300.03 (+3 cents over three lines: within one cent a line).
    rows = [
        option("Alpha Fund", "100.5", "1.5", "$150.76"),
        option("Beta Fund", "50", "2.5", "$125.01"),
        option("Gamma Fund", "10", "2.425", "$24.26"),
    ]
    reading = read(document([*TOP, *OPENING, *rows, *TOTAL, *CLOSE]))
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual, check.tolerance) == (r.AGREE, 3, 3)
    assert reading.outcome == r.OK


def test_a_residual_beyond_the_tolerance_disagrees_and_does_not_fail_the_read() -> None:
    rows = [
        option("Alpha Fund", "100.5", "1.5", "$150.75"),
        option("Beta Fund", "50", "2.5", "$125.00"),
        option("Gamma Fund", "10", "2.425", "$24.30"),  # five cents over the printed closing
    ]
    reading = read(document([*TOP, *OPENING, *rows, *TOTAL, *CLOSE]))
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual, check.tolerance) == (r.DISAGREE, 5, 3)
    assert reading.outcome == r.WARNINGS  # a disagreement does not block
    # The rows are as printed: nothing was added to a row or taken out of one.
    assert cell(table(reading).rows[2], "value").value == Money(2430, "AUD")


def test_a_check_is_skipped_when_the_field_it_compares_is_not_found() -> None:
    no_closing = [TOP[0], *OPENING, *ROWS, *TOTAL, *CLOSE]
    reading = read(document(no_closing))
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert check.status == r.SKIPPED
    assert reading.outcome == r.NEEDS_REPAIR  # closing is required by this profile


def test_the_tolerance_is_the_targets_named_constant_not_a_profile_value() -> None:
    from finance360.capabilities.position.super_statements import OPTION_TOLERANCE_MINOR

    check = registry.get_target(TARGET).row_groups[0].checks[0]  # type: ignore[union-attr]
    assert check.tolerance == OPTION_TOLERANCE_MINOR and check.per_row
    assert "tolerance" not in str(spec()["tables"])  # a profile has nowhere to put one
    with pytest.raises(Exception, match="not valid"):
        load_profile(spec(tables=[{**spec()["tables"][0], "tolerance": 100}]))


def test_a_check_sums_every_row_it_read_even_when_the_rows_are_partial_in_other_cells() -> None:
    rows = [option("Alpha Fund", "x", "1.5", "$150.75"), *ROWS[1:]]
    reading = read(document([*TOP, *OPENING, *rows, *TOTAL, *CLOSE]))
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual) == (r.AGREE, 0)  # the value column is complete
    assert reading.outcome == r.WARNINGS  # but the partial row keeps it from OK


# --- sums with a subtracted part -----


def roll_profile(**changes: Any) -> Profile:
    money = {"type": "money", "pair": "same_row"}
    return load_profile(
        spec(
            sections=[],
            fields=[
                {"key": "opening", "labels": ["Opening"], **money},
                {"key": "contributions_in", "labels": ["In"], **money},
                {"key": "withdrawals", "labels": ["Out"], **money},
                {"key": "closing", "labels": ["Closing"], **money},
            ],
            sums=[
                {
                    "total": "closing",
                    "plus": ["opening", "contributions_in"],
                    "minus": ["withdrawals"],
                }
            ],
            tables=[],
            **changes,
        )
    )


def roll_text(closing: str) -> str:
    return f"Sample statement\nOpening $100.00\nIn $50.00\nOut $30.00\nClosing {closing}\n"


def test_a_sum_subtracts_its_minus_parts_exactly() -> None:
    profile = roll_profile()
    good = evaluate(profile, matcher.match(loader.load_text(roll_text("$120.00")), profile))
    assert [(c.status, c.fields) for c in good.checks] == [
        (r.AGREE, ("closing", "opening", "contributions_in", "withdrawals"))
    ]
    bad = evaluate(profile, matcher.match(loader.load_text(roll_text("$150.00")), profile))
    assert [c.status for c in bad.checks] == [r.DISAGREE]  # adding the withdrawal would agree


def test_a_sum_with_a_minus_part_missing_is_skipped_never_zero() -> None:
    profile = roll_profile()
    text = "Sample statement\nOpening $100.00\nIn $50.00\nClosing $150.00\n"
    reading = evaluate(profile, matcher.match(loader.load_text(text), profile))
    assert [c.status for c in reading.checks] == [r.SKIPPED]
