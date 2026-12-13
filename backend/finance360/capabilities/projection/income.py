"""Income streams in a projection: the type registry and the per-year cash flows (ADR-0017
sections 2, 4 and 5).

Pure functions over plain values: no database, no models, no Capability (the import-linter contract
that keeps the engine pure covers this module). The engine never sees a stream: ``flows`` expands
each into one ``Inflow`` per year it is in force (half-open ``[t, t+1)``), which the engine already
understands, so there is no engine change.

* **The type registry** is code, like ``behaviour_key``. M3 registers ``salary`` only. The
  tax-relevant kind (``employment`` for a salary) and the indexation (``real_wage_growth``) belong
  to the type, not to a column, so a tax capability reads them here without a migration.
* **Take-home pay** credits the stream's ``credit_category`` (cash) each year in force, grown by the
  real wage growth in one ``scale`` from the stored base: year ``t`` is
  ``base * (1 + g)^t``, rounded once, never compounded year on year.
* **Employer super (SG)** is added to the owner's ``superannuation`` line for each year a stream
  whose type pays it is in force: ``base * sg_rate * (1 - contributions_tax_rate)``, **rounded
  once**. The year's ``base`` is the gross grown the same way, less (when the stream's ``sg_base``
  is ``after_packaging``) that year's pre-tax packaging from its existing leases (ADR-0037
  section 5), never below nil. Salary sacrificed to super would always be added back, so it never
  reduces the base; it is not an input yet, so nothing is added back today. Not modelled:
  concessional caps, the maximum contribution base, salary-sacrifice super contributions, fund
  fees.

  The rule's source is a pointer for the maintainer to confirm, not something fetched and trusted:
  the ATO's super guarantee guidance on ordinary time earnings and the Superannuation Guarantee
  (Administration) Act 1992 on salary sacrifice. It is a rule of shape, not a Rule pack figure.
* **A stream's years** come from its start and end: a date or a Life event key of the owner. A date
  becomes a year index by the one rule of ``life_events.year_index`` (the first year starting on or
  after it), so a stream ending at ``retirement`` ends in the Member's retirement year.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from finance360.capabilities.projection import life_events
from finance360.capabilities.projection.input import Inflow

# The type registry is pure data in ``core.income_types`` (re-exported here) so that Tax can read
# it without importing projection (ADR-0019 section 1, the routine move it names).
from finance360.core.income_types import (
    BUSINESS as BUSINESS,
)
from finance360.core.income_types import (
    EMPLOYMENT as EMPLOYMENT,
)
from finance360.core.income_types import (
    GOVERNMENT as GOVERNMENT,
)
from finance360.core.income_types import (
    INVESTMENT as INVESTMENT,
)
from finance360.core.income_types import (
    REAL_WAGE_GROWTH as REAL_WAGE_GROWTH,
)
from finance360.core.income_types import (
    SALARY as SALARY,
)
from finance360.core.income_types import (
    TAX_KINDS as TAX_KINDS,
)
from finance360.core.income_types import (
    TYPES as TYPES,
)
from finance360.core.income_types import (
    StreamType as StreamType,
)
from finance360.core.money import Money, scale
from finance360.core.packaging import annual_amount, days_in_force, days_in_year
from finance360.core.rate import PPM, Rate

# --- the type registry ---------------------------------------------------------------------

SUPERANNUATION = "superannuation"


#: The Life event keys a stream may start or end at: those of its owner (``life_events.KINDS``).
EVENT_KEYS = life_events.KINDS
#: What a new salary ends at when it states no end (ADR-0017 section 2).
DEFAULT_END_EVENT = life_events.RETIREMENT


class IncomeError(ValueError):
    """A stream or rate that cannot be turned into flows."""


#: The SG base setting on a Salary (ADR-0037 section 5). ``after_packaging`` is the default: the
#: legal minimum for packaging other than super. A household whose employer pays SG on full pay
#: sets ``before_packaging``.
AFTER_PACKAGING = "after_packaging"
BEFORE_PACKAGING = "before_packaging"
SG_BASES = (AFTER_PACKAGING, BEFORE_PACKAGING)

# --- plain values --------------------------------------------------------------------------


@dataclass(frozen=True)
class LeasePackaging:
    """An existing lease's pre-tax packaging as stored: what the SG base is worked out from."""

    name: str
    #: Per pay period.
    pre_tax: Money
    frequency: str
    start_on: date | None = None
    end_on: date | None = None


