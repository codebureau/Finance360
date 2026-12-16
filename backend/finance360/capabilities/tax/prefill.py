"""Prefilled base values from Income streams (ADR-0019 sections 6 and 10). Pure.

Records are facts. An Income stream is a forecast. A forecast enters an estimate as a prefilled,
overridable, source-marked base value and is **never written as a Record**. This module turns plain
stream facts into prefill lines and applies the one rule that stops a year-to-date Record total and
a full-year forecast both counting.

**The no-double-count rule.** For one Member and one Return label in one financial year, if the
Tax register has any Contribution to that label (after a what-if's excluded and hypothetical
records), the Records are the whole answer and the Income streams' prefill for that Member and label
is *not counted*. It is still listed, with that reason. Otherwise the streams' prefill is the base
total. There is no blending, no pro-rating of a forecast against a year-to-date total, and no
partial count: either a Member's label is recorded or it is forecast.

**Packaging** (ADR-0037 section 2). A Salary's ``gross_annual`` is total pay *before* packaging, so
the prefill is the stream's gross for the year **less** the pre-tax portion of each existing lease
packaged from it (``portion x periods in a year``, scaled by the days the lease is in force within
the year, rounded once with ``core.money.scale``). The post-tax portion prefills its own memo label
the same way. Both are marked *lease-derived* with their inputs in the line's text. Where the
Member has an ``income_statement`` Record for the year, **Records win** for the Member and year, not
label by label: no lease-derived line is counted, and each is still listed with that reason. A
lease quote never reaches this module: the caller passes existing leases only.

Each stream becomes one line per owner: the stream's stated annual amount (as entered, not indexed
to the year), pro-rated by the days the stream is in force in the year when it has a start or end
date, then split between its owners in proportion to their shares with ``core.money.allocate``, so
the parts sum exactly. A start or end on a Life event (retirement) has no date here, because Life
events come from a Scenario that Tax cannot read (it sits above Tax), so that side is not applied:
the stream counts from the start of the year, or to its end, and its text says so. A Tax what-if can
state the total where the event falls inside the year.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date

from finance360.capabilities.tax import fringe
from finance360.capabilities.tax.input import days_in_fy
from finance360.core import income_types, packaging
from finance360.core.money import BASE_CURRENCY, Money, allocate, scale

COUNTED = "counted"
RECORDS_WIN = "records_win"
NO_LABEL = "no_label"
#: A lease-derived line that cannot be worked out because the Rule pack lacks the figures it needs.
NOT_CAPTURED = "not_captured"
STATUSES = (COUNTED, RECORDS_WIN, NO_LABEL, NOT_CAPTURED)

#: Where a line's figure came from: the stream's own forecast, or one worked out from a lease.
SOURCE_STREAM = "stream"
SOURCE_LEASE = "lease_derived"
#: The memo label the post-tax portion of a lease prefills (it is on no return).
POST_TAX_LABEL = "novated_lease_post_tax"
#: The Return label the reportable fringe benefits of a lease prefill (ADR-0037 section 4).
FRINGE_LABEL = "reportable_fringe_benefits"

#: The Return label each stream tax kind prefills. Other kinds have no label to prefill yet.
LABEL_FOR_KIND: Mapping[str, str] = {income_types.EMPLOYMENT: "salary"}


@dataclass(frozen=True)
class LeaseFacts:
    """An existing lease packaged from a stream, as the prefill needs it (per pay period)."""

    name: str
    frequency: str
    pre_tax: Money
    post_tax: Money
    start_on: date | None
    end_on: date | None
    #: The annual taxable value entered on the lease, or ``None`` (reportable fringe benefits).
    taxable_value: Money | None = None
    #: The Member the lease belongs to (the fringe benefit is theirs), or ``None`` when unknown.
    member_id: int | None = None
    #: The lease's own Obligation id, so a comparison can name and link it. Not read by any figure.
    obligation_id: int | None = None
    #: The residual due at the lease's end, a stated figure (the Lease comparison shows it).
    residual: Money | None = None


@dataclass(frozen=True)
class StreamFacts:
    """An Income stream as the prefill needs it: plain values, no row."""

    stream_id: int
    name: str
    type_key: str
    gross_annual: Money
    #: ``(member_id, share_bp)`` for each owner.
    shares: tuple[tuple[int, int], ...]
    start_on: date | None
    end_on: date | None
    #: True when the stream starts or ends on a Life event (no date here: that side is not applied).
    event_bounded: bool
    #: The existing leases packaged from this stream. Quotes are never in it.
    leases: tuple[LeaseFacts, ...] = ()
    #: The take-home the household entered for the stream (a year's), or ``None`` when none is.
    take_home_annual: Money | None = None
    #: Whether employer super is worked out on pay ``after_packaging`` or ``before_packaging``
    #: (ADR-0037 section 5). Only the Lease comparison reads it here.
    sg_base: str = "after_packaging"


@dataclass(frozen=True)
class PrefillLine:
    member_id: int
    #: The Return label, or empty when the stream's kind has none.
    label: str
    stream_id: int
    stream_name: str
    amount: Money
    status: str
    #: How the amount was reached, or why it is not counted. Plain words, shown as is.
    text: str
    #: ``stream`` or ``lease_derived``.
    source: str = SOURCE_STREAM


def _days_in_force(facts: StreamFacts, financial_year: int) -> int:
    return packaging.days_in_force(financial_year, (facts.start_on, facts.end_on))


@dataclass(frozen=True)
class _Packaged:
    """A stream's leases worked out for one year: the two portions and how they were reached."""

    pre_tax: Money
    post_tax: Money
    how: str


