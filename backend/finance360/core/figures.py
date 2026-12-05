"""What counts as a figure in free text: a currency amount or a run of six or more digits.

One definition, shared (ADR-0021 section 3, ADR-0032 section 6): the AI gateway's redaction
replaces such text before it leaves the instance, and an Answer rating's note is refused if it
holds any. Pure: no database and no Capability, so ``capabilities.ai`` and
``capabilities.questions`` can both use it without depending on each other.
"""

from __future__ import annotations

import re

_CURRENCY = r"(?:A\$|US\$|NZ\$|\$|AUD|USD|NZD)"
#: A currency amount: ``$1,234``, ``AUD 500``, ``1,200 dollars``, ``2k``.
AMOUNT = (
    rf"{_CURRENCY}\s?\d+(?:,\d{{3}})*(?:\.\d+)?(?:\s?[km]\b)?"
    r"|\d+(?:,\d{3})*(?:\.\d+)?\s?(?:AUD|USD|NZD|dollars?)\b"
    r"|\b\d+(?:\.\d+)?[km]\b"
)
#: Six or more digits, in one run or split by whitespace (a space, a tab, a line break, a
#: non-breaking space), a slash, an underscore or a dash of any kind (an account number,
#: ``123/456/789``, ``12 3456``). ``.`` and ``,`` never join digits: they make money.
DIGITS = r"\d(?:(?:\s+|[/_\u2010-\u2015\u2212-])?\d){5,}"
#: A date (2026-11-06) or financial year (2026-27) is not a number worth hiding.
ISO_DATE = r"\d{4}-\d{2}(?:-\d{2})?"
#: Nor is a slash date: a one or two digit day and month and a two or four digit year
#: (31/12/2025, 31/12/25, 1/2/2026). Protected by shape, so ``123/456/789`` is not one.
SLASH_DATE = r"\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})"
DATE_LIKE = re.compile(f"{ISO_DATE}|{SLASH_DATE}")

_AMOUNT = re.compile(AMOUNT, re.IGNORECASE)
_DIGITS = re.compile(DIGITS)


def has_digit_run(text: str) -> bool:
    """Whether ``text`` holds a run of six or more digits (one run, or split by whitespace, dashes,
    slashes or underscores: ``123/456/789``), leaving out a date or financial year
    (``31/12/2025``)."""
    return any(not DATE_LIKE.fullmatch(m.group(0)) for m in _DIGITS.finditer(text))


def has_identifier_run(text: str) -> bool:
    """Whether ``text`` could hold an account number, ABN or TFN: a run of six digits (see
    ``has_digit_run``), or of nine once spaces and dashes are removed. The real-data guard shared
    by Document profiles and Import profiles: a profile holds no values."""
    return has_digit_run(text) or re.search(r"\d{9,}", re.sub(r"[\s\-]", "", text)) is not None


def has_figure(text: str) -> bool:
    """Whether ``text`` carries a currency amount or a run of six or more digits."""
    return bool(_AMOUNT.search(text)) or has_digit_run(text)