@dataclass(frozen=True)
class Stream:
    """A stored stream as the projection sees it."""

    id: int
    name: str
    type_key: str
    member_id: int
    gross_annual: Money
    take_home_annual: Money
    credit_category: str
    start_on: date | None = None
    start_event: str | None = None
    end_on: date | None = None
    end_event: str | None = None
    sg_base: str = AFTER_PACKAGING
    #: The existing leases packaged from this stream (quotes never feed it).
    leases: tuple[LeasePackaging, ...] = ()


@dataclass(frozen=True)
class Span:
    """The years a stream is in force: ``[from_year, until_year)``; None runs to the horizon."""

    from_year: int
    until_year: int | None

    def in_force(self, t: int) -> bool:
        return self.from_year <= t and (self.until_year is None or t < self.until_year)


def _year_of(
    on: date | None, event: str | None, years: Mapping[str, int], as_at: date
) -> int | None:
    if on is not None:
        return life_events.year_index(on, as_at)
    if event is not None:
        return years[event]
    return None


def span_of(stream: Stream, owner_years: Mapping[str, int], as_at: date) -> Span:
    """The years the stream is in force. ``owner_years`` is the owner's year index per Life event
    kind. Start null means now (year 0); end null means the horizon."""
    start = _year_of(stream.start_on, stream.start_event, owner_years, as_at)
    until = _year_of(stream.end_on, stream.end_event, owner_years, as_at)
    return Span(0 if start is None else start, until)


# --- amounts -------------------------------------------------------------------------------


def grown(base: Money, growth: Rate, t: int) -> Money:
    """``base * (1 + growth)^t``, one ``scale`` from the stored base (rounding never compounds)."""
    return scale(base, (PPM + growth.ppm) ** t, PPM**t)


def packaging_in(stream: Stream, financial_year: int) -> Money:
    """The stream's pre-tax packaging for the financial year: each lease's portion a period times
    the periods in a year, scaled by the days it and the stream are in force, rounded once per lease
    (``core.packaging``, the rule Tax's prefill uses)."""
    total = Money.zero(stream.gross_annual.currency)
    year_days = days_in_year(financial_year)
    for lease in stream.leases:
        days = days_in_force(
            financial_year, (stream.start_on, stream.end_on), (lease.start_on, lease.end_on)
        )
        if days:
            total = total + annual_amount(lease.pre_tax, lease.frequency, days, year_days)
    return total


def sg_packaging(stream: Stream, first_fy: int | None, t: int) -> Money:
    """The packaging taken off year ``t``'s SG base: the year's packaging when the stream's base
    is ``after_packaging``, otherwise (or with no financial year to read) nil."""
    if stream.sg_base == BEFORE_PACKAGING or first_fy is None or not stream.leases:
        return Money.zero(stream.gross_annual.currency)
    return packaging_in(stream, first_fy + t)


def base_amount(gross: Money, growth: Rate, t: int, packaging: Money) -> Money:
    """Year ``t``'s SG base: the grown gross less ``packaging``, never below nil, in one rounding.
    It never exceeds the grown gross."""
    return _scaled_base(gross, growth, t, packaging, 1, 1)