def _packaged(facts: StreamFacts, financial_year: int) -> _Packaged:
    """The pre-tax and post-tax portions of the stream's leases for the year, each lease rounded
    once. A lease not in force in the year adds nothing and is not mentioned."""
    zero = Money.zero(BASE_CURRENCY)
    pre, post = zero, zero
    notes: list[str] = []
    year_days = packaging.days_in_year(financial_year)
    for lease in facts.leases:
        days = packaging.days_in_force(
            financial_year, (facts.start_on, facts.end_on), (lease.start_on, lease.end_on)
        )
        if days == 0:
            continue
        pre_part = packaging.annual_amount(lease.pre_tax, lease.frequency, days, year_days)
        post_part = packaging.annual_amount(lease.post_tax, lease.frequency, days, year_days)
        pre, post = pre + pre_part, post + post_part
        periods = packaging.PERIODS_PER_YEAR[lease.frequency]
        notes.append(
            f"lease '{lease.name}': pre-tax {_money(lease.pre_tax)} and post-tax "
            f"{_money(lease.post_tax)} a pay period, {periods} periods a year, "
            f"{days} of {year_days} days in force"
        )
    return _Packaged(pre, post, "; ".join(notes))


@dataclass(frozen=True)
class YearPay:
    """A stream with a lease in force, for one year: what the Income reconciliation models."""

    stream_id: int
    #: The stream's gross for the days in force, before packaging.
    gross: Money
    #: The entered take-home for the same days, or ``None``.
    take_home: Money | None
    pre_tax: Money
    post_tax: Money


def year_pay(facts: StreamFacts, financial_year: int) -> YearPay | None:
    """The stream's figures for the year when an existing lease is in force on it, else ``None``.

    Gross and take-home are scaled by the stream's days in force, each rounded once.
    """
    if not facts.leases:
        return None
    pay = year_pay_unpackaged(facts, financial_year)
    if pay is None:
        return None
    packaged = _packaged(facts, financial_year)
    if not packaged.how:
        return None  # no lease is in force in the year
    return replace(pay, pre_tax=packaged.pre_tax, post_tax=packaged.post_tax)


def year_pay_unpackaged(facts: StreamFacts, financial_year: int) -> YearPay | None:
    """The stream's pay for the year with **nil packaging**, whether or not a lease is in force:
    the same scaling as ``year_pay``. ``None`` only when the stream is not in force at all. The
    Lease comparison's No lease option (ADR-0038 section 2); ``year_pay`` is unchanged for its
    callers."""
    days = _days_in_force(facts, financial_year)
    if days == 0:
        return None
    year_days = days_in_fy(financial_year)

    def scaled(amount: Money) -> Money:
        return amount if days == year_days else scale(amount, days, year_days)

    zero = Money.zero(BASE_CURRENCY)
    return YearPay(
        facts.stream_id,
        scaled(facts.gross_annual),
        None if facts.take_home_annual is None else scaled(facts.take_home_annual),
        zero,
        zero,
    )


