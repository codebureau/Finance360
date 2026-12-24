"""The Own return and the Option-mix return of a super Account for one financial year, and the gap
between them (ADR-0040 sections 3 and 5). Pure.

The simple method, on the four figures of a Super statement's balance roll:

    own return = investment returns / (opening + (contributions in - withdrawals) / 2)

that is, the year's earnings over the opening balance plus half the net money in, which assumes
money in and out was spread evenly through the year. It is all integer maths on minor units and the
result is a ``Rate`` (parts per million), rounded once (half to even) by ``round_div``. Nothing is
a float. Display rounding (two places of a percent) is the screen's.

Withdrawals are the statement's own, which include contributions tax and fees taken out of the
account, so this can sit below a fund's headline figure. The module says what it cannot work out
as a reason code, never a number: a first or part year (no opening balance), money out larger than
the base, or a result beyond +/-100%.

The **Option-mix return** is the return the Account would have had if each Investment option it held
earned its Published return, weighted by the stated year-end value of each option line:

    option-mix return = sum(value_i * published_i) / sum(value_i)

in integers (``round_div`` once). An option line with no value needs no Published return and is
ignored; a valued option with no Published return makes the result *incomplete*: it names them and
never guesses, averages or defaults. The **gap** is the Own return minus the Option-mix return, in
ppm, and is flagged only past ``RETURN_GAP_TOLERANCE``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from finance360.core.money import Money, round_div
from finance360.core.rate import PPM, Rate

#: Why an Own return was not worked out. Codes, not prose: the screen words them.
NO_OPENING = "no_opening"
DENOMINATOR_NOT_POSITIVE = "denominator_not_positive"
OUT_OF_RANGE = "out_of_range"
OwnReturnReason = Literal["no_opening", "denominator_not_positive", "out_of_range"]


@dataclass(frozen=True)
class OwnReturnInputs:
    """The four figures of a Super statement the Own return is worked from (one currency)."""

    opening: Money
    contributions_in: Money
    withdrawals: Money
    investment_returns: Money

    def __post_init__(self) -> None:
        currencies = {
            self.opening.currency,
            self.contributions_in.currency,
            self.withdrawals.currency,
            self.investment_returns.currency,
        }
        if len(currencies) != 1:
            raise ValueError("The four inputs of an Own return must share one currency.")


@dataclass(frozen=True)
class OwnReturn:
    """A worked Own return: exactly one of ``rate`` and ``reason`` is set."""

    rate: Rate | None
    reason: OwnReturnReason | None


def own_return(inputs: OwnReturnInputs) -> OwnReturn:
    """The Own return for one financial year, or the reason it cannot be worked out."""
    opening = inputs.opening.amount_minor
    if opening == 0:
        return OwnReturn(None, NO_OPENING)
    # The base doubled, so the half of the net money in stays an integer.
    base = 2 * opening + inputs.contributions_in.amount_minor - inputs.withdrawals.amount_minor
    if base <= 0:
        return OwnReturn(None, DENOMINATOR_NOT_POSITIVE)
    ppm = round_div(inputs.investment_returns.amount_minor * 2 * PPM, base)
    if not -PPM < ppm < PPM:
        return OwnReturn(None, OUT_OF_RANGE)
    return OwnReturn(Rate(ppm), None)


# --- the Option-mix return and the gap ----------------------------------------------------------

#: Why an Option-mix return was not worked out. Codes, not prose: the screen words them.
NO_OPTIONS = "no_options"
NO_OPTION_VALUE = "no_option_value"
INCOMPLETE = "incomplete"
OptionMixReason = Literal["no_options", "no_option_value", "incomplete"]

#: A gap between the Own return and the Option-mix return beyond this is flagged (strictly): one
#: percentage point (ADR-0040 section 5). A judgment, never an input to an Assumption.
RETURN_GAP_TOLERANCE = Rate(10_000)

#: The usual causes of a gap, shown beside the figures when one is flagged. One list so a test can
#: assert it; the screen words nothing else about why.
GAP_CAUSES: tuple[str, ...] = (
    "a large lump sum paid in or out",
    "an option switch part-way through the year",
    "fees and tax taken out of the account",
    "contributions that were not spread evenly through the year",
)


@dataclass(frozen=True)
class OptionLine:
    """One Investment option line as stated (name for the screen, value and Published return)."""

    name: str
    value: Money
    #: ``None``: the statement did not state it (not zero).
    published_return: Rate | None


@dataclass(frozen=True)
class OptionMixReturn:
    """A worked Option-mix return: ``rate`` is set, or ``reason`` (and, for ``incomplete``, the
    names of the valued options that lack a Published return)."""

    rate: Rate | None
    reason: OptionMixReason | None
    missing: tuple[str, ...] = ()


def option_mix_return(lines: Sequence[OptionLine]) -> OptionMixReturn:
    """The Option-mix return of one statement's option lines, or why it cannot be worked out."""
    if not lines:
        return OptionMixReturn(None, NO_OPTIONS)
    valued = [line for line in lines if line.value.amount_minor != 0]
    total = sum(line.value.amount_minor for line in valued)
    # A negative line cannot be a weight: it could push the result outside a Rate's range.
    if total <= 0 or any(line.value.amount_minor < 0 for line in valued):
        return OptionMixReturn(None, NO_OPTION_VALUE)
    missing = tuple(line.name for line in valued if line.published_return is None)
    if missing:
        return OptionMixReturn(None, INCOMPLETE, missing)
    weighted = sum(
        line.value.amount_minor * line.published_return.ppm
        for line in valued
        if line.published_return is not None
    )
    return OptionMixReturn(Rate(round_div(weighted, total)), None)


def return_gap(own: Rate | None, option_mix: Rate | None) -> int | None:
    """The Own return minus the Option-mix return in ppm, or ``None`` unless both exist."""
    if own is None or option_mix is None:
        return None
    return own.ppm - option_mix.ppm


def gap_flagged(gap: int | None) -> bool:
    """True only when there is a gap and it is strictly beyond ``RETURN_GAP_TOLERANCE``."""
    return gap is not None and abs(gap) > RETURN_GAP_TOLERANCE.ppm
