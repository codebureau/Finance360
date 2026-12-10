"""Masking a column file's rows before they leave the host (ADR-0036 section 5, issue #154): unit
tests on in-memory records, no database. This is invariant work: the tests here are the ones that
fail when a masking rule is broken (see the PR for the mutation proofs). Every name, number and cell
is invented."""

from __future__ import annotations

import string

from hypothesis import given, settings
from hypothesis import strategies as st

from finance360.capabilities.imports import file_rows
from finance360.capabilities.imports.cells import records
from finance360.core.masking import (
    TEXT_MAX_CHARS,
    TEXT_MAX_DISTINCT,
    Masker,
    hidden_text,
    text_column_shown,
)

MASKER = Masker(
    ["Sample Household"],
    ["55667788"],
    people=["Alex Sample"],
    institutions=["Example Super"],
)


def csv(*rows: str, header: str = "Date,Description,Type,Amount") -> list[list[str]]:
    return records(("\n".join([header, *rows]) + "\n").encode())


def window(rows: list[list[str]], **kw: int) -> file_rows.FileRows:
    return file_rows.window(rows, MASKER, **kw)


# --- the column rule: 12 distinct values, each 40 characters or fewer ---------------------------


def test_a_text_column_is_shown_up_to_twelve_distinct_values_and_hidden_at_thirteen() -> None:
    twelve = [f"Type {n}" for n in range(TEXT_MAX_DISTINCT)]
    assert text_column_shown(twelve)
    assert text_column_shown(twelve * 5)  # repeats are one distinct value
    assert not text_column_shown([*twelve, "Type 13"])


def test_a_text_column_is_shown_up_to_forty_characters_and_hidden_at_forty_one() -> None:
    assert text_column_shown(["x" * TEXT_MAX_CHARS])
    assert not text_column_shown(["x" * (TEXT_MAX_CHARS + 1)])
    assert not text_column_shown(["fine", "x" * (TEXT_MAX_CHARS + 1)])  # one long value is enough


def test_the_rule_ignores_blank_cells_and_surrounding_spaces() -> None:
    assert text_column_shown(["", "  ", "Fee ", "Fee"])  # one distinct value
    assert hidden_text("  ") == "" and hidden_text("abc") == "<text, 3 chars>"


# --- a Type column is shown, a Description column is hidden ------------------------------------


def test_a_type_column_is_shown_and_a_description_column_is_hidden() -> None:
    descriptions = [f"Sample payee number {n} ref" for n in range(13)]
    rows = csv(
        *(
            f"2026-07-{n + 1:02d},{d},{'Fee' if n % 2 else 'Roll in'},{n}.50"
            for n, d in enumerate(descriptions)
        )
    )
    out = window(rows)
    assert out.columns == (
        file_rows.DATE,
        file_rows.TEXT_HIDDEN,
        file_rows.TEXT_SHOWN,
        file_rows.AMOUNT,
    )
    assert out.header == ("Date", "Description", "Type", "Amount")
    first = out.rows[0][1]
    assert first == ("2026-07-01", f"<text, {len(descriptions[0])} chars>", "Roll in", "0.50")
    assert not any(d in str(out.rows) for d in descriptions)  # no payee wording at all


def test_a_description_column_with_few_short_values_is_shown_but_masked() -> None:
    rows = csv(
        "2026-07-01,Alex Sample super,Fee,-1.00", "2026-07-02,Sample Household pays,Fee,-2.00"
    )
    out = window(rows)
    assert out.columns[1] == file_rows.TEXT_SHOWN
    assert [r[1][1] for r in out.rows] == ["**** ****** super", "****** ********* pays"]


def test_dates_and_amounts_are_shown_as_they_are_in_every_closed_form() -> None:
    rows = [
        ["Date", "Value"],
        ["31/12/2025", "$1,650.00"],
        ["05 Oct 2026", "($37.50)"],
        ["2026-09-01", "A$ 12.00"],
        ["7-Sep-2026", "-8"],
    ]
    out = window(rows)
    assert out.columns == (file_rows.DATE, file_rows.AMOUNT)
    assert [r[1] for r in out.rows] == [
        ("31/12/2025", "$1,650.00"),
        ("05 Oct 2026", "($37.50)"),
        ("2026-09-01", "A$ 12.00"),
        ("7-Sep-2026", "-8"),
    ]


def test_a_column_of_bare_digit_runs_is_masked_although_it_parses_as_amounts() -> None:
    # A member or account number column is all whole numbers, so it classes as an amount column;
    # it must still not leave the host. Money and dates beside it are kept.
    rows = [
        ["Date", "Member", "Amount"],
        ["2026-07-01", "98765432", "1,650.00"],
        ["2026-07-02", "98765433", "10"],
    ]
    out = window(rows)
    assert out.columns == (file_rows.DATE, file_rows.AMOUNT, file_rows.AMOUNT)
    assert [r[1] for r in out.rows] == [
        ("2026-07-01", "########", "1,650.00"),
        ("2026-07-02", "########", "10"),
    ]
    assert "98765432" not in str(out.rows)


