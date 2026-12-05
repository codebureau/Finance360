"""Reading the cells of a column file: pure text in, values out (ADR-0036 section 1).

The CSV records, a day-first date in one of the closed formats and an amount as exact integer minor
units. Shared by the column-file Importer's reader (a plug-in, which may import a Capability) and by
the Import profile authoring checks in this Capability, so the two never disagree on what a cell
says. No session, database, network or filesystem; no float is created anywhere, including in
parsing. An error names a reason, never a cell's text.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date

from finance360.capabilities.imports.importer import ImporterError
from finance360.core.money import INT64_MAX, exponent

# Cell error reasons, as named in ADR-0036.
BAD_DATE, BAD_AMOUNT = "bad_date", "bad_amount"
TOO_MANY_DECIMALS, BOTH_OR_NEITHER = "too_many_decimals", "both_or_neither"
AMOUNT_TOO_LARGE = "amount_too_large"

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
