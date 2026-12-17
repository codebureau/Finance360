"""Comparing Lease quotes for one financial year: pure functions over a substituted lease set
(ADR-0038 sections 1 to 5, issue #182).

A **Lease comparison** is a view on one Salary for one financial year. Its columns are **No lease**,
**Keep current** (when an existing Lease is packaged from the Salary) and one per Lease quote. **A
quote replaces the current Lease**: in a quote's column the Salary's lease set is that quote alone.
Per option this builds ``dataclasses.replace(facts, leases=<the option's set>)`` and then reuses,
without new tax maths, ``prefill.year_pay`` (and its nil-packaging variant for No lease), the engine
on the taxable salary alone and ``reconcile.model_pay``: exactly what the Income reconciliation's
modelled take-home does (ADR-0037 section 3). The tax is the engine's total tax on that salary
alone, with no deductions, offsets, HELP or other income, so it is a model. Each option's
reportable fringe benefits (the employee contribution method, ``prefill.forecast_fringe``) are
added to the Medicare levy surcharge income only, never to taxable income, so a quote that
drops a surcharge tier on salary alone can move back up (#183).

Also per option (#183): employer super on the Salary's SG base (``income.super_contribution``),
the residual and its date (a stated figure, not a cash flow) and the **cost over the term**:
take-home given up held at the selected full year's figures for the whole term, plus the residual.

**Missing Rule figures** (section 5): with no tax tables for the year the tax, take-home and every
delta say what is missing and count nothing; pay, packaging and taxable salary still show. Each
other line depends on its own figure: super on the SG rate, fringe benefits on the FBT figures.
A year's figures are used exactly, never carried or defaulted.

Every figure carries its inputs in plain words and its source (entered, lease-derived, Rule figure
or calculated), for the "Show figures" view. No I/O, no database: ``projection.service`` reads the
Salary, the leases, the quotes and the Rule pack and calls this. It is on its own import-linter
contract (not the projection's pure-module list, which forbids Tax).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date

from finance360.capabilities.projection import income
from finance360.capabilities.tax import engine, fringe, prefill, reconcile
from finance360.capabilities.tax import input as tinput
from finance360.capabilities.tax.input import (
    TAX_INPUT_VERSION,
    MemberInput,
    Provenance,
    TaxInput,
)
from finance360.capabilities.tax.prefill import LeaseFacts, StreamFacts
from finance360.capabilities.tax.rules import TaxRules
from finance360.core import income_types, packaging
from finance360.core.money import BASE_CURRENCY, Money, scale
from finance360.core.rate import Rate
from finance360.core.rulepack import fy_label

NO_LEASE = "no_lease"
CURRENT = "current"
QUOTE = "quote"
KINDS = (NO_LEASE, CURRENT, QUOTE)

SOURCE_ENTERED = "entered"
SOURCE_LEASE = "lease_derived"
SOURCE_RULES = "rule_figure"
SOURCE_CALCULATED = "calculated"

#: The Return label a Salary's pay is entered on.
SALARY_LABEL = prefill.LABEL_FOR_KIND[income_types.EMPLOYMENT]
#: What the cost over the term leaves out, stated on the screen (ADR-0038 section 4).
EXCLUSIONS: tuple[str, ...] = (
    "The vehicle's resale value, and any buy-out or refinance of the residual.",
    "Interest and the time value of money: the figures are nominal and undiscounted.",
    "Super: it is its own line, not a cost.",
    "Division 293 and HELP repayments.",
    "Other effects of reportable fringe benefits: only the Medicare levy surcharge is counted.",
    "The EV exemption and the taxable-value methods: an entered taxable value (or nil) stands in.",
    "No lease also means no car, so the cost compares quotes with each other more reliably than "
    "with No lease.",
)
#: With no end anywhere, the selector lists this many financial years after the first.
OPEN_YEARS = 4


@dataclass(frozen=True)
class Option:
    """One column: a name and the whole lease set the Salary has in it."""

    key: str
    name: str
    kind: str
    leases: tuple[LeaseFacts, ...] = ()
    #: The quote's Obligation id, so the screen can link it. Not read by any figure.
    obligation_id: int | None = None


@dataclass(frozen=True)
class Figure:
    """One figure with how it was reached. ``amount`` is ``None`` when it cannot be worked out,
    and then ``inputs`` says why."""

    amount: Money | None
    inputs: str
    source: str


@dataclass(frozen=True)
class OptionResult:
    key: str
    name: str
    kind: str
    obligation_id: int | None
    #: Days of the year a lease of this option is in force (the most of any one); 0 for none.
    lease_days: int
    pay_before: Figure
    pre_tax: Figure
    taxable: Figure
    tax: Figure
    post_tax: Figure
    take_home: Figure
    #: No lease's modelled take-home less this option's (signed). ``None`` for No lease itself.
    given_up: Figure | None
    #: No lease's tax less this option's (signed). ``None`` for No lease itself.
    tax_saved: Figure | None
    #: Employer super for the year on the SG base, before the fund's contributions tax.
    employer_super: Figure
    #: Reportable fringe benefits (employee contribution method), nil when exempt.
    fringe_benefits: Figure
    #: A shortfall of the taxable value over the contribution, stated and never adjusted away.
    fringe_warnings: tuple[str, ...]
    #: The residual at its end date, a stated figure. ``None`` for No lease.
    residual: Figure | None
    residual_on: date | None
    #: Quotes only: take-home given up held across the term (``given up x term days / year days``).
    term_given_up: Figure | None
    #: Quotes only: ``term_given_up`` plus the residual.
    cost_over_term: Figure | None
    #: The term in days (start and end both counted), or ``None`` when a date is missing.
    term_days: int | None


@dataclass(frozen=True)
class CommonGap:
    """The Salary's entered take-home less the modelled one, **common to every column**, so shown
    once against the baseline (Keep current when there is one, otherwise No lease)."""

    baseline_key: str
    baseline_name: str
    entered: Money
    modelled: Money

    @property
    def gap(self) -> Money:
        return self.entered - self.modelled


@dataclass(frozen=True)
class Comparison:
    financial_year: int
    year_days: int
    #: Days the Salary is in force in the year. 0 means no column can be worked out.
    salary_days: int
    options: tuple[OptionResult, ...]
    #: Why tax cannot be worked out for the year, or empty when it can.
    tax_note: str
    common_gap: CommonGap | None
    #: What the cost over the term leaves out.
    exclusions: tuple[str, ...] = EXCLUSIONS


@dataclass(frozen=True)
class YearChoice:
    #: The selectable financial years, first to last.
    years: tuple[int, ...]
    default: int
    #: Why the default is not a full year in force, or empty.
    note: str


def fy_of(day: date) -> int:
    """The financial year (ending 30 June) a date falls in."""
    return day.year + 1 if day.month >= 7 else day.year


def year_choice(
    salary: tuple[date | None, date | None],
    quotes: Sequence[tuple[date | None, date | None]],
    today: date,
) -> YearChoice:
    """The financial years to offer and the default (ADR-0038 section 3).

    The years run from the earliest quote start to the latest quote end. The default is the first
    **full year in force**: the earliest in which every quote and the Salary are in force every day;
    a missing start counts from the start of the Salary. With no quote start it is the year that
    holds today. If no year is full for every quote, it is the year with the most quote days, and
    the note says so.
    """
    today_fy = fy_of(today)
    starts = [s for s, _ in quotes if s is not None]
    ends = [e for _, e in quotes if e is not None]
    if starts:
        first = fy_of(min(starts))
    else:
        first = min(fy_of(salary[0]) if salary[0] else today_fy, today_fy)
    last = max(fy_of(max(ends)) if ends else first + OPEN_YEARS, first)
    if not starts:
        last = max(last, today_fy)
    years = tuple(range(first, last + 1))
    if not starts:
        return YearChoice(years, today_fy, "")
    for fy in years:
        full = packaging.days_in_year(fy)
        if all(packaging.days_in_force(fy, salary, span) == full for span in quotes):
            return YearChoice(years, fy, "")
    best = max(
        years,
        key=lambda fy: (
            sum(packaging.days_in_force(fy, salary, span) for span in quotes),
            -fy,
        ),
    )
    return YearChoice(
        years,
        best,
        "No financial year has every quote in force for the whole year, so this is the year "
        "with the most quote days.",
    )


def _money(value: Money) -> str:
    major, minor = divmod(abs(value.amount_minor), 100)
    return f"{'-' if value.amount_minor < 0 else ''}${major:,}.{minor:02d}"


def _lease_days(facts: StreamFacts, leases: Sequence[LeaseFacts], fy: int) -> int:
    return max(
        (
            packaging.days_in_force(
                fy, (facts.start_on, facts.end_on), (lease.start_on, lease.end_on)
            )
            for lease in leases
        ),
        default=0,
    )


def _salary_tax(
    member_id: int,
    born_on: date,
    taxable: Money,
    fy: int,
    rules: TaxRules,
    pack_label: str,
    fringe_benefits: Money,
) -> Money:
    """The engine's total tax (income tax, Medicare levy, surcharge) on the taxable salary alone,
    as the Income reconciliation's model does, with the option's reportable fringe benefits in the
    Medicare levy surcharge income (they are not taxable income)."""
    lines = ((SALARY_LABEL, taxable),)
    if fringe_benefits.amount_minor:
        lines = (*lines, (prefill.FRINGE_LABEL, fringe_benefits))
    tax_input = TaxInput(
        TAX_INPUT_VERSION,
        fy,
        (MemberInput(member_id, born_on, lines),),
        0,
        rules,
        (Provenance("rule_pack", pack_label),),
    )
    return engine.estimate(tax_input).members[0].total_tax


def _super_figure(
    facts: StreamFacts,
    pay: prefill.YearPay,
    fy: int,
    sg_rate: Rate | None,
    sg_note: str,
) -> Figure:
    """Employer Superannuation Guarantee for the year: the SG base times the Rule pack's SG rate,
    before the fund's contributions tax (ADR-0038 section 4). The base is the pay for its days less
    the option's pre-tax packaging when the Salary's ``sg_base`` is ``after_packaging``
    (``income.super_contribution`` with no growth and no contributions tax)."""
    kind = income.TYPES.get(facts.type_key)
    if kind is not None and not kind.employer_super:
        return Figure(
            Money.zero(BASE_CURRENCY), "This kind of income pays no employer super.", SOURCE_RULES
        )
    if sg_rate is None:
        return Figure(
            None,
            sg_note
            or f"The Rule pack holds no Superannuation Guarantee rate for FY {fy_label(fy)}, so "
            "super is not counted.",
            SOURCE_RULES,
        )
    after = facts.sg_base != income.BEFORE_PACKAGING
    packaging_taken = pay.pre_tax if after else Money.zero(pay.gross.currency)
    zero_rate = Rate.zero()
    base = income.base_amount(pay.gross, zero_rate, 0, packaging_taken)
    amount = income.super_contribution(pay.gross, zero_rate, 0, sg_rate, zero_rate, packaging_taken)
    setting = (
        "pay less pre-tax packaging (the Salary's super is worked out after packaging)"
        if after
        else "pay before packaging (the Salary's super is worked out before packaging)"
    )
    return Figure(
        amount,
        f"SG base {_money(base)}, {setting}, times the SG rate {sg_rate.to_percent()}% "
        f"(Rule pack) = {_money(amount)}, before the fund's contributions tax.",
        SOURCE_RULES,
    )


@dataclass(frozen=True)
class _Fringe:
    figure: Figure
    #: Counted into the surcharge income: nil when it is not worked out.
    counted: Money
    warnings: tuple[str, ...]
    #: True when a lease needs the FBT figures and they are not captured.
    missing: bool


def _fringe(
    stream: StreamFacts,
    option: Option,
    fy: int,
    member_id: int,
    fbt: fringe.FbtRules | None,
    fbt_hint: str,
) -> _Fringe:
    """Reportable fringe benefits by the employee contribution method, from the option's leases
    (``prefill.forecast_fringe``): FBT year ending in ``fy``, exact-year Rule figures only. A lease
    with no taxable value, or an entered nil (exempt), gives nil. Without the FBT figures the line
    says what to capture and counts nothing."""
    zero = Money.zero(BASE_CURRENCY)
    lines = prefill.forecast_fringe([stream], fy, [member_id], fbt, fbt_hint)
    if not lines:
        why = (
            "No lease is packaged."
            if not option.leases
            else f"No lease of this option is in force in the FBT year ending in FY {fy_label(fy)}."
        )
        return _Fringe(Figure(zero, why, SOURCE_LEASE), zero, (), False)
    line = lines[0]
    if line.status == prefill.NOT_CAPTURED:
        return _Fringe(Figure(None, line.text, SOURCE_RULES), zero, (), True)
    warnings: tuple[str, ...] = ()
    if fbt is not None:
        leases = [
            lease for _, lease in prefill.fringe_leases([stream], [member_id]).get(member_id, [])
        ]
        result = fringe.reportable_fringe_benefits(leases, fy, fbt)
        warnings = result.warnings if result is not None else ()
    return _Fringe(Figure(line.amount, line.text, SOURCE_LEASE), line.amount, warnings, False)


def _residual(option: Option) -> tuple[Figure | None, date | None]:
    """The residual due at the end of the option's lease or leases: a stated figure, not a modelled
    cash flow. No lease has none."""
    if not option.leases:
        return None, None
    stated = [lease.residual for lease in option.leases]
    ends = [lease.end_on for lease in option.leases]
    on = None if any(e is None for e in ends) else max(e for e in ends if e is not None)
    amounts = [r for r in stated if r is not None]
    if len(amounts) < len(stated):
        return Figure(None, "No residual is entered on the lease.", SOURCE_ENTERED), on
    total = Money.zero(BASE_CURRENCY)
    for amount in amounts:
        total = total + amount
    when = f" due at its end on {on.isoformat()}" if on else " (no end date is entered)"
    return (
        Figure(
            total,
            f"The residual entered on the lease{when}. A stated figure, not a modelled cash "
            "flow: how it is settled is not worked out.",
            SOURCE_ENTERED,
        ),
        on,
    )


def _term(
    option: Option,
    given_up: Figure | None,
    residual: Figure | None,
    fy: int,
    year_days: int,
    salary_days: int,
    lease_days: int,
) -> tuple[Figure | None, Figure | None, int | None]:
    """The cost over the term of a quote (ADR-0038 section 4): take-home given up held at the
    selected full year's figures, ``given up x term days / days in that year`` (one rounding), plus
    the residual. Returns ``(term_given_up, cost_over_term, term_days)``; each says what is missing
    and counts nothing."""
    if option.kind != QUOTE or given_up is None or residual is None:
        return None, None, None
    lease = option.leases[0]
    label = fy_label(fy)
    if lease.start_on is None or lease.end_on is None:
        why = "Enter the quote's start and end dates to work out its cost over the term."
        return Figure(None, why, SOURCE_CALCULATED), Figure(None, why, SOURCE_CALCULATED), None
    term_days = (lease.end_on - lease.start_on).days + 1
    if term_days <= 0:
        why = "The quote ends before it starts, so it has no term."
        return Figure(None, why, SOURCE_CALCULATED), Figure(None, why, SOURCE_CALCULATED), None
    if lease_days != year_days or salary_days != year_days:
        why = (
            f"FY {label} is not a full year in force for this quote ({min(lease_days, salary_days)}"
            f" of {year_days} days), so its figures cannot be held across the term. Choose a "
            "financial year in which it is in force for the whole year."
        )
        return Figure(None, why, SOURCE_CALCULATED), Figure(None, why, SOURCE_CALCULATED), term_days
    if given_up.amount is None:
        return (
            Figure(None, given_up.inputs, SOURCE_CALCULATED),
            Figure(None, given_up.inputs, SOURCE_CALCULATED),
            term_days,
        )
    over = scale(given_up.amount, term_days, year_days)
    held = Figure(
        over,
        f"Take-home given up {_money(given_up.amount)} a year, at FY {label}'s figures, x "
        f"{term_days} term days / {year_days} days in the year = {_money(over)}.",
        SOURCE_CALCULATED,
    )
    if residual.amount is None:
        return held, Figure(None, residual.inputs, SOURCE_CALCULATED), term_days
    cost = over + residual.amount
    return (
        held,
        Figure(
            cost,
            f"Take-home given up over the term {_money(over)} (at FY {label}'s figures) plus the "
            f"residual {_money(residual.amount)} (a stated figure) = {_money(cost)}.",
            SOURCE_CALCULATED,
        ),
        term_days,
    )


def compare(
    facts: StreamFacts,
    options: Sequence[Option],
    financial_year: int,
    member_id: int,
    born_on: date,
    rules: TaxRules | None,
    rules_note: str,
    pack_label: str,
    *,
    sg_rate: Rate | None = None,
    sg_note: str = "",
    fbt: fringe.FbtRules | None = None,
    fbt_hint: str = "",
) -> Comparison:
    """Every option's figures for the year. ``options`` must lead with No lease (the baseline for
    the deltas). ``rules`` is the year's exact Rule figures, or ``None`` with ``rules_note`` saying
    what is missing; ``sg_rate`` and ``fbt`` likewise (``None`` makes only their own line say what
    is missing). Nothing is written and nothing is carried from another year."""
    fy = financial_year
    year_days = packaging.days_in_year(fy)
    salary_days = packaging.days_in_force(fy, (facts.start_on, facts.end_on))
    if salary_days == 0:
        return Comparison(fy, year_days, 0, (), "", None)
    why = rules_note if rules is None else ""
    zero = Money.zero(BASE_CURRENCY)
    label = fy_label(fy)
    built: list[OptionResult] = []
    entered: dict[str, Money | None] = {}
    modelled: dict[str, Money | None] = {}
    for option in options:
        stream = replace(facts, leases=option.leases)
        pay = prefill.year_pay(stream, fy) or prefill.year_pay_unpackaged(stream, fy)
        if pay is None:  # unreachable: the Salary is in force (checked above)
            raise ValueError("The Salary is in force in the year.")
        how = prefill.packaging_text(stream, fy)
        benefit = _fringe(stream, option, fy, member_id, fbt, fbt_hint)
        tax: Money | None = None
        tax_why = why
        if rules is not None:
            taxable_for_tax = max(pay.gross - pay.pre_tax, zero, key=lambda m: m.amount_minor)
            try:
                tax = _salary_tax(
                    member_id, born_on, taxable_for_tax, fy, rules, pack_label, benefit.counted
                )
            except tinput.InputError as error:
                tax_why = str(error)
        flow = reconcile.model_pay(
            member_id, pay.gross, pay.pre_tax, pay.post_tax, tax, tax_why, pay.take_home, None
        )
        entered[option.key] = pay.take_home
        modelled[option.key] = flow.take_home
        part = "" if salary_days == year_days else f" for {salary_days} of {year_days} days"
        nothing = (
            "No lease is packaged."
            if not option.leases
            else f"No lease of this option is in force in FY {label}."
        )
        floored = (pay.gross - pay.pre_tax).amount_minor < 0
        tax_how = (
            f"The tax engine on the taxable salary alone for FY {label} (Rule pack "
            f"{pack_label}): income tax, Medicare levy and surcharge. No deductions, offsets, "
            "HELP or other income."
        )
        if benefit.counted.amount_minor:
            tax_how += (
                f" Reportable fringe benefits of {_money(benefit.counted)} are counted in the "
                "surcharge income, not in taxable income."
            )
        elif benefit.missing:
            tax_how += (
                " The FBT figures are not captured, so this option's reportable fringe benefits "
                "are not counted and the surcharge may be understated."
            )
        residual, residual_on = _residual(option)
        built.append(
            OptionResult(
                option.key,
                option.name,
                option.kind,
                option.obligation_id,
                _lease_days(facts, option.leases, fy),
                Figure(
                    flow.total_pay,
                    f"The Salary's stated {_money(facts.gross_annual)} a year, "
                    f"before packaging{part}.",
                    SOURCE_ENTERED,
                ),
                Figure(flow.pre_tax_packaging, how or nothing, SOURCE_LEASE),
                Figure(
                    flow.taxable_salary,
                    "Pay before packaging less pre-tax packaging"
                    + ("; the packaging is more than the pay, so it is nil." if floored else "."),
                    SOURCE_CALCULATED,
                ),
                Figure(flow.tax, tax_how if flow.tax is not None else tax_why, SOURCE_RULES),
                Figure(flow.post_tax_lease, how or nothing, SOURCE_LEASE),
                Figure(
                    flow.take_home,
                    "Taxable salary less tax less post-tax lease."
                    if flow.take_home is not None
                    else tax_why,
                    SOURCE_CALCULATED,
                ),
                None,
                None,
                _super_figure(facts, pay, fy, sg_rate, sg_note),
                benefit.figure,
                benefit.warnings,
                residual,
                residual_on,
                None,
                None,
                None,
            )
        )
    base = built[0]
    out: list[OptionResult] = [base]
    for result in built[1:]:
        given_up = _delta(
            base.take_home.amount,
            result.take_home.amount,
            base,
            "take-home",
            result.take_home.inputs if result.take_home.amount is None else "",
        )
        held, cost, term_days = _term(
            next(o for o in options if o.key == result.key),
            given_up,
            result.residual,
            fy,
            year_days,
            salary_days,
            result.lease_days,
        )
        out.append(
            replace(
                result,
                given_up=given_up,
                tax_saved=_delta(
                    base.tax.amount,
                    result.tax.amount,
                    base,
                    "tax",
                    result.tax.inputs if result.tax.amount is None else "",
                ),
                term_given_up=held,
                cost_over_term=cost,
                term_days=term_days,
            )
        )
    gap_key = next((o.key for o in options if o.kind == CURRENT), options[0].key)
    gap_name = next(r.name for r in out if r.key == gap_key)
    gap_entered, gap_modelled = entered[gap_key], modelled[gap_key]
    common = (
        None
        if gap_entered is None or gap_modelled is None
        else CommonGap(gap_key, gap_name, gap_entered, gap_modelled)
    )
    return Comparison(fy, year_days, salary_days, tuple(out), why, common)


def _delta(
    baseline: Money | None, option: Money | None, base: OptionResult, what: str, why: str
) -> Figure:
    """Baseline less option, signed: positive means the option gives up (or saves) that much."""
    if baseline is None or option is None:
        return Figure(None, why or f"No lease {what} is not available.", SOURCE_CALCULATED)
    return Figure(
        baseline - option,
        f"{base.name} {what} {_money(baseline)} less this option's {_money(option)}.",
        SOURCE_CALCULATED,
    )


@dataclass(frozen=True)
class YearPoint:
    """One option's take-home given up in one financial year, or the reason there is none."""

    key: str
    name: str
    kind: str
    #: Take-home given up (signed, No lease less the option). ``None`` is a gap, never filled.
    given_up: Money | None
    #: Why there is no figure (no tax tables, not in force, Salary not in force), or empty.
    gap_reason: str
    #: Days of the year a lease of this option is in force.
    lease_days: int
    #: True when the lease covers only part of the year (some days, not all).
    part_year: bool