def packaging_text(facts: StreamFacts, financial_year: int) -> str:
    """How the stream's leases were worked out for the year (periods, days in force), in plain
    words; empty when no lease is in force in it."""
    return _packaged(facts, financial_year).how


def forecast(
    streams: Iterable[StreamFacts], financial_year: int, member_ids: Iterable[int]
) -> tuple[PrefillLine, ...]:
    """One line per stream owner in the estimate, before the no-double-count rule is applied.

    A stream not in force in the year yields nothing. Lines are in stream then Member order. A
    Salary with a lease in force also yields, per owner, a ``novated_lease_post_tax`` line (the
    post-tax portion), after its salary line.
    """
    members = set(member_ids)
    year_days = days_in_fy(financial_year)
    zero = Money.zero(BASE_CURRENCY)
    out: list[PrefillLine] = []
    for facts in streams:
        owners = {m: bp for m, bp in facts.shares if m in members}
        if not owners:
            continue
        kind = income_types.TYPES.get(facts.type_key)
        label = LABEL_FOR_KIND.get(kind.tax_kind, "") if kind else ""
        days = _days_in_force(facts, financial_year)
        if days == 0:
            continue
        if not label:
            status, why = NO_LABEL, "Not counted: this kind of income has no Return label yet."
        else:
            status, why = COUNTED, ""
        amount = facts.gross_annual
        how = f"stated annual amount {_money(amount)}"
        if status == COUNTED and days != year_days:
            amount = scale(amount, days, year_days)
            how = f"{_money(facts.gross_annual)} a year for {days} of {year_days} days"
        source = SOURCE_STREAM
        packaged = _packaged(facts, financial_year) if status == COUNTED else None
        if packaged is not None and packaged.pre_tax.amount_minor > 0:
            before = amount
            amount = before - packaged.pre_tax
            floored = amount.amount_minor < 0
            if floored:
                amount = zero
            how = (
                f"{how} before packaging, less pre-tax packaging {_money(packaged.pre_tax)} "
                f"({packaged.how})"
                + (
                    "; the packaging is more than the pay, so the salary is shown as nil"
                    if floored
                    else ""
                )
            )
            source = SOURCE_LEASE
        event = (
            "; its start or end on a Life event is not applied here, so state the total in a "
            "Tax what-if if that falls in this year"
            if facts.event_bounded
            else ""
        )
        shares = allocate(amount, {m: bp for m, bp in facts.shares})
        post_shares = (
            allocate(packaged.post_tax, {m: bp for m, bp in facts.shares})
            if packaged is not None and packaged.post_tax.amount_minor > 0
            else None
        )
        total_bp = sum(bp for _, bp in facts.shares)
        for member_id in sorted(owners):
            share = shares[member_id]
            joint = (
                f", {owners[member_id] * 100 // total_bp}% share" if len(facts.shares) > 1 else ""
            )
            text = why or f"Income stream '{facts.name}': {how}{joint}{event}"
            out.append(
                PrefillLine(
                    member_id,
                    label,
                    facts.stream_id,
                    facts.name,
                    share if status == COUNTED else zero,
                    status,
                    text,
                    source if status == COUNTED else SOURCE_STREAM,
                )
            )
            if post_shares is not None and packaged is not None:
                out.append(
                    PrefillLine(
                        member_id,
                        POST_TAX_LABEL,
                        facts.stream_id,
                        facts.name,
                        post_shares[member_id],
                        COUNTED,
                        f"Income stream '{facts.name}': post-tax lease cost "
                        f"{_money(packaged.post_tax)} a year ({packaged.how}){joint}. It is on no "
                        "return; it feeds the Income reconciliation.",
                        SOURCE_LEASE,
                    )
                )
    return tuple(out)


def _money(value: Money) -> str:
    major, minor = divmod(abs(value.amount_minor), 100)
    return f"${major:,}.{minor:02d}"


