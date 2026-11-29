"""Match: a Document profile picks the figures out of a Document (ADR-0024 section 3).

Pure: a Document and a profile in, raw matches out. No database, no filesystem, no network, no AI.
The matcher and its vocabulary are closed: exact matching on the normalised label (a label is the
whole Line or the start of it), the ``same_row`` and ``next_line`` pairings, nothing fuzzy and no
patterns. **A label that matches more than once in its scope is ambiguous**: it is not filled.

What it returns is the raw text beside each label. Only ``checks`` turns text into a figure.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.model import Document, Line, Word, all_lines
from finance360.capabilities.documents.profile import (
    MAX_ROWS,
    FieldSpec,
    Profile,
    Section,
    TableSpec,
)
from finance360.capabilities.documents.text import normalise, tokens

#: A word that is only the start of an amount, which the next word completes.
_PREFIXES = frozenset({"$", "-", "(", "($", "-$", "$-"})


@dataclass(frozen=True)
class Hit:
    text: str  # the raw text beside the label
    page: int
    label: str  # the profile's label variant that matched
    #: For a field that ``repeats``: the raw text and page of every row, in reading order.
    rows: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Miss:
    reason: str  # one of the reading.py reason codes


@dataclass(frozen=True)
class RawCell:
    key: str  # the column's key
    text: str  # the words in the column's band, joined by single spaces (empty if none)
    box: r.Box | None


@dataclass(frozen=True)
class RawRow:
    page: int
    cells: tuple[RawCell, ...]  # one per column of the table, in the profile's order


@dataclass(frozen=True)
class TableHit:
    rows: tuple[RawRow, ...]
    skipped_lines: int
    crosses_page: bool


@dataclass(frozen=True)
class Matches:
    hits: dict[str, Hit]
    misses: dict[str, Miss]
    #: Each table of the profile: its raw rows, or why it was not found.
    tables: dict[str, TableHit | Miss] = field(default_factory=dict[str, "TableHit | Miss"])


def claims(document: Document, profile: Profile) -> bool:
    """True when every ``claim`` phrase appears in the document (normalised, in order)."""
    words = " ".join(normalise(w.text) for line in all_lines(document) for w in line.words)
    haystack = f" {' '.join(words.split())} "
    return all(f" {normalise(phrase)} " in haystack for phrase in profile.claim)


def _label_end(line: Line, label: str) -> int | None:
    """If the Line starts with ``label``, the index of the word that completes it, else ``None``."""
    wanted = tokens(label)
    seen: list[str] = []
    for index, word in enumerate(line.words):
        seen.extend(tokens(word.text))
        if len(seen) >= len(wanted):
            return index if seen[: len(wanted)] == wanted else None
    return None


def _find(lines: list[Line], labels: tuple[str, ...]) -> list[tuple[int, int, str]]:
    """Every Line (once) that starts with one of the labels: (line index, end word, label)."""
    found: list[tuple[int, int, str]] = []
    for i, line in enumerate(lines):
        # The longest variant that fits wins, so "Gross pay" is not read as "Gross" plus a value.
        for label in sorted(labels, key=lambda lb: -len(tokens(lb))):
            end = _label_end(line, label)
            if end is not None:
                found.append((i, end, label))
                break
    return found


def _bounds(lines: list[Line], section: Section) -> tuple[int, int] | str:
    """The index range strictly between the section's start and end labels, or a reason code."""
    starts = _find(lines, (section.start,))
    if len(starts) != 1:
        return r.AMBIGUOUS if starts else r.SECTION_NOT_FOUND
    first = starts[0][0] + 1
    stop = len(lines)
    if section.end:
        ends = [i for i, _, _ in _find(lines, (section.end,)) if i >= first]
        if ends:
            stop = ends[0]
    return first, stop


def _scope(lines: list[Line], section: Section) -> list[Line] | str:
    """The Lines strictly between the section's start and end labels, or a reason code."""
    bounds = _bounds(lines, section)
    return bounds if isinstance(bounds, str) else lines[bounds[0] : bounds[1]]


def _candidate(words: list[str], kind: str) -> str:
    """The value text from the words paired to a label."""
    if kind != "money" or not words:
        return " ".join(words)
    if words[0] in _PREFIXES and len(words) > 1:
        return words[0] + words[1]
    return words[0]


def _match_field(spec: FieldSpec, scope: list[Line], whole: list[Line]) -> Hit | Miss:
    found = _find(scope, spec.labels)
    if not found:
        return Miss(r.LABEL_NOT_FOUND)
    if len(found) > 1 and not spec.repeats:
        return Miss(r.AMBIGUOUS)
    rows: list[tuple[str, int, str]] = []
    for index, end, label in found:
        line = scope[index]
        if spec.pair == "same_row":
            words = [w.text for w in line.words[end + 1 :]]
            page = line.page
        else:  # next_line: the Line below the label's, in the document
            position = next(i for i, other in enumerate(whole) if other is line)
            below = whole[position + 1] if position + 1 < len(whole) else None
            words = [w.text for w in below.words] if below else []
            page = below.page if below else line.page
        text = _candidate(words, spec.type)
        if not text:  # one empty row makes the whole figure unreliable
            return Miss(r.NO_VALUE)
        rows.append((text, page, label))
    first = rows[0]
    if not spec.repeats:
        return Hit(first[0], first[1], first[2])
    return Hit(first[0], first[1], first[2], tuple((t, p) for t, p, _ in rows))


