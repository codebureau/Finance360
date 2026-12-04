"""Reading a column file through an Import profile: pure bytes -> rows (ADR-0036 sections 1-3).

No session, database, network, filesystem or audit, and no format-specific code: every layout is a
profile, passed in as an argument like ``config``. Every row of the file ends **read**, **skipped
for a stated reason** or **errored**; nothing is silently dropped. Money is integer minor units
through the shared ``Money`` type; no float is created anywhere, including in parsing.

* A row's sign must match its kind's expected sign (``sign_unexpected``): the Importer errors and
  never flips a sign.
* A Type the profile does not map is not guessed: the row is ``unrecognised`` (the pseudo-kind the
  investment platform Importer also uses), which blocks commit until the profile is corrected.
* Coverage is the earliest to the latest date of every dated row, skipped rows included.
* Rows are ordered by date after reading; ties keep file order. ``row_no`` is the record's position
  in the file (the header is a record), so a message can name it.

An error message names a row and a reason, never a cell's text.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from finance360.capabilities.imports import targets
from finance360.capabilities.imports.importer import (
    UNRECOGNISED,
    CanonicalRow,
    ImporterError,
    ParsedFile,
)
from finance360.capabilities.imports.profile import ImportProfile, norm
from finance360.core.money import INT64_MAX, Money, exponent

# Skip reasons (counted) and error reasons (block the file), as named in ADR-0036.
BLANK, UNDATED, ZERO_AMOUNT, SKIPPED_TYPE = "blank", "undated", "zero_amount", "skipped_type"
BAD_DATE, BAD_AMOUNT = "bad_date", "bad_amount"
TOO_MANY_DECIMALS, BOTH_OR_NEITHER = "too_many_decimals", "both_or_neither"
SIGN_UNEXPECTED, AMOUNT_TOO_LARGE = "sign_unexpected", "amount_too_large"

SKIP_WORDS = {
    BLANK: "blank",
    UNDATED: "with no date",
    ZERO_AMOUNT: "of zero amount",
    SKIPPED_TYPE: "of an ignored type",
}
ERROR_WORDS = {
    BAD_DATE: "the date is not in a format the profile lists",
    BAD_AMOUNT: "the amount is not a number",
    TOO_MANY_DECIMALS: "the amount has more decimal places than the currency",
    BOTH_OR_NEITHER: "the debit and credit columns must hold exactly one figure",
    SIGN_UNEXPECTED: "the amount's sign does not suit its type",
    AMOUNT_TOO_LARGE: "the amount is too large to hold",
}
#: The most errored rows an error message names.
MAX_NAMED = 10

_MONTHS = {
    m: n
    for n, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
_DATE_PATTERNS = {
    "YYYY-MM-DD": re.compile(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})", re.ASCII),
    "DD/MM/YYYY": re.compile(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})", re.ASCII),
    "DD/MM/YY": re.compile(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{2})", re.ASCII),
    "D MMM YYYY": re.compile(r"([0-9]{1,2}) ([A-Za-z]{3}) ([0-9]{4})", re.ASCII),
    "DD-MMM-YYYY": re.compile(r"([0-9]{1,2})-([A-Za-z]{3})-([0-9]{4})", re.ASCII),
}
_NUMBER = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]+))?", re.ASCII)


class CellError(Exception):
    """A cell that cannot be read; ``reason`` is one of the error reasons above."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- cells -----------------------------------------------------------------------------------


def parse_date(text: str, formats: tuple[str, ...]) -> date | None:
    """The date in one of the profile's formats, tried in order, or ``None``. Day first always:
    ``03/04/2026`` is the 3rd of April and a month-first reading does not exist."""
    cleaned = text.strip()
    for fmt in formats:
        match = _DATE_PATTERNS[fmt].fullmatch(cleaned)
        if match is None:
            continue
        first, second, third = match.groups()
        try:
            if fmt == "YYYY-MM-DD":
                return date(int(first), int(second), int(third))
            month = _MONTHS.get(second.casefold()) if second.isalpha() else int(second)
            if month is None:
                continue
            year = 2000 + int(third) if fmt == "DD/MM/YY" else int(third)
            return date(year, month, int(first))
        except ValueError:  # 31/02: the next format may still read it
            continue
    return None


