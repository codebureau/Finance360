"""The generic column-file reader (ADR-0036): unit tests on in-memory bytes, no database.

Every row of a file ends read, skipped for a stated reason, or errored. Money and the sign rule are
invariant work: ``test_a_wrong_sign_errors_and_is_never_flipped`` and the Hypothesis round-trip are
the tests that fail when those rules are broken (see the PR for the mutation proofs).
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.imports import targets
from finance360.capabilities.imports.importer import UNRECOGNISED, ImporterError
from finance360.capabilities.imports.profile import ImportProfile, load_profile
from finance360.core.money import Money, format_amount
from finance360.plugins.importers.column_file import SHIPPED_PROFILES, ColumnFileImporter, reader

REPO = Path(__file__).resolve().parents[2]
IMPORTS = REPO / "fixtures" / "sample_household" / "imports"

BASE: dict[str, Any] = {
    "key": "t_profile",
    "version": 1,
    "title": "Test profile",
    "target": "super_transactions",
    "recognise": {"header": ["Date", "Description", "Type", "Amount"]},
    "currency": "AUD",
    "columns": {
        "date": {"header": "Date", "formats": ["YYYY-MM-DD"]},
        "type": {"header": "Type"},
        "amount": {"signed": {"header": "Amount"}},
        "description": {"header": "Description", "skip": True},
    },
    "types": {"Contribution": "concessional_contribution", "Fee": "fee", "Roll out": "roll_out"},
    "skip": {"blank": True, "undated": True, "zero_amount": True, "types": ["Rebalance"]},
}


def _profile(**changes: Any) -> ImportProfile:
    raw = copy.deepcopy(BASE)
    for path, value in changes.items():
        node = raw
        *parents, last = path.split("__")
        for part in parents:
            node = node[part]
        node[last] = value
    return load_profile(raw)


def _csv(*rows: str, header: str = "Date,Description,Type,Amount") -> bytes:
    return ("\n".join([header, *rows]) + "\n").encode()


def _read(content: bytes, profile: ImportProfile | None = None) -> reader.Reading:
    return reader.read(content, profile or _profile())


# --- amounts: exact, never a float ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "symbol", "minor"),
    [
        ("12.34", None, 1234),
        ("-12.34", None, -1234),
        ("+12.34", None, 1234),
        ("1,234.50", None, 123450),
        ("(1,234.50)", None, -123450),
        ("$12.00", "$", 1200),
        ("-$12.00", "$", -1200),
        ("$-12.00", "$", -1200),
        ("A$ 7.5", "A$", 750),
        ("12", None, 1200),
        ("0.00", None, 0),
        ("-0.05", None, -5),
        (" 3.10 ", None, 310),
    ],
)
def test_amounts_parse_to_exact_minor_units(text: str, symbol: str | None, minor: int) -> None:
    assert reader.parse_amount_cell(text, "AUD", symbol) == minor


@pytest.mark.parametrize(
    ("text", "symbol", "reason"),
    [
        ("12.345", None, reader.TOO_MANY_DECIMALS),
        ("12.340", None, reader.TOO_MANY_DECIMALS),  # never rounded, even a trailing zero
        ("", None, reader.BAD_AMOUNT),
        ("abc", None, reader.BAD_AMOUNT),
        ("1,23.00", None, reader.BAD_AMOUNT),  # not a thousands grouping
        ("12.", None, reader.BAD_AMOUNT),
        ("$12.00", None, reader.BAD_AMOUNT),  # a symbol the profile does not name is not stripped
        ("(-5.00)", None, reader.BAD_AMOUNT),  # two negative marks
        ("1e3", None, reader.BAD_AMOUNT),  # no scientific notation, so no float path
        ("NaN", None, reader.BAD_AMOUNT),
    ],
)
def test_a_cell_that_is_not_an_exact_amount_is_refused_with_its_reason(
    text: str, symbol: str | None, reason: str
) -> None:
    with pytest.raises(reader.CellError) as caught:
        reader.parse_amount_cell(text, "AUD", symbol)
    assert caught.value.reason == reason


def test_a_zero_decimal_currency_takes_no_decimal_places() -> None:
    assert reader.parse_amount_cell("1,500", "JPY", None) == 1500
    with pytest.raises(reader.CellError):
        reader.parse_amount_cell("1500.5", "JPY", None)


def _grouped(minor: int, symbol: str) -> str:
    """A printed amount for ``minor`` with thousands commas, as a bank might print it."""
    whole, frac = divmod(abs(minor), 100)
    text = f"{symbol}{whole:,}.{frac:02d}"
    return f"-{text}" if minor < 0 else text


@given(st.integers(min_value=-(10**15), max_value=10**15), st.sampled_from(["", "$", "A$"]))
def test_amounts_round_trip_exactly_through_print_and_parse(minor: int, symbol: str) -> None:
    printed = _grouped(minor, symbol)
    assert reader.parse_amount_cell(printed, "AUD", symbol or None) == minor
    assert reader.parse_amount_cell(format_amount(Money(minor, "AUD")), "AUD", None) == minor


@given(st.integers(min_value=1, max_value=10**15), st.booleans())
def test_an_amount_read_from_a_file_is_money_in_exact_integer_minor_units(
    size: int, outflow: bool
) -> None:
    printed = format_amount(Money(-size if outflow else size, "AUD"))
    wording = "Fee" if outflow else "Contribution"
    [row] = _read(_csv(f"2026-07-01,x,{wording},{printed}")).rows
    assert row.amount == Money(-size if outflow else size, "AUD")


# --- dates ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "formats", "expected"),
    [
        ("2026-07-31", ("YYYY-MM-DD",), date(2026, 7, 31)),
        ("31/07/2026", ("DD/MM/YYYY",), date(2026, 7, 31)),
        ("3/4/2026", ("DD/MM/YYYY",), date(2026, 4, 3)),  # day first, never month first
        ("31/07/26", ("DD/MM/YY",), date(2026, 7, 31)),
        ("1 Aug 2026", ("D MMM YYYY",), date(2026, 8, 1)),
        ("01 aug 2026", ("D MMM YYYY",), date(2026, 8, 1)),
        ("01-Aug-2026", ("DD-MMM-YYYY",), date(2026, 8, 1)),
        ("01-Aug-2026", ("YYYY-MM-DD", "DD-MMM-YYYY"), date(2026, 8, 1)),  # tried in order
        ("31/02/2026", ("DD/MM/YYYY",), None),  # not a date
        ("07/31/2026", ("DD/MM/YYYY",), None),  # month first is never read
        ("2026-07-31", ("DD/MM/YYYY",), None),  # a format the profile does not list
        ("1 Sept 2026", ("D MMM YYYY",), None),
        ("", ("YYYY-MM-DD",), None),
    ],
)
def test_dates_parse_in_the_closed_formats_only(
    text: str, formats: tuple[str, ...], expected: date | None
) -> None:
    assert reader.parse_date(text, formats) == expected


# --- recognition ----------------------------------------------------------------------------


def test_a_file_is_claimed_by_the_profile_whose_header_wording_is_all_present() -> None:
    content = _csv("2026-07-01,x,Contribution,1.00")
    assert reader.claiming(content, [_profile()]) == [_profile()]


def test_recognition_ignores_order_case_spacing_and_extra_columns() -> None:
    content = _csv("1,2,3,4,5", header="  amount ,Type,Extra,description,DATE")
    assert reader.claiming(content, [_profile()]) == [_profile()]


def test_a_missing_header_means_the_profile_does_not_claim_the_file() -> None:
    assert reader.claiming(_csv("1,2,3", header="Date,Type,Amount"), [_profile()]) == []


def test_the_header_is_the_first_non_blank_row() -> None:
    content = b"\n,,,\nDate,Description,Type,Amount\n2026-07-01,x,Contribution,1.00\n"
    assert reader.claiming(content, [_profile()])
    assert len(_read(content).rows) == 1


def test_recognition_never_raises_on_junk() -> None:
    assert reader.claiming(b"", [_profile()]) == []
    assert reader.claiming(b"\xff\xfe\x00junk", [_profile()]) == []


def test_two_shipped_layouts_do_not_claim_each_others_files() -> None:
    a = (IMPORTS / "sample-super-export-layout-a.csv").read_bytes()
    b = (IMPORTS / "sample-super-export-layout-b.csv").read_bytes()
    assert [p.key for p in reader.claiming(a, list(SHIPPED_PROFILES))] == [
        "example_super_transactions"
    ]
    assert [p.key for p in reader.claiming(b, list(SHIPPED_PROFILES))] == ["example_super_activity"]


# --- every row is read, skipped for a reason, or errored -----------------------------------


def test_every_row_ends_read_skipped_or_errored() -> None:
    content = _csv(
        "2026-07-03,x,Contribution,100.00",  # read
        "2026-07-02,x,Contribution,0.00",  # zero_amount
        "2026-07-01,x,Rebalance,5.00",  # skipped_type
        ",x,Contribution,5.00",  # undated
        ",,,",  # blank
        "2026-06-30,x,Contribution,abc",  # bad_amount
        "2026-06-29,x,Mystery,9.00",  # unrecognised, not guessed
    )
    reading = _read(content)
    assert reading.read == 1
    assert reading.skipped == {
        reader.ZERO_AMOUNT: 1,
        reader.SKIPPED_TYPE: 1,
        reader.UNDATED: 1,
        reader.BLANK: 1,
    }
    assert reading.errors == ((7, reader.BAD_AMOUNT),)
    assert [r.kind for r in reading.rows] == [UNRECOGNISED, "concessional_contribution"]
    data_rows = 7
    assert len(reading.rows) + sum(reading.skipped.values()) + len(reading.errors) == data_rows


def test_an_unmapped_type_is_unrecognised_with_its_wording_and_never_guessed() -> None:
    [row] = _read(_csv("2026-07-01,x,Mystery Credit,9.00")).rows
    assert row.kind == UNRECOGNISED and row.raw_type == "Mystery Credit"
    assert row.amount == Money(900, "AUD")


def test_type_wording_matches_after_trimming_and_case_folding_only() -> None:
    rows = _read(_csv("2026-07-01,x,  CONTRIBUTION ,1.00", "2026-07-01,x,Contributions,1.00")).rows
    assert sorted(r.kind for r in rows) == ["concessional_contribution", UNRECOGNISED]


def test_a_blank_or_undated_row_is_an_error_unless_the_profile_skips_it() -> None:
    strict = _profile(skip={"zero_amount": True})
    reading = _read(_csv("", ",x,Contribution,1.00", "2026-07-01,x,Contribution,1.00"), strict)
    assert reading.errors == ((2, reader.BAD_DATE), (3, reader.BAD_DATE))
    assert reading.read == 1


def test_a_zero_amount_row_errors_when_the_profile_does_not_skip_zero() -> None:
    reading = _read(_csv("2026-07-01,x,Contribution,0.00"), _profile(skip={"blank": True}))
    assert reading.skipped == {} and reading.errors == ((2, reader.SIGN_UNEXPECTED),)


def test_a_bad_date_errors_and_a_skipped_row_with_a_bad_date_does_not() -> None:
    reading = _read(_csv("31/02/2026,x,Contribution,1.00", "garbage,x,Rebalance,1.00"))
    assert reading.errors == ((2, reader.BAD_DATE),)
    assert reading.skipped == {reader.SKIPPED_TYPE: 1}


def test_too_many_decimals_errors_and_is_never_rounded() -> None:
    assert _read(_csv("2026-07-01,x,Contribution,1.005")).errors == ((2, reader.TOO_MANY_DECIMALS),)


def test_the_largest_amount_money_holds_reads_and_one_more_minor_unit_errors() -> None:
    largest = 2**63 - 1  # Money's bound, in minor units
    whole, cents = divmod(largest, 100)
    assert reader.parse_amount_cell(f"{whole}.{cents:02d}", "AUD", None) == largest
    assert reader.parse_amount_cell(f"-{whole}.{cents:02d}", "AUD", None) == -largest
    with pytest.raises(reader.CellError) as raised:
        reader.parse_amount_cell(f"{whole}.{cents + 1:02d}", "AUD", None)
    assert raised.value.reason == reader.AMOUNT_TOO_LARGE


@pytest.mark.parametrize("amount", ["99999999999999999999.00", "9" * 5000])
def test_an_amount_too_large_to_hold_is_a_row_error_not_a_crash(amount: str) -> None:
    reading = _read(_csv(f"2026-07-01,x,Contribution,{amount}"))
    assert reading.errors == ((2, reader.AMOUNT_TOO_LARGE),) and not reading.rows


def test_leading_zeros_do_not_count_towards_the_size_limit() -> None:
    assert reader.parse_amount_cell("0" * 40 + "12.50", "AUD", None) == 1250


def test_short_rows_are_read_with_empty_cells_not_dropped() -> None:
    reading = _read(_csv("2026-07-01,x"))
    assert reading.errors == ((2, reader.BAD_AMOUNT),) and not reading.rows


# --- the sign rule: an error, never a flip -------------------------------------------------


@pytest.mark.parametrize(
    ("kind_wording", "amount"),
    [("Contribution", "-50.00"), ("Fee", "50.00"), ("Roll out", "50.00")],
)
def test_a_wrong_sign_errors_and_is_never_flipped(kind_wording: str, amount: str) -> None:
    reading = _read(_csv(f"2026-07-01,x,{kind_wording},{amount}"))
    assert reading.errors == ((2, reader.SIGN_UNEXPECTED),)
    assert not reading.rows, "a wrongly signed row is not read in either sign"


@pytest.mark.parametrize(
    ("kind_wording", "amount", "minor"),
    [("Contribution", "50.00", 5000), ("Fee", "-50.00", -5000), ("Roll out", "-50.00", -5000)],
)
def test_the_expected_sign_reads(kind_wording: str, amount: str, minor: int) -> None:
    [row] = _read(_csv(f"2026-07-01,x,{kind_wording},{amount}")).rows
    assert row.amount == Money(minor, "AUD")


def test_negate_flips_the_printed_sign_for_the_whole_column_and_the_rule_still_applies() -> None:
    profile = _profile(
        columns={**BASE["columns"], "amount": {"signed": {"header": "Amount"}, "negate": True}}
    )
    assert _read(_csv("2026-07-01,x,Fee,50.00"), profile).rows[0].amount == Money(-5000, "AUD")
    # Negated, a printed -50.00 contribution is +50.00 and fine; a printed +50.00 one is not.
    assert _read(_csv("2026-07-01,x,Contribution,-50.00"), profile).read == 1
    assert _read(_csv("2026-07-01,x,Contribution,50.00"), profile).errors == (
        (2, reader.SIGN_UNEXPECTED),
    )


def test_every_target_kind_has_an_expected_sign() -> None:
    target = targets.SUPER_TRANSACTIONS
    assert dict(target.kinds) == {
        "concessional_contribution": targets.POSITIVE,
        "non_concessional_contribution": targets.POSITIVE,
        "division_293_release": targets.NEGATIVE,
        "roll_in": targets.POSITIVE,
        "roll_out": targets.NEGATIVE,
        "fee": targets.NEGATIVE,
    }
    assert not targets.sign_matches(targets.POSITIVE, 0)
    assert not targets.sign_matches(targets.NEGATIVE, 0)


# --- debit and credit ---------------------------------------------------------------------


def _debit_credit_profile() -> ImportProfile:
    return _profile(
        recognise={"header": ["Date", "Description", "Type", "Out", "In"]},
        columns={
            "date": {"header": "Date", "formats": ["YYYY-MM-DD"]},
            "type": {"header": "Type"},
            "amount": {
                "debit_credit": {"debit": {"header": "Out"}, "credit": {"header": "In"}},
                "symbol": "$",
            },
            "description": {"header": "Description", "skip": True},
        },
    )


def _dc(*rows: str) -> reader.Reading:
    return _read(_csv(*rows, header="Date,Description,Type,Out,In"), _debit_credit_profile())


def test_debit_and_credit_columns_give_the_signed_cash_effect() -> None:
    reading = _dc("2026-07-01,x,Fee,$37.50,", '2026-07-02,x,Contribution,,"$1,650.00"')
    assert [(r.kind, r.amount) for r in reading.rows] == [
        ("fee", Money(-3750, "AUD")),
        ("concessional_contribution", Money(165000, "AUD")),
    ]


@pytest.mark.parametrize("cells", ["$1.00,$2.00", ","])
def test_exactly_one_of_debit_and_credit_must_hold_a_figure(cells: str) -> None:
    assert _dc(f"2026-07-01,x,Fee,{cells}").errors == ((2, reader.BOTH_OR_NEITHER),)


def test_a_credit_in_a_debit_only_kind_is_a_sign_error_not_a_flip() -> None:
    assert _dc("2026-07-01,x,Fee,,$5.00").errors == ((2, reader.SIGN_UNEXPECTED),)


def test_a_negative_figure_in_a_debit_or_credit_column_is_refused() -> None:
    assert _dc("2026-07-01,x,Fee,-$5.00,").errors == ((2, reader.BAD_AMOUNT),)


def test_a_debit_with_a_zero_figure_is_a_marker_when_zero_is_skipped() -> None:
    reading = _dc("2026-07-01,x,Fee,$0.00,")
    assert reading.skipped == {reader.ZERO_AMOUNT: 1} and not reading.errors


# --- Coverage and order --------------------------------------------------------------------


def test_coverage_is_the_earliest_to_latest_dated_row_skipped_rows_included() -> None:
    reading = _read(
        _csv(
            "2026-10-05,x,Rebalance,0.00",
            "2026-09-01,x,Contribution,5.00",
            "2026-08-01,x,Contribution,0.00",
            "2026-07-05,x,Rebalance,0.00",
        )
    )
    assert reading.coverage == (date(2026, 7, 5), date(2026, 10, 5))
    assert [r.occurred_on for r in reading.rows] == [date(2026, 9, 1)]


def test_a_file_with_no_dated_row_has_no_coverage_and_is_refused() -> None:
    assert _read(_csv(",x,Contribution,1.00")).coverage is None
    with pytest.raises(ImporterError, match="no dated row"):
        reader.parsed_file(_csv(",x,Contribution,1.00"), _profile())


def test_rows_are_ordered_by_date_and_ties_keep_file_order() -> None:
    reading = _read(
        _csv(
            "2026-07-03,x,Contribution,3.00",
            "2026-07-01,x,Contribution,1.00",
            "2026-07-03,x,Contribution,4.00",
            "2026-07-02,x,Contribution,2.00",
        )
    )
    assert [(r.row_no, r.amount.amount_minor if r.amount else 0) for r in reading.rows] == [
        (3, 100),
        (5, 200),
        (2, 300),
        (4, 400),
    ]


def test_row_numbers_count_the_file_records_with_the_header_first() -> None:
    reading = _read(b"\nDate,Description,Type,Amount\n2026-07-01,x,Contribution,1.00\n")
    assert [r.row_no for r in reading.rows] == [3]


# --- the Importer result --------------------------------------------------------------------


def test_errors_are_named_by_row_and_reason_and_never_echo_a_cell() -> None:
    content = _csv("2026-07-01,Invented Secret Payee,Contribution,not-a-number")
    with pytest.raises(ImporterError) as caught:
        reader.parsed_file(content, _profile())
    message = str(caught.value)
    assert "row 2" in message and "Invented Secret Payee" not in message
    assert "not-a-number" not in message


def test_a_long_error_list_names_ten_rows_and_counts_the_rest() -> None:
    content = _csv(*(f"2026-07-01,x,Contribution,bad{n}" for n in range(14)))
    with pytest.raises(ImporterError, match=r"14 rows could not be read.*and 4 more"):
        reader.parsed_file(content, _profile())


def test_the_description_never_reaches_a_record() -> None:
    parsed = reader.parsed_file(
        _csv("2026-07-01,Invented Payee Name,Contribution,5.00"), _profile()
    )
    assert all(r.description is None for r in parsed.rows)
    assert "Invented Payee Name" not in repr(parsed)


def test_a_super_transactions_file_says_it_is_not_a_balance_and_counts_what_it_skipped() -> None:
    parsed = reader.parsed_file(
        _csv("2026-07-01,x,Contribution,5.00", "2026-07-02,x,Rebalance,0.00"), _profile()
    )
    assert parsed.stream == "cash"
    assert targets.NOT_A_BALANCE in parsed.warnings
    assert "1 row was skipped: 1 of an ignored type." in parsed.warnings
    assert (parsed.profile_key, parsed.profile_version) == ("t_profile", 1)


def test_utf8_with_a_byte_order_mark_and_crlf_line_ends_read() -> None:
    content = b"\xef\xbb\xbfDate,Description,Type,Amount\r\n2026-07-01,x,Contribution,5.00\r\n"
    assert _read(content).read == 1


# --- the shipped synthetic layouts: no code, only profiles ---------------------------------


def _shipped(key: str) -> ImportProfile:
    return next(p for p in SHIPPED_PROFILES if p.key == key)


def test_layout_a_reads_through_its_profile() -> None:
    parsed = reader.parsed_file(
        (IMPORTS / "sample-super-export-layout-a.csv").read_bytes(),
        _shipped("example_super_transactions"),
    )
    assert (parsed.coverage_from, parsed.coverage_to) == (date(2026, 7, 5), date(2026, 10, 5))
    assert [(r.kind, r.amount.amount_minor if r.amount else 0) for r in parsed.rows] == [
        ("roll_in", 1000000),
        ("concessional_contribution", 165000),
        ("division_293_release", -120000),
        ("non_concessional_contribution", 200000),
        ("concessional_contribution", 165000),
        ("fee", -3750),
        ("concessional_contribution", 50000),
        ("concessional_contribution", 165000),
    ]
    assert any("3 rows were skipped" in w for w in parsed.warnings)


def _totals(parsed: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in parsed.rows:
        out[r.kind] = out.get(r.kind, 0) + (r.amount.amount_minor if r.amount else 0)
    return out


EXPECTED_TOTALS = {
    "concessional_contribution": 3 * 165000 + 50000,
    "non_concessional_contribution": 200000,
    "division_293_release": -120000,
    "roll_in": 1000000,
    "fee": -3750,
}


def test_layout_a_totals_per_kind_are_exact() -> None:
    parsed = reader.parsed_file(
        (IMPORTS / "sample-super-export-layout-a.csv").read_bytes(),
        _shipped("example_super_transactions"),
    )
    assert _totals(parsed) == EXPECTED_TOTALS


def test_a_second_invented_layout_reads_with_no_code_change() -> None:
    """Other header names and order, DD/MM/YYYY, a $ symbol with thousands commas and debit and
    credit columns: the same Importer, a different profile, the same figures."""
    importer = ColumnFileImporter(lambda: list(SHIPPED_PROFILES))
    content = (IMPORTS / "sample-super-export-layout-b.csv").read_bytes()
    assert importer.claims(content, "")
    parsed = importer.parse(content, {}, "")
    assert parsed.profile_key == "example_super_activity"
    assert (parsed.coverage_from, parsed.coverage_to) == (date(2026, 7, 20), date(2026, 9, 30))
    assert _totals(parsed) == EXPECTED_TOTALS


def test_the_importer_uses_the_profile_the_config_names_and_refuses_an_unknown_key() -> None:
    importer = ColumnFileImporter(lambda: list(SHIPPED_PROFILES))
    content = (IMPORTS / "sample-super-export-layout-a.csv").read_bytes()
    parsed = importer.parse(content, {"profile": "example_super_transactions"}, "")
    assert parsed.profile_key == "example_super_transactions"
    with pytest.raises(ImporterError, match="no_such_profile"):
        importer.parse(content, {"profile": "no_such_profile"}, "")
    with pytest.raises(ImporterError, match="does not have the header"):
        importer.parse(content, {"profile": "example_super_activity"}, "")


def test_with_no_config_it_refuses_a_file_two_profiles_claim_and_names_both() -> None:
    twin = _profile(key="example_twin")
    shipped = _shipped("example_super_transactions")
    importer = ColumnFileImporter(lambda: [shipped, twin])
    content = (IMPORTS / "sample-super-export-layout-a.csv").read_bytes()
    with pytest.raises(ImporterError, match=r"example_super_transactions.*example_twin"):
        importer.parse(content, {}, "")
    assert importer.claims(content, "")


def test_with_no_config_a_saved_profile_reads_a_file_a_shipped_one_also_claims() -> None:
    twin = _profile(key="example_twin")
    shipped = _shipped("example_super_transactions")
    importer = ColumnFileImporter(lambda: [shipped, twin], lambda: {"example_twin"})
    content = (IMPORTS / "sample-super-export-layout-a.csv").read_bytes()
    assert importer.parse(content, {}, "").profile_key == "example_twin"
    both_saved = ColumnFileImporter(lambda: [shipped, twin], lambda: {"example_twin", shipped.key})
    with pytest.raises(ImporterError, match="More than one"):
        both_saved.parse(content, {}, "")


def test_with_no_active_profile_nothing_is_claimed() -> None:
    importer = ColumnFileImporter(lambda: [])
    content = (IMPORTS / "sample-super-export-layout-a.csv").read_bytes()
    assert not importer.claims(content, "")
    with pytest.raises(ImporterError, match="No active Import profile"):
        importer.parse(content, {}, "")
