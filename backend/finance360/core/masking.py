"""Masking a document's words before they leave the host (ADR-0027 section 4).

Pure: no database, no Capability. The names to hide are handed in. Every mask keeps the text's
length, so word positions on the page still line up and a reader can see that something was there:

* an e-mail address, a name (Household, Member, Account, institution; whole words, case-insensitive,
  longest first) and an Account identifier (whitespace and ``-`` ignored)      -> ``*`` for each
  character, spaces kept
* an ABN, a TFN or any run of six or more digits that is not money, in one run or split by single
  spaces, dashes or slashes (an account, member or reference number, a BSB and account number,
  ``123/456/789``)                                                              -> ``#`` for each
  digit, the separators kept
* **kept:** money (a ``$`` amount, a number with ``,`` thousands or a ``.`` decimal), a date
  (``2026-11-06``; ``31/12/2025``, ``31/12/25`` and ``1/2/2026``, which are digits split by
  slashes as well, so they are protected by shape: a day and a month of one or two digits, then a
  two or four digit year) and a financial year (``2026-27``). ``.`` and ``,`` never join digits
  into a run: they make money.

Money is kept because a draft profile needs the figures to be right; masking is irreversible and not
tokenised. A name that is not in the vocabulary cannot be caught: that is said where this is used.
The digit-run, date and name patterns are the AI redaction's (``core.figures``, shared with
``capabilities.ai.redact``), so the two never disagree on what a name or a long number is.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence

from finance360.core.figures import DIGITS, ISO_DATE, SLASH_DATE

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


class Masker:
    """Masks text with one set of names. Build it once per call; it holds no state between texts."""

    def __init__(self, names: Iterable[str] = (), identifiers: Iterable[str] = ()) -> None:
        self._names = self._compile(names, name_pattern)
        self._identifiers = self._compile(identifiers, identifier_pattern)

    @staticmethod
    def _compile(texts: Iterable[str], body: Callable[[str], str]) -> re.Pattern[str] | None:
        clean = {" ".join(t.split()) for t in texts if t and t.strip()}
        if not clean:
            return None
        parts = [
            f"(?<![{WORD}]){body(t)}(?![{WORD}])"  # longest first, so the whole name wins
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

    def mask_words(self, words: Sequence[str]) -> list[str]:
        """Each word masked as part of the line it sits in (words joined by single spaces), so a
        number split across words (an ABN in four groups) or a name over two words is still caught.
        Every word keeps its length."""
        masked = self.mask(" ".join(words))
        out: list[str] = []
        position = 0
        for word in words:
            out.append(masked[position : position + len(word)])
            position += len(word) + 1
        return out