def fringe_leases(
    streams: Iterable[StreamFacts], member_ids: Iterable[int]
) -> dict[int, list[tuple[int, fringe.FringeLease]]]:
    """Each Member's existing leases (quotes never reach here), as the fringe method needs them,
    each with the id of the Salary it is packaged from. A lease belongs to its own Member; one with
    none falls to the Salary's first owner."""
    members = set(member_ids)
    out: dict[int, list[tuple[int, fringe.FringeLease]]] = {}
    for facts in streams:
        for lease in facts.leases:
            owner = lease.member_id if lease.member_id is not None else facts.shares[0][0]
            if owner not in members:
                continue
            out.setdefault(owner, []).append(
                (
                    facts.stream_id,
                    fringe.FringeLease(
                        lease.name,
                        lease.frequency,
                        lease.post_tax,
                        lease.taxable_value,
                        lease.start_on,
                        lease.end_on,
                        facts.start_on,
                        facts.end_on,
                    ),
                )
            )
    return out


def forecast_fringe(
    streams: Iterable[StreamFacts],
    financial_year: int,
    member_ids: Iterable[int],
    rules: fringe.FbtRules | None,
    capture_hint: str,
) -> tuple[PrefillLine, ...]:
    """One ``reportable_fringe_benefits`` line per Member with a lease in force in the FBT year,
    marked lease-derived. Without the Rule pack's FBT figures the line is ``not_captured``, nil and
    says what to capture: no figure is guessed. ``decide`` then applies Records-win to it."""
    zero = Money.zero(BASE_CURRENCY)
    out: list[PrefillLine] = []
    for member_id, pairs in sorted(fringe_leases(streams, member_ids).items()):
        leases = [lease for _, lease in pairs]
        if not any(fringe.lease_benefit(lease, financial_year) for lease in leases):
            continue
        stream_id = pairs[0][0]
        names = ", ".join(lease.name for lease in leases)
        if rules is None:
            out.append(
                PrefillLine(
                    member_id,
                    FRINGE_LABEL,
                    stream_id,
                    names,
                    zero,
                    NOT_CAPTURED,
                    "Not counted: the FBT figures for this year are not captured, so the "
                    f"reportable fringe benefits of '{names}' are not worked out. {capture_hint}",
                    SOURCE_LEASE,
                )
            )
            continue
        result = fringe.reportable_fringe_benefits(leases, financial_year, rules)
        if result is None:
            continue
        out.append(
            PrefillLine(
                member_id,
                FRINGE_LABEL,
                stream_id,
                names,
                result.amount,
                COUNTED,
                f"Lease-derived reportable fringe benefits: {fringe.how(result)}",
                SOURCE_LEASE,
            )
        )
    return tuple(out)


def decide(
    lines: Iterable[PrefillLine],
    recorded: Iterable[tuple[int | None, str]],
    statement_members: Iterable[int | None] = (),
) -> tuple[PrefillLine, ...]:
    """Apply the no-double-count rule: a line whose ``(Member, label)`` has Records is not counted.

    ``recorded`` holds each ``(member_id, label)`` that has at least one Contribution.
    ``statement_members`` holds each Member with an ``income_statement`` Record in the year: for
    them no *lease-derived* line is counted either (ADR-0037 section 3), because the unit of
    choice is the Member and year, so a Record's gross and a lease's packaging are never mixed.
    """
    held = set(recorded)
    statements = set(statement_members)
    out: list[PrefillLine] = []
    for line in lines:
        by_statement = line.source == SOURCE_LEASE and line.member_id in statements
        # A Record wins over a line that could not be worked out too: there is nothing to prompt.
        if line.status in (COUNTED, NOT_CAPTURED) and (
            by_statement or (line.member_id, line.label) in held
        ):
            zero = Money.zero(BASE_CURRENCY)
            reason = (
                "an income statement is recorded for this Member and year, so the lease is not "
                "used and the record is"
                if by_statement
                else "the Tax register already has records for this income and year, and they are "
                "used instead"
            )
            out.append(
                PrefillLine(
                    line.member_id,
                    line.label,
                    line.stream_id,
                    line.stream_name,
                    zero,
                    RECORDS_WIN,
                    f"Not counted: {reason} ({line.text}).",
                    line.source,
                )
            )
        else:
            out.append(line)
    return tuple(out)


def totals(lines: Iterable[PrefillLine]) -> dict[tuple[int, str], Money]:
    """The prefilled base total for each ``(Member, label)``: the sum of its counted lines."""
    out: dict[tuple[int, str], Money] = {}
    for line in lines:
        if line.status != COUNTED:
            continue
        key = (line.member_id, line.label)
        out[key] = out.get(key, Money.zero(BASE_CURRENCY)) + line.amount
    return out
