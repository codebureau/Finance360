"""Lease endpoints (ADR-0037). Thin: every rule lives in ``capabilities.projection.obligations``
and the pure ``capabilities.projection.lease``.

A **Lease** is an existing novated lease packaged from a Member's Salary. Amounts are plain decimal
strings in AUD, never JSON numbers. Quotes are excluded from every list here; they have their own
routes (``lease_quotes``). The warnings are sentences about figures that disagree; they never
reject a save.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from finance360.api.household import ERRORS, ContextDep, SessionDep
from finance360.capabilities.household.service import household_today
from finance360.capabilities.projection import lease, obligations
from finance360.core.models.obligation import Obligation
from finance360.core.money import format_amount

router = APIRouter(prefix="/api/leases", tags=["leases"])


class PayFlowOut(BaseModel):
    gross: str = Field(description="One pay period of the Salary, before packaging.")
    pre_tax: str = Field(description="The pre-tax portion taken out of gross.")
    tax_and_other: str = Field(
        description="The balance: gross less both portions and take-home. Not a tax calculation."
    )
    post_tax: str = Field(description="The post-tax portion taken out of net pay.")
    take_home: str = Field(description="One pay period of the entered take-home pay.")
    consistent: bool = Field(description="False when the balance is negative.")


class TermOut(BaseModel):
    state: str = Field(description="not_started, in_force, ended or undated.")
    payments_total: int | None
    payments_left: int | None = Field(description="Whole pay periods to the end date, from dates.")
    as_at: date


class LeaseOut(BaseModel):
    id: int
    name: str
    notes: str | None
    kind_key: str
    status: str = Field(
        description="existing, or quote (a quote is listed under /api/lease-quotes)."
    )
    member_id: int
    member_name: str
    income_stream_id: int
    income_stream_name: str
    frequency: str
    payment: str = Field(description="Per pay period: pre-tax portion plus post-tax portion.")
    pre_tax_portion: str
    post_tax_portion: str
    running_costs: str | None = Field(description="Per pay period, included in the payment.")
    residual: str = Field(description="Due on the end date; not part of the payment.")
    taxable_value: str | None = Field(description="Annual taxable value, as entered.")
    start_on: date
    end_on: date
    warnings: list[str]
    flow: PayFlowOut
    term: TermOut


class LeaseIn(BaseModel):
    name: str = ""
    income_stream_id: int = Field(default=0, description="The Salary the lease is packaged from.")
    frequency: str = Field(
        default="", description="weekly, fortnightly or monthly (the pay period)."
    )
    payment: str = Field(default="", description="Per pay period, a decimal amount.")
    pre_tax_portion: str = Field(default="", description="Per pay period, before tax.")
    post_tax_portion: str = Field(default="", description="Per pay period, from net pay.")
    running_costs: str | None = Field(
        default=None, description="Per pay period, already included in the payment."
    )
    residual: str = Field(default="", description="Due on the end date.")
    taxable_value: str | None = Field(
        default=None, description="Annual, as the employer states it."
    )
    start_on: date | None = None
    end_on: date | None = None
    notes: str | None = None


def lease_out(row: Obligation, as_at: date) -> LeaseOut:
    terms = obligations.terms_of(row)
    stream = terms.income_stream
    take_home = stream.take_home_annual
    if take_home is None or row.start_on is None or row.end_on is None:
        raise ValueError(f"Lease {row.id} is missing a figure the service requires")
    flow = lease.pay_flow(
        terms.frequency,
        stream.gross_annual,
        take_home,
        terms.pre_tax_portion,
        terms.post_tax_portion,
    )
    term = lease.term(terms.frequency, row.start_on, row.end_on, as_at)
    return LeaseOut(
        id=row.id,
        name=row.name,
        notes=row.notes,
        kind_key=row.kind_key,
        status=row.status,
        member_id=row.member_id,
        member_name=row.member.name,
        income_stream_id=stream.id,
        income_stream_name=stream.name,
        frequency=terms.frequency,
        payment=format_amount(terms.payment),
        pre_tax_portion=format_amount(terms.pre_tax_portion),
        post_tax_portion=format_amount(terms.post_tax_portion),
        running_costs=None if terms.running_costs is None else format_amount(terms.running_costs),
        residual=format_amount(terms.residual),
        taxable_value=None if terms.taxable_value is None else format_amount(terms.taxable_value),
        start_on=row.start_on,
        end_on=row.end_on,
        warnings=lease.warnings(obligations.figures_of(row)),
        flow=PayFlowOut(
            gross=format_amount(flow.gross),
            pre_tax=format_amount(flow.pre_tax),
            tax_and_other=format_amount(flow.tax_and_other),
            post_tax=format_amount(flow.post_tax),
            take_home=format_amount(flow.take_home),
            consistent=flow.consistent,
        ),
        term=TermOut(
            state=term.state,
            payments_total=term.payments_total,
            payments_left=term.payments_left,
            as_at=as_at,
        ),
    )


def lease_input(body: LeaseIn) -> obligations.LeaseInput:
    return obligations.LeaseInput(
        name=body.name,
        income_stream_id=body.income_stream_id,
        frequency=body.frequency,
        payment=body.payment,
        pre_tax_portion=body.pre_tax_portion,
        post_tax_portion=body.post_tax_portion,
        residual=body.residual,
        start_on=body.start_on,
        end_on=body.end_on,
        running_costs=body.running_costs,
        taxable_value=body.taxable_value,
        notes=body.notes,
    )


@router.get("", response_model=list[LeaseOut], operation_id="listLeases")
def list_leases(session: SessionDep, income_stream_id: int | None = None) -> list[LeaseOut]:
    """Existing leases, optionally those packaged from one Salary. Quotes are never listed."""
    today = household_today(session)
    rows = obligations.list_leases(session, stream_id=income_stream_id)
    return [lease_out(r, today) for r in rows]


@router.get(
    "/{lease_id}",
    response_model=LeaseOut,
    operation_id="getLease",
    responses=ERRORS,  # type: ignore[arg-type]
)
def get_lease(lease_id: int, session: SessionDep) -> LeaseOut:
    return lease_out(obligations.get_lease(session, lease_id), household_today(session))


@router.post(
    "",
    status_code=201,
    response_model=LeaseOut,
    operation_id="createLease",
    responses=ERRORS,  # type: ignore[arg-type]
)
def create_lease(body: LeaseIn, session: SessionDep, ctx: ContextDep) -> LeaseOut:
    return lease_out(
        obligations.create_lease(session, ctx, lease_input(body)), household_today(session)
    )


@router.put(
    "/{lease_id}",
    response_model=LeaseOut,
    operation_id="updateLease",
    responses=ERRORS,  # type: ignore[arg-type]
)
def update_lease(lease_id: int, body: LeaseIn, session: SessionDep, ctx: ContextDep) -> LeaseOut:
    row = obligations.update_lease(session, ctx, lease_id, lease_input(body))
    return lease_out(row, household_today(session))


@router.delete(
    "/{lease_id}",
    status_code=204,
    operation_id="deleteLease",
    responses=ERRORS,  # type: ignore[arg-type]
)
def delete_lease(lease_id: int, session: SessionDep, ctx: ContextDep) -> Response:
    obligations.delete_lease(session, ctx, lease_id)
    return Response(status_code=204)
