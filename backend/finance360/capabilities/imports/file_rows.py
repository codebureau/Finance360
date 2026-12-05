"""A column file's rows, masked, for the owner's own AI client to read (ADR-0036 section 5).

Pure: no database, no filesystem. ``read_file_rows`` is where a CSV's cells leave the host over MCP
(ADR-0027 section 4), so the rules are strict and decided here, once:

* **A date or an amount column is shown, masked.** A column is a date column only when every
  non-blank cell in the file is a date in one of the closed formats, and an amount column only when
  every one is an amount (``$``, ``A$``, thousands commas, brackets and a sign allowed). Its cells
  still pass through the Masker, which keeps money and dates but hides a bare run of six or more
  digits: a column of member or account numbers parses as whole-dollar amounts, and must not leave
  the host.
* **Any other column** is shown only if it has 12 or fewer distinct values, each 40 characters or
  fewer (``core.masking.text_column_shown``, over the whole file, so a window never changes the
  answer), and then **masked** with the household's names, e-mail, identifiers and digit runs (a
  number split over two cells or a line break is one run: ``Masker.mask_lines``). Otherwise each
  cell is ``<text, n chars>``: a Description column.
* **The header row** is shown as written, after the same masking.

The rows are numbered as the Importer numbers them: a row's number is its position in the file, the
header being a record, so a message about row 7 names the row shown as 7.
"""

from __future__ import annotations

from dataclasses import dataclass

from finance360.capabilities.imports import cells
from finance360.capabilities.imports.cells import CellError
from finance360.capabilities.imports.profile import DATE_FORMATS, SYMBOLS
from finance360.core.masking import Masker, hidden_text, text_column_shown

#: The most rows one call returns (ADR-0036 section 5).
MAX_ROWS = 30

DATE, AMOUNT, TEXT_SHOWN, TEXT_HIDDEN, EMPTY = "date", "amount", "text", "hidden", "empty"


@dataclass(frozen=True)
class FileRows:
    """A window of a file's rows, masked."""

    #: The header's position in the file (1-based; leading blank lines come before it).
    header_row: int
    header: tuple[str, ...]
    #: Each column: ``date``, ``amount``, ``text`` (shown, masked), ``hidden`` or ``empty``.
    columns: tuple[str, ...]
    #: ``(row number, cells)``, each row as wide as the header.
    rows: tuple[tuple[int, tuple[str, ...]], ...]
    #: Records after the header, blank ones included.
    row_count: int
    #: The row number to ask for next; ``None`` when this window reached the end.
    next_row: int | None


def _is_date(cell: str) -> bool:
    return cells.parse_date(cell, DATE_FORMATS) is not None


def _is_amount(cell: str) -> bool:
    for symbol in (None, *SYMBOLS):
        try:
            cells.parse_amount_cell(cell, "AUD", symbol)
        except CellError:
            continue
        return True
    return False


def column_kinds(body: list[list[str]], width: int) -> tuple[str, ...]:
    """Each column's treatment, from every non-blank cell of the file's body. Pure."""
    kinds: list[str] = []
    for index in range(width):
        values = [r[index].strip() for r in body if index < len(r) and r[index].strip()]
        if not values:
            kinds.append(EMPTY)
        elif all(_is_date(v) for v in values):
            kinds.append(DATE)
        elif all(_is_amount(v) for v in values):
            kinds.append(AMOUNT)
        elif text_column_shown(values):
            kinds.append(TEXT_SHOWN)
        else:
            kinds.append(TEXT_HIDDEN)
    return tuple(kinds)


def _blank(record: list[str]) -> bool:
    return not any(c.strip() for c in record)


def window(records: list[list[str]], masker: Masker, from_row: int = 1) -> FileRows:
    """At most ``MAX_ROWS`` rows from record ``from_row`` (1-based; a number at or before the header
    starts at the first row after it), masked as the module docstring says. A file with no
    non-blank record has an empty header and no rows."""
    start = next((i for i, r in enumerate(records) if not _blank(r)), None)
    if start is None:
        return FileRows(0, (), (), (), 0, None)
    body = records[start + 1 :]
    width = max([len(records[start]), *(len(r) for r in body)])
    kinds = column_kinds(body, width)
    first = max(from_row, start + 2)  # a record number
    chosen = [(n, records[n - 1]) for n in range(first, min(first + MAX_ROWS, len(records) + 1))]
    shown = [i for i, k in enumerate(kinds) if k in (DATE, AMOUNT, TEXT_SHOWN)]
    head = records[start]
    # The header is text whatever its column holds. Every shown cell (date, amount or text) is
    # masked, a row to a line, all together, so a number split over two cells or over a line break
    # is still one run, and a column of bare digit runs is hidden even though it parses as amounts.
    header = tuple(masker.mask_lines([[head[i] if i < len(head) else "" for i in range(width)]])[0])
    masked = masker.mask_lines(
        [[(r[i] if i < len(r) else "").strip() for i in shown] for _, r in chosen]
    )
    out: list[tuple[int, tuple[str, ...]]] = []
    for (number, record), cells_out in zip(chosen, masked, strict=True):
        by_column = dict(zip(shown, cells_out, strict=True))
        row: list[str] = []
        for i in range(width):
            cell = record[i] if i < len(record) else ""
            if kinds[i] in (DATE, AMOUNT, TEXT_SHOWN):
                row.append(by_column[i])
            elif kinds[i] == TEXT_HIDDEN:
                row.append(hidden_text(cell))
            else:
                row.append("")
        out.append((number, tuple(row)))
    last = chosen[-1][0] if chosen else first - 1
    return FileRows(
        start + 1,
        header,
        kinds,
        tuple(out),
        len(body),
        last + 1 if last < len(records) else None,
    )
