"""Reportable fringe benefits of a novated lease, by the employee contribution method. Pure.

ADR-0037 section 4. For one **FBT year** (1 April to 31 March; the one *ending in* the financial
year being estimated, so FY 2025-26 uses 1 April 2025 to 31 March 2026):

* **Taxable value for the days in force** = the lease's entered annual taxable value, scaled by
  the days the lease (and the Salary it is packaged from) is in force in the FBT year over the days
  in it.
* **Employee contribution** = the lease's post-tax portion x the pay periods in force in that year
  (the same scaling, ``core.packaging.annual_amount``).
* **Shortfall** = taxable value less contribution, floored at nil. A positive one is returned as a
  stated figure with a warning: it is never adjusted away. A contribution that covers the taxable
  value gives nil.
* The shortfalls of all the Member's leases are added. At or below the **reporting threshold** the
  employer does not report them, so the result is nil; above it, the total is **grossed up** by the
  Rule pack's gross-up rate, rounded once to the cent (``ato_scale``), and that is the reportable
  amount.

Each step rounds once: the taxable value and the contribution each in one ``scale`` step, then the
gross-up. An absent taxable value is nil and says so (an exempt vehicle is stated by entering nil).
A lease quote never reaches here: the caller passes existing leases only. The figures (gross-up
rate, threshold) come from the Rule pack through ``pack_rules``; this module reads no pack.

The gross-up rate is a whole number of ten-thousandths (2.0802 is ``20802``), because a ``Rate``
stops at 100%.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from finance360.core import packaging
from finance360.core.money import BASE_CURRENCY, Money, ato_scale, scale

#: The gross-up rate is held as a count of ten-thousandths of a whole.
GROSS_UP_SCALE = 10_000


@dataclass(frozen=True)
class FbtRules:
    """The two Rule pack figures the method needs, for one FBT year."""

    #: Ten-thousandths: ``20802`` is 2.0802.
    gross_up: int
    #: Taxable value (after contribution) at or below which a benefit is not reported.
    threshold: Money


@dataclass(frozen=True)
class FringeLease:
    """An existing lease as the method needs it: plain values, no row."""

    name: str
    frequency: str
    post_tax: Money
    #: The annual taxable value entered on the lease; ``None`` when none is entered.
    taxable_value: Money | None
    start_on: date | None
    end_on: date | None
    #: The Salary the lease is packaged from: the lease stops with it.
    stream_start_on: date | None = None
    stream_end_on: date | None = None


@dataclass(frozen=True)
class LeaseBenefit:
    """One lease's working for the FBT year (only a lease in force in it is worked out)."""

    name: str
    days: int
    year_days: int
    #: The annual taxable value as entered, or ``None``.
    annual_taxable_value: Money | None
    #: The annual figure for the days in force (nil when none is entered).
    taxable_value: Money
    #: Post-tax portion x pay periods in force.
    contribution: Money
    #: Taxable value less contribution, never below nil.
    shortfall: Money
    #: Plain words stating the nil cases ("no taxable value entered", "fully covered").
    note: str
    #: Set when ``shortfall`` is positive.
    warning: str | None


@dataclass(frozen=True)
class Reportable:
    """The reportable fringe benefits of one Member for one FBT year."""

    financial_year: int
    fbt_start: date
    fbt_end: date
    benefits: tuple[LeaseBenefit, ...]
    #: Sum of the leases' shortfalls: the taxable value left after the contributions.
    taxable_after_contribution: Money
    threshold: Money
    #: True when the shortfall total is at or below the threshold, so nothing is reported.
    below_threshold: bool
    gross_up: int
    #: What is reported: nil, or the shortfall total grossed up.
    amount: Money

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(b.warning for b in self.benefits if b.warning)


def gross_up_text(gross_up: int) -> str:
    """The rate as a decimal, such as ``"2.0802"``: pure integer formatting."""
    whole, frac = divmod(gross_up, GROSS_UP_SCALE)
    return f"{whole}.{frac:04d}"


def money_text(value: Money) -> str:
    major, minor = divmod(abs(value.amount_minor), 100)
    sign = "-" if value.amount_minor < 0 else ""
    return f"{sign}${major:,}.{minor:02d}"


