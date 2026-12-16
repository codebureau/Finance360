"""Comparing Lease quotes for one financial year: pure functions over a substituted lease set
(ADR-0038 sections 1 to 5, issue #182).

A **Lease comparison** is a view on one Salary for one financial year. Its columns are **No lease**,
**Keep current** (when an existing Lease is packaged from the Salary) and one per Lease quote. **A
quote replaces the current Lease**: in a quote's column the Salary's lease set is that quote alone.
Per option this builds ``dataclasses.replace(facts, leases=<the option's set>)`` and then reuses,
without new tax maths, ``prefill.year_pay`` (and its nil-packaging variant for No lease), the engine
on the taxable salary alone and ``reconcile.model_pay``: exactly what the Income reconciliation's
modelled take-home does (ADR-0037 section 3). The tax is the engine's total tax on that salary
alone, with no deductions, offsets, HELP or other income, so it is a model; fringe benefits and
super are not part of it (#183).

**Missing Rule figures** (section 5): with no tax tables for the year the tax, take-home and every
delta say what is missing and count nothing; pay, packaging and taxable salary still show. A year's
figures are used exactly, never carried or defaulted.

Every figure carries its inputs in plain words and its source (entered, lease-derived, Rule figure
or calculated), for the "Show figures" view. No I/O, no database: ``projection.service`` reads the
Salary, the leases, the quotes and the Rule pack and calls this. It is on its own import-linter
contract (not the projection's pure-module list, which forbids Tax).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

from finance360.capabilities.tax import engine, prefill, reconcile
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
from finance360.core.money import BASE_CURRENCY, Money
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
    member_id: int, born_on: date, taxable: Money, fy: int, rules: TaxRules, pack_label: str
) -> Money:
    """The engine's total tax (income tax, Medicare levy, surcharge) on the taxable salary alone,
    as the Income reconciliation's model does."""
    tax_input = TaxInput(
        TAX_INPUT_VERSION,
        fy,
        (MemberInput(member_id, born_on, ((SALARY_LABEL, taxable),)),),
        0,
        rules,
        (Provenance("rule_pack", pack_label),),
    )
    return engine.estimate(tax_input).members[0].total_tax


def compare(
    facts: StreamFacts,
    options: Sequence[Option],
    financial_year: int,
    member_id: int,
    born_on: date,
    rules: TaxRules | None,
    rules_note: str,
    pack_label: str,
) -> Comparison:
    """Every option's figures for the year. ``options`` must lead with No lease (the baseline for
    the deltas). ``rules`` is the year's exact Rule figures, or ``None`` with ``rules_note`` saying
    what is missing. Nothing is written and nothing is carried from another year."""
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
        tax: Money | None = None
        tax_why = why
        if rules is not None:
            taxable_for_tax = max(pay.gross - pay.pre_tax, zero, key=lambda m: m.amount_minor)
            try:
                tax = _salary_tax(member_id, born_on, taxable_for_tax, fy, rules, pack_label)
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
                Figure(
                    flow.tax,
                    (
                        f"The tax engine on the taxable salary alone for FY {label} (Rule pack "
                        f"{pack_label}): income tax, Medicare levy and surcharge. No deductions, "
                        "offsets, HELP or other income; the surcharge tier ignores reportable "
                        "fringe benefits."
                    )
                    if flow.tax is not None
                    else tax_why,
                    SOURCE_RULES,
                ),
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
            )
        )
    base = built[0]
    out: list[OptionResult] = [base]
    for result in built[1:]:
        out.append(
            replace(
                result,
                given_up=_delta(
                    base.take_home.amount,
                    result.take_home.amount,
                    base,
                    "take-home",
                    result.take_home.inputs if result.take_home.amount is None else "",
                ),
                tax_saved=_delta(
                    base.tax.amount,
                    result.tax.amount,
                    base,
                    "tax",
                    result.tax.inputs if result.tax.amount is None else "",
                ),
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
