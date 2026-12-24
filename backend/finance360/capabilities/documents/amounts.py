"""Amounts as a statement prints them: money, a decimal, a percent (ADR-0024 section 4).

Pure parsers, shared by the matcher (is there a figure here?) and the checks (what exactly is it?).
Exact: a value that does not parse is ``None`` or a reason code, never rounded or guessed.
"""

from __future__ import annotations

import re
from decimal import Decimal

from finance360.capabilities.documents import reading as r
from finance360.core.money import BASE_CURRENCY, Money, MoneyError, parse_amount

# An amount as a statement prints it: $, a thousands separator (exactly three digits a group), up
# to two decimals, a leading minus (before or after the $) or brackets for a negative.
_MONEY = re.compile(
    r"""^(?P<open>\()?\s*(?P<neg1>-)?\s*\$?\s*(?P<neg2>-)?\s*
        (?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d{1,2}))?\s*(?P<close>\))?$""",
    re.VERBOSE,
)
#: Dashes a statement may print as a minus: hyphen, non-breaking hyphen, figure dash, en and em
#: dash, and the minus sign.
_DASHES = str.maketrans(dict.fromkeys("‐‑‒–—−", "-"))


def parse_money(text: str) -> Money | None:
    """Exact ``Money`` (AUD) from an amount as printed, or ``None`` if it is not one."""
    match = _MONEY.match(text.translate(_DASHES).strip())
    if match is None or bool(match["open"]) != bool(match["close"]):
        return None
    negatives = [bool(match["open"]), bool(match["neg1"]), bool(match["neg2"])]
    if sum(negatives) > 1:
        return None
    clean = match["whole"].replace(",", "") + (f".{match['frac']}" if match["frac"] else "")
    try:
        amount = parse_amount(clean, BASE_CURRENCY)
    except MoneyError:
        return None
    return -amount if any(negatives) else amount


_DECIMAL = re.compile(r"^\$?\s*(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d+))?$")
_PERCENT = re.compile(r"^(?P<whole>\d+)(?:\.(?P<frac>\d+))?\s*%?$")
_SIGNED_PERCENT = re.compile(r"^(?P<neg>-)?\s*(?P<whole>\d+)(?:\.(?P<frac>\d+))?\s*%?$")
#: The most decimal places a printed percent may have: parts per million is its resolution.
PERCENT_PLACES = 4
#: A percent is a count of parts per million (``core.rate``): 100% is this many.
PPM_PER_PERCENT = 10**PERCENT_PLACES
MAX_PERCENT_PPM = 100 * PPM_PER_PERCENT


def _negative(text: str) -> bool:
    return text.translate(_DASHES).strip().startswith(("-", "("))


def parse_decimal(text: str, scale: int | None = None) -> Decimal | str:
    """An exact non-negative ``Decimal`` (units, a unit price) from a cell as printed, or the
    reason code: ``not_a_number``, ``negative``, or ``too_precise`` (more decimal places than the
    target takes: never rounded)."""
    cleaned = text.translate(_DASHES).strip()
    match = _DECIMAL.match(cleaned)
    if match is None:
        digits = cleaned.lstrip("-(").rstrip(")")
        return r.NEGATIVE if _negative(text) and _DECIMAL.match(digits) else r.NOT_A_NUMBER
    frac = match["frac"] or ""
    if scale is not None and len(frac) > scale:
        return r.TOO_PRECISE
    return Decimal(match["whole"].replace(",", "") + (f".{frac}" if frac else ""))


def parse_percent(text: str) -> int | str:
    """Exact parts per million from ``62.5``, ``62.5%`` or ``62.5 %``, or the reason code:
    ``not_a_percent``, ``negative``, ``too_precise`` (over four decimal places) or
    ``out_of_range`` (above 100)."""
    cleaned = text.translate(_DASHES).strip()
    match = _PERCENT.match(cleaned)
    if match is None:
        digits = cleaned.lstrip("-(").rstrip(")")
        return r.NEGATIVE if _negative(text) and _PERCENT.match(digits) else r.NOT_A_PERCENT
    frac = match["frac"] or ""
    if len(frac) > PERCENT_PLACES:
        return r.TOO_PRECISE
    ppm = int(match["whole"]) * PPM_PER_PERCENT + int(frac.ljust(PERCENT_PLACES, "0"))
    return ppm if ppm <= MAX_PERCENT_PPM else r.OUT_OF_RANGE


def parse_signed_percent(text: str) -> int | str:
    """Exact parts per million from ``-3.25``, ``-3.25%`` or ``8.5``: as ``parse_percent`` but a
    leading minus is allowed (a published return can be negative), with the same four decimal
    places. The reason codes are ``not_a_percent``, ``too_precise`` and ``out_of_range`` (a
    figure at or below -100% or above 100%: the range of a ``Rate``)."""
    match = _SIGNED_PERCENT.match(text.translate(_DASHES).strip())
    if match is None:
        return r.NOT_A_PERCENT
    frac = match["frac"] or ""
    if len(frac) > PERCENT_PLACES:
        return r.TOO_PRECISE
    ppm = int(match["whole"]) * PPM_PER_PERCENT + int(frac.ljust(PERCENT_PLACES, "0"))
    if match["neg"]:
        ppm = -ppm
    return ppm if -MAX_PERCENT_PPM < ppm <= MAX_PERCENT_PPM else r.OUT_OF_RANGE


def has_figure(text: str, kind: str) -> bool:
    """True when a cell's text holds a figure of the column's type: it parses, or it is a figure the
    target would refuse (negative, too precise, above 100%), which is still worth naming. A word
    that is not a figure (a note, a dash) is not one. ``text`` columns hold no figure."""
    if kind == "money":
        return parse_money(text) is not None
    if kind == "decimal":
        parsed = parse_decimal(text)
        return not isinstance(parsed, str) or parsed in (r.NEGATIVE, r.TOO_PRECISE)
    if kind == "percent":
        parsed = parse_percent(text)
        return not isinstance(parsed, str) or parsed in (r.NEGATIVE, r.TOO_PRECISE, r.OUT_OF_RANGE)
    if kind == "signed_percent":
        parsed = parse_signed_percent(text)
        return not isinstance(parsed, str) or parsed in (r.TOO_PRECISE, r.OUT_OF_RANGE)
    return False