def test_one_cell_that_is_not_a_date_makes_the_column_text() -> None:
    out = window([["When"], ["2026-07-01"], ["see notes"], ["2026-07-03"]])
    assert out.columns == (file_rows.TEXT_SHOWN,)  # three distinct short values: shown, masked
    assert out.rows[1][1] == ("see notes",)


# --- masking of what is shown ------------------------------------------------------------------


def test_names_identifiers_email_and_digit_runs_are_hidden_in_a_shown_column() -> None:
    cells = [
        "Example Super Fund Pty Ltd",  # an institution with suffixes
        "Alex Sample",
        "held id 55667788",
        "write to a.b@example.test",
        "ref 1234567",
    ]
    out = window([["Note"], *[[c] for c in cells]])
    assert out.columns == (file_rows.TEXT_SHOWN,)
    assert [r[1][0] for r in out.rows] == [
        "******* ***** **** *** ***",
        "**** ******",
        "held id ********",  # a held identifier is a name: * not #
        "write to ****************",
        "ref #######",
    ]


def test_a_digit_run_split_over_two_cells_or_two_rows_is_still_hidden() -> None:
    out = window([["A", "B"], ["note 123", "456 end"]])
    assert out.rows[0][1] == ("note ###", "### end")  # one run over two cells
    over_rows = window([["A"], ["note 1234"], ["56 end"]])
    assert [r[1][0] for r in over_rows.rows] == ["note ####", "## end"]  # over a line break


def test_the_header_row_is_masked_too() -> None:
    out = window([["Alex Sample", "Value 1234567", "Date"], ["x", "1.00", "2026-07-01"]])
    assert out.header == ("**** ******", "Value #######", "Date")


def test_a_hidden_column_never_leaks_into_the_window_whatever_the_text() -> None:
    secret = "Pay Sample Employer Pty Ltd ABN 12 345 678 901 on 2026-07-01"
    rows = [["Description", "Date"], *[[f"{secret} {n}", "2026-07-01"] for n in range(13)]]
    out = window(rows)
    assert out.columns[0] == file_rows.TEXT_HIDDEN
    assert all(r[1][0].startswith("<text, ") for r in out.rows)
    assert "Employer" not in str(out) and "345" not in str(out)


@settings(deadline=None)
@given(
    st.lists(
        st.text(alphabet=string.ascii_letters + string.digits + " .-/@", min_size=40, max_size=90)
        .map(lambda t: "x" + t)  # never a bare number, which is an amount column
        # Over 40 characters once trimmed: trailing spaces don't count toward the length.
        .filter(lambda t: len(t.strip()) > 40),
        min_size=1,
        max_size=40,
    )
)
def test_every_cell_of_a_column_with_a_long_value_is_only_its_length(texts: list[str]) -> None:
    """Whatever the text, a column with a value over 40 characters shows no character of it."""
    rows = [["Free text"], *[[t] for t in texts]]
    out = window(rows)
    assert out.columns == (file_rows.TEXT_HIDDEN,)
    for (_, shown), text in zip(out.rows, texts[: file_rows.MAX_ROWS], strict=False):
        assert shown == (hidden_text(text),) if text.strip() else shown == ("",)


# --- the window --------------------------------------------------------------------------------


def test_at_most_thirty_rows_a_call_and_next_row_continues_where_it_stopped() -> None:
    rows = [["Date", "Amount"], *[["2026-07-01", f"{n}.00"] for n in range(70)]]
    first = window(rows)
    assert (len(first.rows), first.rows[0][0], first.rows[-1][0], first.next_row) == (30, 2, 31, 32)
    assert first.row_count == 70
    assert first.next_row is not None
    second = window(rows, from_row=first.next_row)
    assert (second.rows[0][0], len(second.rows), second.next_row) == (32, 30, 62)
    last = window(rows, from_row=62)
    assert (len(last.rows), last.rows[-1][0], last.next_row) == (10, 71, None)


def test_a_from_row_before_the_first_row_starts_at_the_first_row_and_the_header_is_a_record() -> (
    None
):
    rows = [[], ["Date", "Amount"], ["2026-07-01", "1.00"]]  # a blank line, then the header
    out = window(rows, from_row=1)
    assert (out.header_row, out.rows[0][0]) == (2, 3)


def test_ragged_and_blank_rows_are_as_wide_as_the_header() -> None:
    out = window([["Date", "Type", "Amount"], ["2026-07-01"], [], ["2026-07-02", "Fee", "1.00"]])
    assert all(len(cells) == 3 for _, cells in out.rows)
    assert out.rows[0][1] == ("2026-07-01", "", "")


def test_a_file_with_no_record_has_an_empty_window() -> None:
    out = window([[], ["", " "]])
    assert (out.header, out.rows, out.row_count, out.next_row) == ((), (), 0, None)