def match(document: Document, profile: Profile) -> Matches:
    """Pick every field of the profile out of the document."""
    lines = list(all_lines(document))
    sections = {s.key: _scope(lines, s) for s in profile.sections}
    hits: dict[str, Hit] = {}
    misses: dict[str, Miss] = {}
    for spec in profile.fields:
        scope = lines if spec.section is None else sections[spec.section]
        if isinstance(scope, str):  # the section itself could not be found
            misses[spec.key] = Miss(r.SECTION_NOT_FOUND)
            continue
        outcome = _match_field(spec, scope, lines)
        if isinstance(outcome, Hit):
            hits[spec.key] = outcome
        else:
            misses[spec.key] = outcome
    tables = {t.key: _match_table(document, t, lines, profile) for t in profile.tables}
    return Matches(hits, misses, tables)


# --- tables (ADR-0034 section 1) -------------------------------------------------------------


@dataclass(frozen=True)
class _Span:
    """Where a column's header sits on the header Line: its first word's left edge and last
    word's right edge."""

    x0: float
    x1: float


def _word_tokens(line: Line) -> list[tuple[str, int]]:
    return [(token, i) for i, word in enumerate(line.words) for token in tokens(word.text)]


def _locate(flat: list[tuple[str, int]], variants: tuple[str, ...]) -> tuple[int, int] | None:
    """The first and last word index of the longest header variant that occurs in the Line as a
    contiguous run of tokens, exactly once; ``None`` if there is none or it occurs twice."""
    words = [t for t, _ in flat]
    for variant in sorted(variants, key=lambda v: -len(tokens(v))):
        wanted = tokens(variant)
        starts = [
            i
            for i in range(len(words) - len(wanted) + 1)
            if wanted and words[i : i + len(wanted)] == wanted
        ]
        if starts:
            if len(starts) > 1:
                return None
            return flat[starts[0]][1], flat[starts[0] + len(wanted) - 1][1]
    return None


def _header_spans(line: Line, table: TableSpec) -> list[_Span] | None:
    """One span per column (in the profile's order) if the Line holds every column's header, in
    separate places, else ``None``."""
    flat = _word_tokens(line)
    spans: list[_Span] = []
    for column in table.columns:
        located = _locate(flat, column.header)
        if located is None:
            return None
        spans.append(_Span(line.words[located[0]].x0, line.words[located[1]].x1))
    ordered = sorted(spans, key=lambda s: s.x0)
    if any(a.x1 > b.x0 for a, b in zip(ordered, ordered[1:], strict=False)):
        return None  # two columns found on the same words
    return spans


def _bands(spans: list[_Span]) -> list[tuple[float, float]]:
    """Each column's band (left, right), in the profile's column order: bounded by the midpoint
    between neighbouring headers, the first and last running to the page edges."""
    order = sorted(range(len(spans)), key=lambda i: spans[i].x0)
    bands: dict[int, tuple[float, float]] = {}
    for rank, i in enumerate(order):
        left = float("-inf")
        right = float("inf")
        if rank > 0:
            left = (spans[order[rank - 1]].x1 + spans[i].x0) / 2
        if rank < len(order) - 1:
            right = (spans[i].x1 + spans[order[rank + 1]].x0) / 2
        bands[i] = (left, right)
    return [bands[i] for i in range(len(spans))]


def _box(words: list[Word]) -> r.Box | None:
    if not words:
        return None
    return r.Box(
        min(w.x0 for w in words),
        max(w.x1 for w in words),
        min(w.top for w in words),
        max(w.bottom for w in words),
    )


def _row_of(line: Line, table: TableSpec, bands: list[tuple[float, float]]) -> RawRow | None:
    """The Line as a row, or ``None`` if no value column (a column that is not text) has a word."""
    cells: list[RawCell] = []
    has_value = False
    for column, (left, right) in zip(table.columns, bands, strict=True):
        words = [w for w in line.words if left <= (w.x0 + w.x1) / 2 < right]
        has_value = has_value or (column.type != "text" and bool(words))
        cells.append(RawCell(column.key, " ".join(w.text for w in words), _box(words)))
    return RawRow(line.page, tuple(cells)) if has_value else None


def _match_table(
    document: Document, table: TableSpec, lines: list[Line], profile: Profile
) -> TableHit | Miss:
    if not document.positional:
        return Miss(r.NO_POSITIONS)
    scope: list[Line] = lines
    stop_page = lines[-1].page if lines else 1  # the document's end, unless something ends it
    if table.section is not None:
        section = next(s for s in profile.sections if s.key == table.section)
        bounds = _bounds(lines, section)
        if isinstance(bounds, str):
            return Miss(r.SECTION_NOT_FOUND)
        scope = lines[bounds[0] : bounds[1]]
        if bounds[1] < len(lines):
            stop_page = lines[bounds[1]].page
    headers = [(i, spans) for i, line in enumerate(scope) if (spans := _header_spans(line, table))]
    if not headers:
        return Miss(r.HEADER_NOT_FOUND)
    if len(headers) > 1:
        return Miss(r.AMBIGUOUS)
    index, spans = headers[0]
    header_page = scope[index].page
    body = scope[index + 1 :]
    if table.end:
        ends = [i for i, _, _ in _find(body, table.end)]
        if ends:
            stop_page = body[ends[0]].page
            body = body[: ends[0]]
    rows: list[RawRow] = []
    skipped = 0
    bands = _bands(spans)
    for line in (ln for ln in body if ln.page == header_page):  # the header's page only
        row = _row_of(line, table, bands)
        if row is None:
            skipped += 1
        else:
            rows.append(row)
    if len(rows) > MAX_ROWS:
        return Miss(r.TOO_MANY_ROWS)
    if not rows:
        return Miss(r.NO_ROWS)
    return TableHit(tuple(rows), skipped, stop_page != header_page)
