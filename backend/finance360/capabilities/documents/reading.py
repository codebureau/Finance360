"""The Reading: what a Document profile found in a Document, and whether it can be trusted
(ADR-0024 section 4).

A Reading is returned to the screen and then forgotten: it is never stored. It carries the figures
found (value, page, the profile's label that matched) and the figures not found (with a reason code
and whether the profile requires them). **Nothing in it but ``Found.value`` comes from the
document**; a reason and a check message are fixed wording that names keys, never values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finance360.core.money import Money

#: Outcomes.
#: No profile claims the document.
UNRECOGNISED = "unrecognised"
#: A profile claimed it but a required figure is missing; the figures that were found are still
#: returned, to fill what can be filled.
NEEDS_REPAIR = "needs_repair"
#: Required figures found; a check disagrees or an optional figure is missing.
WARNINGS = "warnings"
#: Everything found and every check passed (still not stored).
OK = "ok"

#: How a figure was found.
READ = "read"  # beside its label
ABSENT = "absent"  # the statement omits a nil line: taken as zero

#: Why a figure was not found.
LABEL_NOT_FOUND = "label_not_found"
AMBIGUOUS = "ambiguous"  # the label matched more than once in its scope
NO_VALUE = "no_value"  # the label is there with nothing paired to it
SECTION_NOT_FOUND = "section_not_found"
NOT_AN_AMOUNT = "not_an_amount"
NOT_A_YEAR = "not_a_year"
NEGATIVE = "negative"
NOT_NEGATIVE = "not_negative"  # a printed_negative amount that the document prints positive
TOO_FEW_FIGURES = "too_few_figures"  # the nth figure is not there (ADR-0035 section 3)
TOO_LONG = "too_long"
NOT_A_DATE = "not_a_date"
NOT_A_NUMBER = "not_a_number"  # a decimal cell (units, a unit price) that is not one
NOT_A_PERCENT = "not_a_percent"
TOO_PRECISE = "too_precise"  # more decimal places than the target takes: never rounded
OUT_OF_RANGE = "out_of_range"  # a percent above 100
EMPTY = "empty"  # a cell with nothing in its column
UNMAPPED_LABEL = "unmapped_label"  # a row's wording that the profile's map does not name

#: Why a table was not found (ADR-0034 section 4).
HEADER_NOT_FOUND = "header_not_found"
NO_POSITIONS = "no_positions"  # pasted text has no page geometry
NO_ROWS = "no_rows"
TOO_MANY_ROWS = "too_many_rows"

#: A table's status.
TABLE_READ = "read"
TABLE_NOT_FOUND = "not_found"

#: Check results.
AGREE = "agree"
DISAGREE = "disagree"
SKIPPED = "skipped"  # a part is missing, so the sum could not be checked


@dataclass(frozen=True)
class Part:
    """One source row of a figure that adds up several (a field that ``repeats``)."""

    page: int  # 1-based
    value: Money | str


@dataclass(frozen=True)
class Found:
    key: str
    #: Money for money, text for text, the year a period ends in for fy, a date for date.
    value: Money | str | int | date
    page: int  # 1-based; 0 when the line was absent. A repeated figure: the first row's page
    label: str  # the profile's label variant that matched; empty when absent
    how: str = READ
    #: Every source row, in reading order, for a field that ``repeats`` (empty otherwise).
    parts: tuple[Part, ...] = ()


@dataclass(frozen=True)
class NotFound:
    key: str
    reason: str
    required: bool


@dataclass(frozen=True)
class Check:
    kind: str  # "sum", "period", "rows" or "target" (the form's own check)
    status: str  # AGREE, DISAGREE or SKIPPED
    fields: tuple[str, ...]  # the total first, then its parts (for a period, the period field)
    message: str
    #: Parts the document did not state that the sum counted as zero (the profile says so per
    #: field), so the person can see what the check assumed.
    assumed_zero: tuple[str, ...] = ()
    #: A row check only (the target owns it): sum minus the target, signed integers in unit
    #: (minor or ppm), and the tolerance allowed. None for any other check. The
    #: residual is reported, never added to a row or taken out of one (ADR-0034 section 5).
    residual: int | None = None
    tolerance: int | None = None
    unit: str | None = None


@dataclass(frozen=True)
class Box:
    """A cell's words' extent on its page. Geometry, so floats are allowed (see model)."""

    x0: float
    x1: float
    top: float
    bottom: float


@dataclass(frozen=True)
class Cell:
    key: str  # the column's key
    found: bool
    text: str  # as printed (whitespace-normalised); empty when the column had no word
    #: Money, a Decimal, parts per million (an int) for a percent, or text; None when
    #: not found. For a mapped text column, the vocabulary key chosen.
    value: Money | Decimal | int | str | None
    reason: str | None  # why it was not found
    box: Box | None


@dataclass(frozen=True)
class RowRead:
    index: int  # 0-based, in reading order
    page: int  # 1-based
    cells: tuple[Cell, ...]

    @property
    def partial(self) -> bool:
        return any(not c.found for c in self.cells)


@dataclass(frozen=True)
class TableRead:
    key: str
    status: str  # TABLE_READ or TABLE_NOT_FOUND
    reason: str | None
    required: bool
    rows: tuple[RowRead, ...]
    #: Lines under the header that are not rows (a sub-heading, a wrapped name, a footer).
    skipped_lines: int
    #: The table's end is not on the header's page: only that page's rows are read.
    crosses_page: bool


@dataclass(frozen=True)
class Reading:
    outcome: str
    profile_key: str | None
    profile_version: int | None
    found: tuple[Found, ...]
    not_found: tuple[NotFound, ...]
    checks: tuple[Check, ...]
    tables: tuple[TableRead, ...] = ()
