"""Lease quote endpoints (ADR-0037, issue #181). Thin, over ``capabilities.projection.obligations``.

A **Lease quote** is an Obligation with ``status='quote'``: an offer being considered on a Salary,
stated by hand with the same fields as a Lease. It is excluded from every household figure; only
these routes read it. Same shapes as ``/api/leases``. The Lease comparison (ADR-0038) is a
read-only view over them.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from finance360.api.household import ERRORS, ContextDep, SessionDep
from finance360.api.leases import LeaseIn, LeaseOut, lease_input, lease_out
from finance360.capabilities.household.service import household_today
from finance360.capabilities.projection import lease, lease_compare, obligations
from finance360.capabilities.projection import service as projection
from finance360.core.money import Money, format_amount
from finance360.core.rulepack import fy_label

router = APIRouter(prefix="/api/lease-quotes", tags=["lease-quotes"])


@router.get("", response_model=list[LeaseOut], operation_id="listLeaseQuotes")
def list_quotes(session: SessionDep, income_stream_id: int | None = None) -> list[LeaseOut]:
    """Lease quotes, optionally those on one Salary. Existing leases are never listed here."""
    today = household_today(session)
    return [
        lease_out(r, today) for r in obligations.list_quotes(session, stream_id=income_stream_id)
    ]


@router.post(
    "",
    status_code=201,
    response_model=LeaseOut,
    operation_id="createLeaseQuote",
    responses=ERRORS,  # type: ignore[arg-type]
)
def create_quote(body: LeaseIn, session: SessionDep, ctx: ContextDep) -> LeaseOut:
    row = obligations.create_lease(session, ctx, lease_input(body), obligations.QUOTE)
    return lease_out(row, household_today(session))


@router.put(
    "/{quote_id}",
    response_model=LeaseOut,
    operation_id="updateLeaseQuote",
    responses=ERRORS,  # type: ignore[arg-type]
)
def update_quote(quote_id: int, body: LeaseIn, session: SessionDep, ctx: ContextDep) -> LeaseOut:
    row = obligations.update_lease(session, ctx, quote_id, lease_input(body), obligations.QUOTE)
    return lease_out(row, household_today(session))


@router.delete(
    "/{quote_id}",
    status_code=204,
    operation_id="deleteLeaseQuote",
    responses=ERRORS,  # type: ignore[arg-type]
)
def delete_quote(quote_id: int, session: SessionDep, ctx: ContextDep) -> Response:
    obligations.delete_lease(session, ctx, quote_id, obligations.QUOTE)
    return Response(status_code=204)


class AcceptanceWarningOut(BaseModel):
    kind: str = Field(description="overlap or no_start.")
    message: str
    lease_id: int | None = Field(description="For an overlap, the Lease whose dates to edit.")


class AcceptanceOut(BaseModel):
    warnings: list[AcceptanceWarningOut]


class AcceptedOut(AcceptanceOut):
    lease: LeaseOut = Field(description="The quote, now an existing Lease.")


def _warnings(found: list[lease.AcceptanceWarning]) -> list[AcceptanceWarningOut]:
    return [
        AcceptanceWarningOut(kind=w.kind, message=w.message, lease_id=w.lease_id) for w in found
    ]


@router.get(
    "/{quote_id}/acceptance",
    response_model=AcceptanceOut,
    operation_id="previewLeaseQuoteAcceptance",
    responses=ERRORS,  # type: ignore[arg-type]
)
def preview_acceptance(quote_id: int, session: SessionDep) -> AcceptanceOut:
    """What accepting the quote would warn about (an overlapping Lease, no start date). Writes
    nothing."""
    return AcceptanceOut(warnings=_warnings(obligations.acceptance_warnings(session, quote_id)))


@router.post(
    "/{quote_id}/accept",
    response_model=AcceptedOut,
    operation_id="acceptLeaseQuote",
    responses=ERRORS,  # type: ignore[arg-type]
)
def accept_quote(quote_id: int, session: SessionDep, ctx: ContextDep) -> AcceptedOut:
    """Make the quote a Lease (its status changes, nothing else). It warns about an overlap with
    another Lease on the Salary or a missing start date and refuses nothing; the current Lease is
    never ended."""
    accepted = obligations.accept_quote(session, ctx, quote_id)
    return AcceptedOut(
        lease=lease_out(accepted.row, household_today(session)),
        warnings=_warnings(accepted.warnings),
    )


class ComparedFigureOut(BaseModel):
    amount: str | None = Field(
        description="A decimal amount in AUD, signed, or null when it cannot be worked out."
    )
    inputs: str = Field(description="How it was reached, or why it cannot be, in plain words.")
    source: str = Field(description="entered, lease_derived, rule_figure or calculated.")


class ComparedOptionOut(BaseModel):
    key: str
    name: str
    kind: str = Field(description="no_lease, current or quote.")
    quote_id: int | None = Field(description="The quote's id, for a quote.")
    lease_days: int = Field(description="Days of the year a lease of this option is in force.")
    pay_before_packaging: ComparedFigureOut
    pre_tax_packaging: ComparedFigureOut
    taxable_salary: ComparedFigureOut
    tax: ComparedFigureOut
    post_tax_lease: ComparedFigureOut
    take_home: ComparedFigureOut
    take_home_given_up: ComparedFigureOut | None = Field(
        description="No lease's take-home less this option's, signed. Null for No lease."
    )
    tax_saved: ComparedFigureOut | None = Field(
        description="No lease's tax less this option's, signed. Null for No lease."
    )
    employer_super: ComparedFigureOut = Field(
        description="Employer super for the year on the Salary's SG base, before the fund's "
        "contributions tax. Null amount when the Rule pack holds no SG rate for the year."
    )
    reportable_fringe_benefits: ComparedFigureOut = Field(
        description="By the employee contribution method, FBT year ending in the financial year. "
        "Nil for an exempt quote; null amount when the FBT figures are not captured."
    )
    fringe_warnings: list[str] = Field(
        description="A shortfall of the taxable value over the contribution, stated not adjusted."
    )
    residual: ComparedFigureOut | None = Field(
        description="A stated figure due at the end of the lease, not a modelled cash flow. "
        "Null for No lease."
    )
    residual_on: date | None = Field(description="The lease's end date, when the residual is due.")
    term_days: int | None = Field(
        description="Quotes only: days from start to end, both counted. Null if a date is missing."
    )
    term_take_home_given_up: ComparedFigureOut | None = Field(
        description="Quotes only: take-home given up (a full year) x term days / days in the "
        "year, at the selected year's figures."
    )
    cost_over_term: ComparedFigureOut | None = Field(
        description="Quotes only: take-home given up over the term plus the residual."
    )


class ComparisonGapOut(BaseModel):
    baseline_name: str = Field(description="The column the gap is stated against.")
    entered_take_home: str
    modelled_take_home: str
    gap: str = Field(description="Entered less modelled, signed. Common to every column.")


class ComparisonYearOut(BaseModel):
    financial_year: int = Field(description="The year it ends in: 2028 is FY 2027-28.")
    label: str


class LeaseComparisonOut(BaseModel):
    income_stream_id: int
    income_stream_name: str
    member_name: str
    financial_year: int
    financial_year_label: str
    years: list[ComparisonYearOut]
    default_year: int
    default_note: str = Field(description="Why the default is not a full year, or empty.")
    year_days: int
    salary_days: int = Field(description="Days the Salary is in force; 0 means nothing to show.")
    rule_pack: str
    tax_available: bool
    tax_note: str = Field(description="What the year's Rule figures lack, or empty.")
    options: list[ComparedOptionOut]
    common_gap: ComparisonGapOut | None
    exclusions: list[str] = Field(description="What the cost over the term leaves out.")


def _figure(figure: lease_compare.Figure) -> ComparedFigureOut:
    return ComparedFigureOut(
        amount=None if figure.amount is None else format_amount(figure.amount),
        inputs=figure.inputs,
        source=figure.source,
    )


def _opt_figure(figure: lease_compare.Figure | None) -> ComparedFigureOut | None:
    return None if figure is None else _figure(figure)


def _amount(money: Money) -> str:
    return format_amount(money)


@router.get(
    "/comparison",
    response_model=LeaseComparisonOut,
    operation_id="getLeaseComparison",
    responses=ERRORS,  # type: ignore[arg-type]
)
def lease_comparison(
    session: SessionDep,
    income_stream_id: Annotated[int, Query(description="The Salary the quotes are packaged from.")],
    financial_year: Annotated[
        int | None,
        Query(
            ge=1990,
            le=2200,
            description="The year it ends in: 2028 is FY 2027-28. Default: the first full year.",
        ),
    ] = None,
) -> LeaseComparisonOut:
    """No lease, the current Lease and each Lease quote on a Salary for one financial year:
    pay, packaging, tax, modelled take-home, super, reportable fringe benefits, the residual and
    each quote's cost over the term, with each figure's inputs and source. A live view:
    it writes nothing. A year without tax tables says what is missing and compares nothing."""
    view = projection.compare_lease_quotes(session, income_stream_id, financial_year)
    result = view.comparison
    gap = result.common_gap
    return LeaseComparisonOut(
        income_stream_id=view.stream_id,
        income_stream_name=view.stream_name,
        member_name=view.member_name,
        financial_year=result.financial_year,
        financial_year_label=fy_label(result.financial_year),
        years=[ComparisonYearOut(financial_year=y, label=fy_label(y)) for y in view.years],
        default_year=view.default_year,
        default_note=view.default_note,
        year_days=result.year_days,
        salary_days=result.salary_days,
        rule_pack=view.pack_label,
        tax_available=not result.tax_note,
        tax_note=result.tax_note,
        options=[
            ComparedOptionOut(
                key=o.key,
                name=o.name,
                kind=o.kind,
                quote_id=o.obligation_id,
                lease_days=o.lease_days,
                pay_before_packaging=_figure(o.pay_before),
                pre_tax_packaging=_figure(o.pre_tax),
                taxable_salary=_figure(o.taxable),
                tax=_figure(o.tax),
                post_tax_lease=_figure(o.post_tax),
                take_home=_figure(o.take_home),
                take_home_given_up=_opt_figure(o.given_up),
                tax_saved=_opt_figure(o.tax_saved),
                employer_super=_figure(o.employer_super),
                reportable_fringe_benefits=_figure(o.fringe_benefits),
                fringe_warnings=list(o.fringe_warnings),
                residual=_opt_figure(o.residual),
                residual_on=o.residual_on,
                term_days=o.term_days,
                term_take_home_given_up=_opt_figure(o.term_given_up),
                cost_over_term=_opt_figure(o.cost_over_term),
            )
            for o in result.options
        ],
        common_gap=None
        if gap is None
        else ComparisonGapOut(
            baseline_name=gap.baseline_name,
            entered_take_home=_amount(gap.entered),
            modelled_take_home=_amount(gap.modelled),
            gap=_amount(gap.gap),
        ),
        exclusions=list(result.exclusions),
    )


class YearPointOut(BaseModel):
    key: str = Field(description="The option's key, as in the one-year comparison.")
    name: str
    kind: str = Field(description="current or quote.")
    quote_id: int | None
    take_home_given_up: str | None = Field(
        description="A decimal amount in AUD, signed (No lease less the option), or null for a gap."
    )
    gap_reason: str = Field(description="Why there is no figure, or empty.")
    lease_days: int = Field(description="Days of the year a lease of this option is in force.")
    part_year: bool = Field(description="True when the lease covers only part of the year.")


class YearRowOut(BaseModel):
    financial_year: int = Field(description="The year it ends in: 2028 is FY 2027-28.")
    label: str
    year_days: int
    points: list[YearPointOut] = Field(
        description="One per option except No lease; empty when the Salary is not in force."
    )


class LeaseYearsOut(BaseModel):
    income_stream_id: int
    income_stream_name: str
    member_name: str
    years: list[YearRowOut] = Field(
        description="Each financial year from the earliest quote start to the latest quote end."
    )


@router.get(
    "/comparison/years",
    response_model=LeaseYearsOut,
    operation_id="getLeaseComparisonByYear",
    responses=ERRORS,  # type: ignore[arg-type]
)
def lease_comparison_by_year(
    session: SessionDep,
    income_stream_id: Annotated[int, Query(description="The Salary the quotes are packaged from.")],
) -> LeaseYearsOut:
    """Take-home given up per financial year for each option across the longest term, from the
    same per-year comparison as the one-year view. A part-year is flagged; a year with no figures
    (no tax tables, not in force) is a gap with its reason, never carried or extrapolated.
    A live view: it writes nothing."""
    view = projection.compare_lease_quotes_by_year(session, income_stream_id)
    return LeaseYearsOut(
        income_stream_id=view.stream_id,
        income_stream_name=view.stream_name,
        member_name=view.member_name,
        years=[
            YearRowOut(
                financial_year=row.financial_year,
                label=fy_label(row.financial_year),
                year_days=row.year_days,
                points=[
                    YearPointOut(
                        key=p.key,
                        name=p.name,
                        kind=p.kind,
                        quote_id=int(p.key.removeprefix("quote-"))
                        if p.kind == lease_compare.QUOTE
                        else None,
                        take_home_given_up=None
                        if p.given_up is None
                        else format_amount(p.given_up),
                        gap_reason=p.gap_reason,
                        lease_days=p.lease_days,
                        part_year=p.part_year,
                    )
                    for p in row.points
                ],
            )
            for row in view.rows
        ],
    )
