"""Selecting imported concessional contributions for a financial year: pure functions over
in-memory rows (unit). Kind, financial year bounds, supersession, Import status, releases, several
Accounts and several Imports."""

from __future__ import annotations

from datetime import date

from finance360.capabilities.tax import imported_contributions as ic
from finance360.core.money import Money

FY = 2027  # 1 July 2026 to 30 June 2027


def row(
    on: date,
    minor: int = 100_00,
    *,
    kind: str = ic.CONCESSIONAL,
    account: int = 1,
    import_id: int | None = 1,
    superseded: bool = False,
    status: str | None = "committed",
    currency: str = "AUD",
) -> ic.ImportedRow:
    return ic.ImportedRow(account, import_id, kind, on, Money(minor, currency), superseded, status)


def ref(
    import_id: int = 1,
    start: date = date(2026, 7, 5),
    end: date = date(2026, 10, 5),
    name: str = "export.csv",
) -> ic.ImportRef:
    return ic.ImportRef(import_id, name, start, end)


def total(rows: list[ic.ImportedRow], kind: str = ic.CONCESSIONAL) -> list[tuple[int, int]]:
    refs = {1: ref(1), 2: ref(2, date(2026, 10, 6), date(2026, 12, 1))}
    return [(f.account_id, f.amount.amount_minor) for f in ic.by_account(rows, refs, FY, kind)]


def test_only_the_asked_for_kind_is_selected() -> None:
    rows = [
        row(date(2026, 8, 1), 10_00),
        row(date(2026, 8, 2), 20_00, kind="non_concessional_contribution"),
        row(date(2026, 8, 3), -5_00, kind=ic.RELEASE),
        row(date(2026, 8, 4), -1_00, kind="fee"),
    ]
    assert total(rows) == [(1, 10_00)]
    assert total(rows, ic.RELEASE) == [(1, -5_00)]


def test_the_financial_year_includes_both_end_dates_and_nothing_beyond() -> None:
    rows = [
        row(date(2026, 6, 30), 1_00),  # last day of the year before
        row(date(2026, 7, 1), 2_00),  # first day
        row(date(2027, 6, 30), 4_00),  # last day
        row(date(2027, 7, 1), 8_00),  # first day of the next year
    ]
    assert total(rows) == [(1, 6_00)]
    assert ic.year_bounds(FY) == (date(2026, 7, 1), date(2027, 6, 30))


def test_a_superseded_row_is_not_counted() -> None:
    rows = [row(date(2026, 8, 1), 10_00, superseded=True), row(date(2026, 8, 1), 12_00)]
    assert total(rows) == [(1, 12_00)]


def test_only_committed_imports_count() -> None:
    rows = [
        row(date(2026, 8, 1), 1_00, status="staged"),
        row(date(2026, 8, 2), 2_00, status="discarded"),
        row(date(2026, 8, 3), 4_00, import_id=None, status=None),
        row(date(2026, 8, 4), 8_00),
    ]
    assert total(rows) == [(1, 8_00)]


def test_a_release_is_never_taken_off_the_contributions() -> None:
    rows = [row(date(2026, 8, 1), 1650_00), row(date(2026, 8, 12), -1200_00, kind=ic.RELEASE)]
    assert total(rows) == [(1, 1650_00)]
    assert total(rows, ic.RELEASE) == [(1, -1200_00)]


def test_another_currency_is_not_added_to_aud() -> None:
    assert total([row(date(2026, 8, 1), 5_00, currency="GBP"), row(date(2026, 8, 1), 7_00)]) == [
        (1, 7_00)
    ]


def test_each_account_is_its_own_figure_in_account_order() -> None:
    rows = [
        row(date(2026, 8, 1), 3_00, account=7),
        row(date(2026, 8, 2), 5_00, account=2),
        row(date(2026, 8, 3), 6_00, account=7),
    ]
    assert total(rows) == [(2, 5_00), (7, 9_00)]


def test_no_rows_in_the_year_gives_no_figure() -> None:
    assert total([row(date(2025, 8, 1))]) == []
    assert total([]) == []


def test_several_imports_are_named_with_the_span_they_jointly_cover() -> None:
    rows = [row(date(2026, 8, 1), 1_00, import_id=2), row(date(2026, 8, 2), 2_00, import_id=1)]
    [figure] = ic.by_account(
        rows, {1: ref(1), 2: ref(2, date(2026, 10, 6), date(2026, 12, 1))}, FY, ic.CONCESSIONAL
    )
    assert [i.id for i in figure.imports] == [1, 2]
    assert (figure.covered_from, figure.covered_to) == (date(2026, 7, 5), date(2026, 12, 1))
    assert (
        ic.describe_imports(figure.imports)
        == "2 Imports (#1, #2), Coverage 5 Jul 2026 to 1 Dec 2026 between them"
    )


def test_one_import_is_named_with_its_file_and_coverage() -> None:
    assert (
        ic.describe_imports([ref(3, name="sample-export.csv")])
        == "Import #3 (sample-export.csv), Coverage 5 Jul 2026 to 5 Oct 2026"
    )