def _scaled_base(
    gross: Money, growth: Rate, t: int, packaging: Money, numerator: int, denominator: int
) -> Money:
    """``(gross * (1 + growth)^t - packaging) * numerator / denominator``, never below nil, with
    one rounding (``scale``). The unrounded base goes in the numerator of a one-minor-unit amount,
    so no figure is rounded before the last step and no intermediate has to fit 64 bits."""
    if packaging.currency != gross.currency:
        raise IncomeError("Packaging must be in the same currency as the gross.")
    exact = max(0, gross.amount_minor * (PPM + growth.ppm) ** t - packaging.amount_minor * PPM**t)
    return scale(Money(1, gross.currency), exact * numerator, PPM**t * denominator)


def super_contribution(
    gross: Money,
    growth: Rate,
    t: int,
    sg: Rate,
    tax: Rate,
    packaging: Money | None = None,
) -> Money:
    """Year ``t``'s employer super after contributions tax: ``base * sg * (1 - tax)``, where the
    base is the gross grown to year ``t`` less ``packaging``, in one rounding. Both rates must be
    from 0 to 100%, so the result never exceeds the grown gross times the SG rate."""
    for name, rate in (("SG rate", sg), ("Contributions tax rate", tax)):
        if not 0 <= rate.ppm <= PPM:
            raise IncomeError(f"{name} must be from 0% to 100%.")
    return _scaled_base(
        gross,
        growth,
        t,
        packaging if packaging is not None else Money.zero(gross.currency),
        sg.ppm * (PPM - tax.ppm),
        PPM * PPM,
    )


# --- what a run records --------------------------------------------------------------------


@dataclass(frozen=True)
class StreamUsed:
    """A stream as a projection used it: the stored amounts and the years and growth applied."""

    stream: Stream
    span: Span
    #: The real wage growth applied (the type's indexation).
    growth: Rate


@dataclass(frozen=True)
class RateUsed:
    """A Rule pack rate that applied from projection year ``from_year`` (FY ``fy``) until it
    changed. ``layer`` is ``rule_pack``, or ``scenario`` / ``household`` for a ``rule.``
    override."""

    key: str
    from_year: int
    fy: int
    value: Rate
    layer: str
    #: Where the value is from: the pack's cited source, or the Assumption that overrides it.
    source: str


@dataclass(frozen=True)
class IncomeUsed:
    streams: tuple[StreamUsed, ...]
    rates: tuple[RateUsed, ...]


# --- flows ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class RatesFor:
    """The SG rate and contributions tax rate in force in each projection year."""

    sg: Sequence[Rate]
    tax: Sequence[Rate]


def flows(
    stream: Stream,
    span: Span,
    growth: Rate,
    years: int,
    rates: RatesFor | None,
    take_home: Mapping[int, Money] | None = None,
    first_fy: int | None = None,
) -> list[Inflow]:
    """One take-home ``Inflow`` per year in force on ``credit_category``, and (for a type that pays
    employer super, with ``rates``) one on the owner's ``superannuation`` line. Years from the end
    of the horizon on are not expanded.

    ``take_home`` (projection year to amount) replaces the stated take-home pay for each year it
    holds: the estimate from the tax engine when tax is switched on. A year it does
    not hold uses the stated amount grown as before.

    ``first_fy`` is the financial year of projection year 0; the stream's packaging for a year is
    read from it (see ``sg_packaging``). None means nothing is taken off the SG base."""
    kind = TYPES[stream.type_key]
    out: list[Inflow] = []
    for t in range(
        span.from_year, years if span.until_year is None else min(span.until_year, years)
    ):
        pay = take_home[t] if take_home is not None and t in take_home else None
        if pay is None:
            pay = grown(stream.take_home_annual, growth, t)
        if pay.amount_minor > 0:
            out.append(Inflow(stream.member_id, stream.credit_category, pay, t, t + 1))
        if kind.employer_super and rates is not None:
            contribution = super_contribution(
                stream.gross_annual,
                growth,
                t,
                rates.sg[t],
                rates.tax[t],
                sg_packaging(stream, first_fy, t),
            )
            if contribution.amount_minor > 0:
                out.append(Inflow(stream.member_id, SUPERANNUATION, contribution, t, t + 1))
    return out
