"""The novated lease as pure rules (ADR-0037): the kind registry, the split check, one pay
period's flow and the remaining term.

No I/O. Money is integer minor units through ``Money``; ``core.money.scale`` rounds each derived
figure once. Nothing here changes a figure the household stated: a check that disagrees **warns**
and says so, and the flow's balancing line (tax and other deductions) is derived, so the bars add
up to the cent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from finance360.core.money import Money, format_amount, scale
from finance360.core.packaging import PERIODS_PER_YEAR

NOVATED_LEASE = "novated_lease"


@dataclass(frozen=True)
class ObligationKind:
    key: str
    label: str


#: The code registry of Obligation kinds (ADR-0037 section 1). Only the novated lease is
#: registered; another kind (#26) adds its entry and its own child table.
KINDS: dict[str, ObligationKind] = {NOVATED_LEASE: ObligationKind(NOVATED_LEASE, "Novated lease")}

# ``PERIODS_PER_YEAR`` (frequency -> pay periods in a year) lives in ``core.packaging``, where Tax
# can reach it too; it is re-exported here for the lease's callers.

FREQUENCY_LABEL: dict[str, str] = {
    "weekly": "week",
    "fortnightly": "fortnight",
    "monthly": "month",
}

#: How far, in minor units (cents), the pre-tax and post-tax portions may differ from the payment
#: before the lease warns. A lessor splits the payment per pay period and rounds each part to the
#: cent, so the parts can disagree with a rounded payment by a few cents; beyond that the figures
#: were probably mistyped. A difference past it warns and is never rejected or adjusted.
LEASE_SPLIT_TOLERANCE = 5


@dataclass(frozen=True)
class LeaseFigures:
    """What the household states for one lease, per pay period unless noted."""

    frequency: str
    payment: Money
    pre_tax_portion: Money
    post_tax_portion: Money
    running_costs: Money | None
    start_on: date | None
    end_on: date | None


def split_difference(figures: LeaseFigures) -> int:
    """``pre_tax + post_tax - payment`` in minor units (negative when the parts fall short)."""
    return (
        figures.pre_tax_portion.amount_minor
        + figures.post_tax_portion.amount_minor
        - figures.payment.amount_minor
    )


def warnings(figures: LeaseFigures) -> list[str]:
    """The tolerant checks (ADR-0037 section 1): each is a sentence, never a rejection."""
    out: list[str] = []
    gap = split_difference(figures)
    if abs(gap) > LEASE_SPLIT_TOLERANCE:
        word = "more" if gap > 0 else "less"
        out.append(
            "The pre-tax and post-tax portions add up to "
            f"{format_amount(Money(abs(gap), figures.payment.currency))} {word} than the payment. "
            "Check them against the lease statement. The figures are kept as you entered them."
        )
    costs = figures.running_costs
    if costs is not None and costs.amount_minor > figures.payment.amount_minor:
        out.append(
            "The running costs are more than the payment, but they are part of it. "
            "The figures are kept as you entered them."
        )
    return out


@dataclass(frozen=True)
class PayFlow:
    """One pay period of the Salary, from pay before packaging to take-home.

    ``tax_and_other`` is the **balance**: pay before packaging less the pre-tax portion, the
    post-tax portion and take-home, so the four steps always add up exactly. It is derived from
    the entered figures, not a tax calculation (the tax effect is #171). A negative balance means
    the entered take-home is more than pay less packaging; ``consistent`` is false and the page
    says so instead of hiding it.
    """

    gross: Money
    pre_tax: Money
    tax_and_other: Money
    post_tax: Money
    take_home: Money

    @property
    def consistent(self) -> bool:
        return self.tax_and_other.amount_minor >= 0


def pay_flow(
    frequency: str,
    gross_annual: Money,
    take_home_annual: Money,
    pre_tax: Money,
    post_tax: Money,
) -> PayFlow:
    """One period of the Salary: each annual figure over the periods in a year, rounded once."""
    periods = PERIODS_PER_YEAR[frequency]
    gross = scale(gross_annual, 1, periods)
    take_home = scale(take_home_annual, 1, periods)
    balance = Money(
        gross.amount_minor - pre_tax.amount_minor - post_tax.amount_minor - take_home.amount_minor,
        gross.currency,
    )
    return PayFlow(gross, pre_tax, balance, post_tax, take_home)


def _months_between(start: date, end: date) -> int:
    """Whole months from ``start`` to ``end`` (0 when ``end`` is not after ``start``)."""
    if end <= start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    return months - 1 if end.day < start.day else months


def periods_between(frequency: str, start: date, end: date) -> int:
    """Whole pay periods that fit from ``start`` to ``end``, counted from the dates alone."""
    if end <= start:
        return 0
    if frequency == "monthly":
        return _months_between(start, end)
    return (end - start).days // (7 if frequency == "weekly" else 14)


@dataclass(frozen=True)
class Term:
    #: ``not_started``, ``in_force``, ``ended`` or ``undated`` (a date is missing).
    state: str
    payments_total: int | None
    payments_left: int | None


def term(frequency: str, start_on: date | None, end_on: date | None, as_at: date) -> Term:
    """The lease's whole and remaining term in pay periods, worked out from its dates."""
    if start_on is None or end_on is None:
        return Term("undated", None, None)
    total = periods_between(frequency, start_on, end_on)
    if as_at >= end_on:
        return Term("ended", total, 0)
    if as_at < start_on:
        return Term("not_started", total, total)
    return Term("in_force", total, periods_between(frequency, as_at, end_on))


# --- accepting a quote (ADR-0038 section 8) --------------------------------------------------

OVERLAP = "overlap"
NO_START = "no_start"


@dataclass(frozen=True)
class SpanOf:
    """An existing Lease on the same Salary, as the overlap rule reads it."""

    lease_id: int
    name: str
    start_on: date | None
    end_on: date | None


@dataclass(frozen=True)
class AcceptanceWarning:
    """A sentence about accepting a quote. ``lease_id`` is the Lease to edit, for an overlap."""

    kind: str
    message: str
    lease_id: int | None = None


def spans_overlap(
    a_start: date | None, a_end: date | None, b_start: date | None, b_end: date | None
) -> bool:
    """Whether two inclusive date spans share a day. A missing date is an open end."""
    starts_before_other_ends = a_start is None or b_end is None or a_start <= b_end
    other_starts_before_end = b_start is None or a_end is None or b_start <= a_end
    return starts_before_other_ends and other_starts_before_end


def _day(day: date | None) -> str:
    return "no date" if day is None else f"{day.day} {day:%B %Y}"


def acceptance_warnings(
    start_on: date | None, end_on: date | None, existing: list[SpanOf]
) -> list[AcceptanceWarning]:
    """What accepting a quote with this span should warn about. It refuses nothing."""
    out: list[AcceptanceWarning] = []
    if start_on is None:
        out.append(
            AcceptanceWarning(
                NO_START,
                "This quote has no start date, so it would count for the Salary's whole life. "
                "Edit the quote to give it one first, or accept it knowing that.",
            )
        )
    for other in existing:
        if spans_overlap(start_on, end_on, other.start_on, other.end_on):
            out.append(
                AcceptanceWarning(
                    OVERLAP,
                    f"Its dates overlap '{other.name}' on the same Salary "
                    f"({_day(other.start_on)} to {_day(other.end_on)}). Both would count while "
                    "they overlap and the packaging would double up. Accepting does not change "
                    "that Lease: edit its end date yourself.",
                    other.lease_id,
                )
            )
    return out
