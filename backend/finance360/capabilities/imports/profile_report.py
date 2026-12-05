"""What testing an Import profile on a file reports, and what blocks proposing it (ADR-0036 s6).

Pure: a ``ProfileReading`` in, a ``ProfileReport`` out; no database, filesystem or audit. The report
holds **counts, kinds and exact amounts only, never a text cell**: the one exception is an unmapped
Type's wording, which the author cannot map without seeing, shown under the same rule a Type
column is shown by ``read_file_rows`` (12 or fewer distinct values, each 40 characters or fewer,
masked), else as ``<text, n chars>``. Money is integer minor units through ``Money``: nothing here
is a float.

**Blocks a proposal** (``blocking``): header not found, any errored row, any unmapped Type, no row
read, no dated row. **Warnings** do not block: skipped rows, rows in no date order, a Coverage under
about a month, a second profile that also recognises the file. Figures are never touched by a
judgment: there is no tolerance here, because the export holds no total to agree with.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from finance360.capabilities.imports.importer import UNRECOGNISED, ProfileReading
from finance360.capabilities.imports.profile import ImportProfile, norm
from finance360.core.masking import Masker, hidden_text, text_column_shown
from finance360.core.money import Money

# What blocks a proposal.
HEADER_NOT_FOUND = "header_not_found"
ERRORED_ROW = "errored_row"
UNMAPPED_TYPE = "unmapped_type"
NOTHING_READ = "nothing_read"
NO_DATED_ROW = "no_dated_row"
# What only warns.
SKIPPED_ROWS = "skipped_rows"
MIXED_DATE_ORDER = "mixed_date_order"
SHORT_COVERAGE = "short_coverage"
ALSO_CLAIMED = "also_claimed"

#: A Coverage spanning fewer days than this looks like an export that is too short.
SHORT_COVERAGE_DAYS = 27

MESSAGES = {
    HEADER_NOT_FOUND: "The file does not have the profile's header.",
    ERRORED_ROW: "A row could not be read.",
    UNMAPPED_TYPE: "A Type in the file is not mapped and not skipped.",
    NOTHING_READ: "No row was read.",
    NO_DATED_ROW: "No row has a date, so there is no Coverage.",
}


@dataclass(frozen=True)
class KindTotal:
    kind: str
    rows: int
    total: Money


@dataclass(frozen=True)
class UnmappedType:
    #: The wording, masked, or ``<text, n chars>`` when the Type column fails the column rule.
    shown: str
    rows: int


@dataclass(frozen=True)
class ProfileReport:
    profile_key: str
    profile_version: int
    target: str
    header_found: bool
    #: The profile's recognise wording the file's first row lacks (when ``header_found`` is false).
    missing_headers: tuple[str, ...]
    #: Rows read and mapped to a kind.
    read: int
    skipped: dict[str, int]
    errored: dict[str, int]
    kinds: tuple[KindTotal, ...]
    unmapped_types: tuple[UnmappedType, ...]
    #: Rows of an unmapped Type (not in ``read``).
    unmapped_rows: int
    coverage: tuple[date, date] | None
    dated_rows: int
    warnings: tuple[str, ...]

    @property
    def blocking(self) -> tuple[str, ...]:
        return blocking(self)

    @property
    def acceptable(self) -> bool:
        return not self.blocking


def blocking(report: ProfileReport) -> tuple[str, ...]:
    """Why this report is not good enough to propose or activate a profile; empty when it is."""
    found: list[str] = []
    if not report.header_found:
        return (HEADER_NOT_FOUND,)
    if report.errored:
        found.append(ERRORED_ROW)
    if report.unmapped_rows:
        found.append(UNMAPPED_TYPE)
    if report.read == 0:
        found.append(NOTHING_READ)
    if report.coverage is None:
        found.append(NO_DATED_ROW)
    return tuple(found)


def explanation(report: ProfileReport) -> str:
    """The blocking reasons in words, safe to show: counts and fixed wording, no cell text."""
    words: list[str] = []
    for code in report.blocking:
        if code == ERRORED_ROW:
            words.append(f"{sum(report.errored.values())} row(s) could not be read.")
        elif code == UNMAPPED_TYPE:
            words.append(
                f"{report.unmapped_rows} row(s) have a Type that is not mapped or skipped."
            )
        else:
            words.append(MESSAGES[code])
    return " ".join(words)


def header_not_found(profile: ImportProfile, missing: Sequence[str]) -> ProfileReport:
    """The report for a file whose first row lacks the profile's header."""
    return ProfileReport(
        profile.key,
        profile.version,
        profile.target,
        False,
        tuple(missing),
        0,
        {},
        {},
        (),
        (),
        0,
        None,
        0,
        (),
    )


def _mixed_order(reading: ProfileReading) -> bool:
    """Whether the read rows, in file order, are neither oldest first nor newest first."""
    dates = [r.occurred_on for r in sorted(reading.rows, key=lambda r: r.row_no)]
    return not (dates == sorted(dates) or dates == sorted(dates, reverse=True))


def build(profile: ImportProfile, reading: ProfileReading, masker: Masker) -> ProfileReport:
    """The report for a file the profile's header matched."""
    errored = Counter(reason for _, reason in reading.errors)
    totals: dict[str, tuple[int, Money]] = {}
    unmapped: dict[str, tuple[str, int]] = {}
    for row in reading.rows:
        if row.kind == UNRECOGNISED:
            wording = row.raw_type or ""
            key = norm(wording)
            first, count = unmapped.get(key, (wording, 0))
            unmapped[key] = (first, count + 1)
        elif row.amount is not None:
            count, total = totals.get(row.kind, (0, Money.zero(row.amount.currency)))
            totals[row.kind] = (count + 1, total + row.amount)
    show_type = text_column_shown(reading.type_wordings)
    shown = tuple(
        UnmappedType(masker.mask(w) if show_type else hidden_text(w), n)
        for w, n in sorted(unmapped.values(), key=lambda v: norm(v[0]))
    )
    warnings: list[str] = []
    if sum(reading.skipped.values()):
        warnings.append(SKIPPED_ROWS)
    if _mixed_order(reading):
        warnings.append(MIXED_DATE_ORDER)
    if reading.coverage is not None and (reading.coverage[1] - reading.coverage[0]).days < (
        SHORT_COVERAGE_DAYS
    ):
        warnings.append(SHORT_COVERAGE)
    return ProfileReport(
        profile.key,
        profile.version,
        profile.target,
        True,
        (),
        reading.read,
        dict(reading.skipped),
        dict(errored),
        tuple(KindTotal(k, n, t) for k, (n, t) in sorted(totals.items())),
        shown,
        sum(n for _, n in unmapped.values()),
        reading.coverage,
        reading.dated_rows,
        tuple(warnings),
    )


def with_warning(report: ProfileReport, code: str) -> ProfileReport:
    """The report with one more warning code (once)."""
    if code in report.warnings:
        return report
    return replace(report, warnings=(*report.warnings, code))


def snapshot_of(report: ProfileReport) -> dict[str, Any]:
    """What a test leaves behind with a saved profile: counts only. **No amount, no date, no text
    from the file**: a reading is never stored, only that the profile worked."""
    return {
        "header_found": report.header_found,
        "read": report.read,
        "skipped": dict(report.skipped),
        "errored": dict(report.errored),
        "kinds": {k.kind: k.rows for k in report.kinds},
        "unmapped_rows": report.unmapped_rows,
        "dated_rows": report.dated_rows,
        "warnings": list(report.warnings),
    }
