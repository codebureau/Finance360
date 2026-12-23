"""The Own return of a super Account for one financial year (ADR-0040 section 3). Pure.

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
"""

from __future__ import annotations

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