def parse_amount_cell(text: str, currency: str, symbol: str | None) -> int:
    """A printed amount as signed integer minor units. Raises ``CellError``.

    Accepts an optional leading sign and the profile's ``symbol`` in either order (``-$5.00``,
    ``$-5.00``), brackets for negative, and thousands commas. More decimal places than the
    currency has is ``too_many_decimals``: never rounded, even if the extra places are zeros. An
    amount beyond what Money holds (signed 64-bit minor units) is ``amount_too_large``."""
    rest, negatives = text.strip(), 0
    if rest.startswith("(") and rest.endswith(")"):
        rest, negatives = rest[1:-1].strip(), 1
    while True:
        before = rest
        if rest[:1] in ("-", "+"):
            negatives += rest[0] == "-"
            rest = rest[1:].lstrip()
        if symbol and rest.startswith(symbol):
            rest = rest[len(symbol) :].lstrip()
        if rest == before:
            break
    match = _NUMBER.fullmatch(rest)
    if match is None or negatives > 1:
        raise CellError(BAD_AMOUNT)
    places = exponent(currency)
    fraction = match.group(1) or ""
    if len(fraction) > places:
        raise CellError(TOO_MANY_DECIMALS)
    whole = rest.partition(".")[0].replace(",", "")
    digits = (whole + fraction.ljust(places, "0")).lstrip("0") or "0"
    # checked on length first, so a cell of thousands of digits never reaches int()
    if len(digits) > len(str(INT64_MAX)) or int(digits) > INT64_MAX:
        raise CellError(AMOUNT_TOO_LARGE)
    minor = int(digits)
    return -minor if negatives else minor


# --- the file --------------------------------------------------------------------------------