@dataclass(frozen=True)
class YearRow:
    financial_year: int
    year_days: int
    points: tuple[YearPoint, ...]


def year_series(
    years: Sequence[int], compare_year: Callable[[int], Comparison]
) -> tuple[YearRow, ...]:
    """The comparison for each financial year (#184): the single-year ``compare`` (passed in as
    ``compare_year``, so nothing is forked) called once per year, reduced to take-home given up per
    option other than No lease. A year with no tax tables, a Lease not in force or a Salary not in
    force is a **gap with its reason**: nothing is carried forward, filled or extrapolated. A
    part-year is shown as the single-year figure is (scaled by its days), and flagged."""
    rows: list[YearRow] = []
    for fy in years:
        result = compare_year(fy)
        points: list[YearPoint] = []
        if result.salary_days == 0:
            rows.append(YearRow(fy, result.year_days, ()))
            continue
        for option in result.options:
            if option.given_up is None:  # No lease is the baseline
                continue
            in_force = option.lease_days > 0
            reason = ""
            amount = option.given_up.amount
            if not in_force:
                amount = None
                reason = (
                    f"{option.name} is not in force in FY {fy_label(fy)}, so nothing is given up."
                )
            elif amount is None:
                reason = option.given_up.inputs
            points.append(
                YearPoint(
                    option.key,
                    option.name,
                    option.kind,
                    amount,
                    reason,
                    option.lease_days,
                    0 < option.lease_days < result.year_days,
                )
            )
        rows.append(YearRow(fy, result.year_days, tuple(points)))
    return tuple(rows)
