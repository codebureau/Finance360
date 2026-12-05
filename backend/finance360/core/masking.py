"""Masking a document's words before they leave the host (ADR-0027 section 4).

Pure: no database, no Capability. The names to hide are handed in. Every mask keeps the text's
length, so word positions on the page still line up and a reader can see that something was there:

* an e-mail address, a name (Household, Member, Account, institution; whole words, case-insensitive,
  longest first) and an Account identifier (whitespace and ``-`` ignored)      -> ``*`` for each
  character, spaces kept. Two kinds of name also hide their variants (issue #149):
  a **person** name by each token of 3 or more characters, and a longer given name followed by the
  rest of the name ("Samuel Citizen" for a held "Sam Citizen"; "Annual" alone is never hidden);
  an **institution** name with or without a closed list of generic suffixes (``GENERIC_SUFFIXES``:
  "Example Super" also hides "Example Super Fund Pty Ltd" and "Example Fund", but a one-word core
  like "Example" is hidden alone only when the held name is just that word). A generic word is never
  masked on its own unless a held name is exactly that word, so a "Super" or "Fund" label survives
* an ABN, a TFN or any run of six or more digits that is not money, in one run or split by
  whitespace (a tab, a line break, a non-breaking space), dashes of any kind, slashes or underscores
  (an account, member or reference number, a BSB and account number,
  ``123/456/789``)                                                              -> ``#`` for each
  digit, the separators kept
* **a column of free text** in a column file (``text_column_shown``, ADR-0036 section 5): shown only
  when it holds ``TEXT_MAX_DISTINCT`` or fewer distinct values, each ``TEXT_MAX_CHARS`` characters
  or fewer (a Type column qualifies, a Description column does not); otherwise each cell is
  ``<text, n chars>``, so employer and payee names never leave the host
* **kept:** money (a ``$`` amount, a number with ``,`` thousands or a ``.`` decimal), a date
  (``2026-11-06``; ``31/12/2025``, ``31/12/25`` and ``1/2/2026``, which are digits split by
  slashes as well, so they are protected by shape: a day and a month of one or two digits, then a
  two or four digit year) and a financial year (``2026-27``). ``.`` and ``,`` never join digits
  into a run: they make money. A run at the end of one line and one at the start of the next are
  one run (``mask_lines``).

Money is kept because a draft profile needs the figures to be right; masking is irreversible and not
tokenised. A name that is not in the vocabulary cannot be caught: that is said where this is used.
The digit-run, date and name patterns are the AI redaction's (``core.figures``, shared with
``capabilities.ai.redact``), so the two never disagree on what a name or a long number is.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from finance360.core.figures import DIGITS, ISO_DATE, SLASH_DATE

#: A column file's text column is shown only with this few distinct values, each this short.
TEXT_MAX_DISTINCT = 12
TEXT_MAX_CHARS = 40

DIGIT_MASK = "#"
TEXT_MASK = "*"

#: Characters a name or identifier may not touch, so "Al" never hides the start of "Albany".
WORD = "A-Za-z0-9"
EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"

#: An amount that is money by its shape: ``$1234``, ``1,234`` or ``12.50``. A bare run of digits
#: is not money, however it is labelled.
_MONEY = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+")
#: A date (2026-11-06), a financial year (2026-27) or a slash date (31/12/2025, 1/2/2026),
#: as ``core.figures`` has them, standing alone: no digit, and no dash or slash, beside it.
_DATE = re.compile(rf"(?<![\d-]){ISO_DATE}(?!\d)|(?<![\d/]){SLASH_DATE}(?![\d/])")
#: An ABN (11 digits) and a TFN (8 or 9), with the spacing a printed one may have. Any single-spaced
#: one is also a digit run; these catch looser spacing.
_ABN = r"\d{2}[ \t-]{0,3}\d{3}[ \t-]{0,3}\d{3}[ \t-]{0,3}\d{3}"
_TFN = r"\d{3}[ \t-]{0,3}\d{3}[ \t-]{0,3}\d{2,3}"
_NUMBERS = re.compile(rf"(?<!\d)(?:{_ABN}|{_TFN})(?!\d)|{DIGITS}")
_EMAIL = re.compile(EMAIL)

#: The generic words an institution name may gain or lose (a statement says "Example Super Fund Pty
#: Ltd" for a held "Example Super"). Closed: nothing outside it is guessed at.
GENERIC_SUFFIXES = ("Fund", "Super", "Superannuation", "Pty", "Ltd", "Limited")
#: A name part shorter than this ("Al") would mangle ordinary words, so it is not masked alone.
MIN_NAME_TOKEN = 3

_GENERIC = {w.casefold() for w in GENERIC_SUFFIXES}
_SUFFIX = r"(?:\s+(?:" + "|".join(sorted(GENERIC_SUFFIXES, key=len, reverse=True)) + r")\.?)"
_SUFFIX_RUN = _SUFFIX + "*"
_SUFFIX_RUN_ONE_OR_MORE = _SUFFIX + "+"

_BLANK = "\x00"  # stands in for text already dealt with, so a digit run cannot span it


def name_pattern(text: str) -> str:
    """A name as a pattern: its parts in order, any whitespace between them."""
    return r"\s+".join(re.escape(part) for part in text.split())


def identifier_pattern(text: str) -> str:
    """An identifier as a pattern: its characters in order, an optional space or dash between."""
    return r"[ -]?".join(re.escape(ch) for ch in text if not ch.isspace())


def _spans(pattern: re.Pattern[str] | None, scan: str) -> list[tuple[int, int]]:
    return [] if pattern is None else [(m.start(), m.end()) for m in pattern.finditer(scan)]


def _blank(scan: list[str], spans: Iterable[tuple[int, int]]) -> None:
    for start, end in spans:
        scan[start:end] = _BLANK * (end - start)


def person_pattern(text: str) -> str:
    """A person's name: the whole name, and its first token (the given name) with any letters
    after it **when the rest of the name follows**, so "Sam Citizen" also hides "Samuel Citizen"
    but a held "Ann" never hides "Annual" on its own."""
    tokens = text.split()
    first = tokens[0]
    body = name_pattern(text)
    if len(first) >= MIN_NAME_TOKEN and len(tokens) > 1:
        body += rf"|{re.escape(first)}[A-Za-z]*\s+{name_pattern(' '.join(tokens[1:]))}"
    return body


def institution_pattern(text: str) -> str:
    """An institution's name as held, and the same name with generic suffixes added or removed.
    Held "Example Trust Super Fund" hides "Example Trust", "Example Trust Super" and "Example Trust
    Limited". A one-word core ("Example" of "Example Super") is hidden only with a suffix after it,
    so a held "Australian Super" never hides "Australian" on its own. A name made only of generic
    words is not expanded."""
    tokens = text.split()
    core = list(tokens)
    while core and core[-1].casefold() in _GENERIC:
        core.pop()
    if not core:
        return name_pattern(text)
    if len(core) == 1:
        run = _SUFFIX_RUN if len(tokens) == 1 else _SUFFIX_RUN_ONE_OR_MORE
        return name_pattern(core[0]) + run
    return name_pattern(" ".join(core)) + _SUFFIX_RUN


def _tokens(texts: Iterable[str]) -> set[str]:
    """Each part of 3 or more characters of each name, kept whole."""
    return {t for text in texts for t in text.split() if len(t) >= MIN_NAME_TOKEN}


class Masker:
    """Masks text with one set of names. Build it once per call; it holds no state between texts.

    ``names`` are hidden exactly, ``people`` (Member names) by whole name, by each token and by a
    given-name prefix, ``institutions`` with generic suffixes added or removed."""

    def __init__(
        self,
        names: Iterable[str] = (),
        identifiers: Iterable[str] = (),
        *,
        people: Iterable[str] = (),
        institutions: Iterable[str] = (),
    ) -> None:
        people = [p for p in people if p and p.strip()]
        self._names = self._compile(
            [
                *((t, name_pattern(t)) for t in names),
                *((t, person_pattern(t)) for t in people),
                *((t, name_pattern(t)) for t in _tokens(people)),
                *((t, institution_pattern(t)) for t in institutions),
            ]
        )
        self._identifiers = self._compile((t, identifier_pattern(t)) for t in identifiers)

    @staticmethod
    def _compile(items: Iterable[tuple[str, str]]) -> re.Pattern[str] | None:
        clean = {" ".join(t.split()): body for t, body in items if t and t.strip()}
        if not clean:
            return None
        parts = [
            f"(?<![{WORD}])(?:{clean[t]})(?![{WORD}])"  # longest first, so the whole name wins
            for t in sorted(clean, key=len, reverse=True)
        ]
        return re.compile("|".join(parts), re.IGNORECASE)

    def mask(self, text: str) -> str:
        """``text`` with names, e-mail, identifiers and non-money digit runs hidden; same length."""
        out = list(text)
        scan = list(text)
        secret = [
            *_spans(_EMAIL, text),
            *_spans(self._identifiers, text),
            *_spans(self._names, text),
        ]
        for start, end in secret:
            for i in range(start, end):
                if not text[i].isspace():
                    out[i] = TEXT_MASK
        protected = [*_spans(_MONEY, text), *_spans(_DATE, text)]
        _blank(scan, protected)
        for start, end in _spans(_NUMBERS, "".join(scan)):
            for i in range(start, end):
                if out[i].isdigit():
                    out[i] = DIGIT_MASK
        return "".join(out)

    def mask_lines(self, lines: Sequence[Sequence[str]]) -> list[list[str]]:
        """Each word masked as part of the text it sits in (words joined by single spaces, lines
        too), so a number split across words (an ABN in four groups) or across a line break, or a
        name over two words, is still caught. Every word keeps its length."""
        flat = [w for line in lines for w in line]
        masked = self.mask(" ".join(flat))
        out: list[list[str]] = []
        position = 0
        for line in lines:
            row: list[str] = []
            for word in line:
                row.append(masked[position : position + len(word)])
                position += len(word) + 1
            out.append(row)
        return out


def text_column_shown(values: Iterable[str]) -> bool:
    """Whether a column of free text may be shown (after masking): ``TEXT_MAX_DISTINCT`` or fewer
    distinct non-blank values, each ``TEXT_MAX_CHARS`` characters or fewer. Values are compared
    trimmed. Pure: the caller passes every cell of the column in the file, not just a window, so the
    answer is the same whichever rows are read."""
    distinct = {v.strip() for v in values if v.strip()}
    return len(distinct) <= TEXT_MAX_DISTINCT and all(len(v) <= TEXT_MAX_CHARS for v in distinct)


def hidden_text(cell: str) -> str:
    """What stands for a text cell that is not shown: its length only, ``<text, 12 chars>``. A
    blank cell stays blank (there is nothing to hide)."""
    return f"<text, {len(cell)} chars>" if cell.strip() else ""