def records(content: bytes) -> list[list[str]]:
    """The file's records. UTF-8 (with or without a byte order mark), else Windows-1252-ish text."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    try:
        return [list(r) for r in csv.reader(io.StringIO(text, newline=""))]
    except csv.Error:
        raise ImporterError("The file is not a readable CSV.") from None


def _blank(record: list[str]) -> bool:
    return not any(cell.strip() for cell in record)


def _header_index(rows: list[list[str]]) -> int | None:
    return next((i for i, r in enumerate(rows) if not _blank(r)), None)


def claiming(content: bytes, profiles: list[ImportProfile]) -> list[ImportProfile]:
    """The profiles whose ``recognise.header`` wording is all on the file's first non-blank row.
    Never raises: a file that cannot be read is claimed by nothing."""
    try:
        rows = records(content)
    except ImporterError:
        return []
    start = _header_index(rows)
    if start is None:
        return []
    present = {norm(cell) for cell in rows[start]}
    return [p for p in profiles if {norm(h) for h in p.recognise} <= present]


@dataclass(frozen=True)
class Reading:
    """What one profile made of one file."""

    #: Read rows, ``unrecognised`` rows included, ordered by date then file order.
    rows: tuple[CanonicalRow, ...]
    #: Skip reason -> rows.
    skipped: dict[str, int]
    #: ``(row_no, reason)`` for each errored row, in file order.
    errors: tuple[tuple[int, str], ...]
    #: Earliest and latest date of every dated row, skipped rows included; ``None`` if none.
    coverage: tuple[date, date] | None
    #: Rows that are read and mapped to a kind (not ``unrecognised``).
    read: int


def _columns(header: list[str], profile: ImportProfile) -> dict[str, int]:
    """Header text -> column index, for the headers the profile reads. A header the row does not
    have, or has twice, is an ``ImporterError`` (a profile that claimed the file should not hit
    the first)."""
    found: dict[str, list[int]] = {}
    for index, cell in enumerate(header):
        found.setdefault(norm(cell), []).append(index)
    out: dict[str, int] = {}
    for wanted in profile.headers():
        places = found.get(norm(wanted), [])
        if len(places) != 1:
            raise ImporterError(
                f"The file does not have exactly one column for header {wanted!r} "
                f"(profile {profile.key!r})."
            )
        out[norm(wanted)] = places[0]
    return out


def read(content: bytes, profile: ImportProfile) -> Reading:
    """Read every row of ``content`` through ``profile``. Raises ``ImporterError`` when the header
    is not found; a bad row is an entry in ``errors``, not an exception."""
    target = targets.get(profile.target)
    if target is None:
        raise ImporterError(f"The profile {profile.key!r} names an unknown target.")
    rows = records(content)
    start = _header_index(rows)
    if start is None or not {norm(h) for h in profile.recognise} <= {norm(c) for c in rows[start]}:
        raise ImporterError(f"The file does not have the header of profile {profile.key!r}.")
    column = _columns(rows[start], profile)

    def cell(record: list[str], header: str) -> str:
        index = column[norm(header)]
        return record[index].strip() if index < len(record) else ""

    ccy, rules = profile.currency, profile.skip
    read_rows: list[CanonicalRow] = []
    skipped: Counter[str] = Counter()
    errors: list[tuple[int, str]] = []
    dates: list[date] = []
    mapped = 0

    for row_no, record in enumerate(rows[start + 1 :], start=start + 2):
        if _blank(record):
            if rules.blank:
                skipped[BLANK] += 1
            else:
                errors.append((row_no, BAD_DATE))
            continue
        date_text = cell(record, profile.date.header)
        if not date_text:
            if rules.undated:
                skipped[UNDATED] += 1
            else:
                errors.append((row_no, BAD_DATE))
            continue
        wording = cell(record, profile.type_header)
        when = parse_date(date_text, profile.date.formats)
        if norm(wording) in rules.types:
            skipped[SKIPPED_TYPE] += 1
            if when is not None:
                dates.append(when)
            continue
        if when is None:
            errors.append((row_no, BAD_DATE))
            continue
        dates.append(when)
        try:
            minor = _amount_of(record, cell, profile)
        except CellError as problem:
            errors.append((row_no, problem.reason))
            continue
        if minor == 0 and rules.zero_amount:
            skipped[ZERO_AMOUNT] += 1
            continue
        kind = profile.kind_of(wording)
        money = Money(minor, ccy)
        if kind is None:
            read_rows.append(
                CanonicalRow(row_no, when, UNRECOGNISED, amount=money, raw_type=wording)
            )
            continue
        expected = target.expected_sign(kind)
        if expected is None or not targets.sign_matches(expected, minor):
            errors.append((row_no, SIGN_UNEXPECTED))
            continue
        read_rows.append(CanonicalRow(row_no, when, kind, amount=money))
        mapped += 1

    read_rows.sort(key=lambda r: (r.occurred_on, r.row_no))
    coverage = (min(dates), max(dates)) if dates else None
    return Reading(tuple(read_rows), dict(skipped), tuple(errors), coverage, mapped)


def _amount_of(
    record: list[str], cell: Callable[[list[str], str], str], profile: ImportProfile
) -> int:
    """The row's signed cash effect in minor units. ``cell`` reads a header's cell of the row."""
    a = profile.amount
    if a.signed is not None:
        minor = parse_amount_cell(cell(record, a.signed), profile.currency, a.symbol)
        return -minor if a.negate else minor
    debit, credit = cell(record, a.debit or ""), cell(record, a.credit or "")
    if bool(debit) == bool(credit):
        raise CellError(BOTH_OR_NEITHER)
    minor = parse_amount_cell(debit or credit, profile.currency, a.symbol)
    if minor < 0:  # a debit or credit column holds a size; the column says which way it goes
        raise CellError(BAD_AMOUNT)
    return -minor if debit else minor


# --- the Importer's result -------------------------------------------------------------------


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def parsed_file(content: bytes, profile: ImportProfile) -> ParsedFile:
    """The file as a ``ParsedFile``, or an ``ImporterError`` that names each errored row and why
    (never a cell's text). Skipped rows are counted in a warning."""
    reading = read(content, profile)
    if reading.errors:
        named = "; ".join(f"row {n}: {ERROR_WORDS[why]}" for n, why in reading.errors[:MAX_NAMED])
        more = len(reading.errors) - MAX_NAMED
        raise ImporterError(
            f"{_plural(len(reading.errors), 'row', 'rows')} could not be read, so nothing was "
            f"staged. {named}" + (f"; and {more} more." if more > 0 else ".")
        )
    if reading.coverage is None:
        raise ImporterError("The file has no dated row, so it has no Coverage.")
    target = targets.get(profile.target)
    warnings: list[str] = []
    if sum(reading.skipped.values()):
        total = sum(reading.skipped.values())
        parts = ", ".join(
            f"{reading.skipped[why]} {SKIP_WORDS[why]}"
            for why in SKIP_WORDS
            if reading.skipped.get(why)
        )
        warnings.append(f"{_plural(total, 'row was', 'rows were')} skipped: {parts}.")
    if target is not None and not target.balance_source:
        warnings.append(targets.NOT_A_BALANCE)
    return ParsedFile(
        stream=target.stream if target else "cash",
        coverage_from=reading.coverage[0],
        coverage_to=reading.coverage[1],
        rows=reading.rows,
        warnings=tuple(warnings),
        profile_key=profile.key,
        profile_version=profile.version,
    )
