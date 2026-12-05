"""Concessional contributions from imported super Transactions, for one financial year (ADR-0036).

Pure functions over in-memory rows: no database, no clock. The service reads the rows and the
Imports they came from, and this module selects, adds up and words the figure.

What counts: a **current** (not superseded) Transaction of the kind asked for, dated within the
financial year (1 July to 30 June, both ends included), whose Import is **committed**. A staged or
discarded Import never counts. The year to date is whatever the Imports cover: nothing is pro-rated
or forecast, and a Division 293 release is **not** taken off the contributions (a release pays the
tax out of super; it is not a contribution), so it is selected separately and only shown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from finance360.core.money import BASE_CURRENCY, Money

CONCESSIONAL = "concessional_contribution"
RELEASE = "division_293_release"
COMMITTED = "committed"


@dataclass(frozen=True)
class ImportedRow:
    """One imported super Transaction, with the status of the Import that produced it."""

    account_id: int
    import_id: int | None
    kind: str
    occurred_on: date
    amount: Money
    superseded: bool
    import_status: str | None


@dataclass(frozen=True)
class ImportRef:
    """The Import a figure came from: what it is called and what dates it covers."""

    id: int
    file_name: str
    coverage_from: date
    coverage_to: date


@dataclass(frozen=True)
class AccountFigure:
    account_id: int
    amount: Money
    #: The Imports that contributed rows, in Coverage order.
    imports: tuple[ImportRef, ...]

    @property
    def covered_from(self) -> date:
        return min(i.coverage_from for i in self.imports)

    @property
    def covered_to(self) -> date:
        return max(i.coverage_to for i in self.imports)


def year_bounds(fy: int) -> tuple[date, date]:
    """First and last day of the financial year ending 30 June ``fy``."""
    return date(fy - 1, 7, 1), date(fy, 6, 30)


def select_rows(rows: Iterable[ImportedRow], fy: int, kind: str) -> list[ImportedRow]:
    """The rows that count: current, of ``kind``, in AUD, in the year, from a committed Import."""
    start, end = year_bounds(fy)
    return [
        r
        for r in rows
        if not r.superseded
        and r.kind == kind
        and r.import_status == COMMITTED
        and r.import_id is not None
        and r.amount.currency == BASE_CURRENCY
        and start <= r.occurred_on <= end
    ]


def by_account(
    rows: Iterable[ImportedRow], imports: Mapping[int, ImportRef], fy: int, kind: str
) -> list[AccountFigure]:
    """One figure per Account that has selected rows, by Account id: the signed sum and the
    Imports that supplied the rows."""
    sums: dict[int, int] = {}
    sources: dict[int, set[int]] = {}
    for r in select_rows(rows, fy, kind):
        if r.import_id is None or r.import_id not in imports:
            continue
        sums[r.account_id] = sums.get(r.account_id, 0) + r.amount.amount_minor
        sources.setdefault(r.account_id, set()).add(r.import_id)
    return [
        AccountFigure(
            account_id,
            Money(minor, BASE_CURRENCY),
            tuple(
                sorted(
                    (imports[i] for i in sources[account_id]),
                    key=lambda ref: (ref.coverage_from, ref.id),
                )
            ),
        )
        for account_id, minor in sorted(sums.items())
    ]


def _date(on: date) -> str:
    return f"{on.day} {on.strftime('%b %Y')}"


def describe_imports(imports: Sequence[ImportRef]) -> str:
    """Name the Import(s) and the Coverage they jointly cover: one Import by name and id, several by
    count and the earliest start to the latest end."""
    start = min(i.coverage_from for i in imports)
    end = max(i.coverage_to for i in imports)
    span = f"Coverage {_date(start)} to {_date(end)}"
    if len(imports) == 1:
        only = imports[0]
        return f"Import #{only.id} ({only.file_name}), {span}"
    ids = ", ".join(f"#{i.id}" for i in imports)
    return f"{len(imports)} Imports ({ids}), {span} between them"