def lease_benefit(lease: FringeLease, financial_year: int) -> LeaseBenefit | None:
    """The lease's taxable value, contribution and shortfall for the FBT year, or ``None`` when it
    is not in force in it (a lease starting after 31 March contributes nothing to the year)."""
    first, last = packaging.fbt_year_bounds(financial_year)
    days = packaging.days_between(
        first,
        last,
        (lease.start_on, lease.end_on),
        (lease.stream_start_on, lease.stream_end_on),
    )
    if days == 0:
        return None
    year_days = (last - first).days + 1
    zero = Money.zero(BASE_CURRENCY)
    contribution = packaging.annual_amount(lease.post_tax, lease.frequency, days, year_days)
    if lease.taxable_value is None:
        return LeaseBenefit(
            lease.name,
            days,
            year_days,
            None,
            zero,
            contribution,
            zero,
            "No taxable value is entered on the lease, so it is nil (enter the employer's "
            "figure, or nil for an exempt vehicle).",
            None,
        )
    taxable = (
        lease.taxable_value if days == year_days else scale(lease.taxable_value, days, year_days)
    )
    gap = taxable - contribution
    shortfall = gap if gap.amount_minor > 0 else zero
    if shortfall.amount_minor > 0:
        note = ""
        warning = (
            f"The contribution {money_text(contribution)} is {money_text(shortfall)} less than "
            f"the taxable value {money_text(taxable)} for '{lease.name}'. The shortfall is "
            "stated here and never adjusted; it is reported only when the total is above the "
            "reporting threshold."
        )
    else:
        note = (
            "The contribution covers the taxable value, so nothing is reportable."
            if taxable.amount_minor > 0
            else "The taxable value is nil, so nothing is reportable."
        )
        warning = None
    return LeaseBenefit(
        lease.name,
        days,
        year_days,
        lease.taxable_value,
        taxable,
        contribution,
        shortfall,
        note,
        warning,
    )


def reportable_fringe_benefits(
    leases: Sequence[FringeLease], financial_year: int, rules: FbtRules
) -> Reportable | None:
    """The Member's reportable fringe benefits for the FBT year ending in ``financial_year``, or
    ``None`` when no lease is in force in that FBT year."""
    benefits = tuple(b for lease in leases if (b := lease_benefit(lease, financial_year)))
    if not benefits:
        return None
    first, last = packaging.fbt_year_bounds(financial_year)
    zero = Money.zero(BASE_CURRENCY)
    total = zero
    for benefit in benefits:
        total = total + benefit.shortfall
    below = total.amount_minor <= rules.threshold.amount_minor
    amount = zero if below else ato_scale(total, rules.gross_up, GROSS_UP_SCALE)
    return Reportable(
        financial_year,
        first,
        last,
        benefits,
        total,
        rules.threshold,
        below,
        rules.gross_up,
        amount,
    )


def how(result: Reportable) -> str:
    """The working in plain words, shown as the prefill line's text and the tile's disclosure."""
    parts: list[str] = []
    for b in result.benefits:
        if b.annual_taxable_value is None:
            parts.append(f"lease '{b.name}': {b.note}")
            continue
        parts.append(
            f"lease '{b.name}': taxable value {money_text(b.annual_taxable_value)} a year for "
            f"{b.days} of {b.year_days} days = {money_text(b.taxable_value)}, less the employee "
            f"contribution {money_text(b.contribution)} (post-tax portion x pay periods in force) "
            f"= {money_text(b.shortfall)}"
        )
    working = "; ".join(parts)
    if result.below_threshold:
        tail = (
            f"{money_text(result.taxable_after_contribution)} is not above the reporting "
            f"threshold {money_text(result.threshold)}, so nothing is reported"
            if result.taxable_after_contribution.amount_minor > 0
            else "nothing is left to report"
        )
    else:
        tail = (
            f"{money_text(result.taxable_after_contribution)} grossed up by "
            f"{gross_up_text(result.gross_up)} = {money_text(result.amount)}"
        )
    year = f"{result.fbt_start.isoformat()} to {result.fbt_end.isoformat()}"
    return f"FBT year {year}: {working}; {tail}"
