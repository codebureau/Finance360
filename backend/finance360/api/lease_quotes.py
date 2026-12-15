"""Lease quote endpoints (ADR-0037, issue #181). Thin, over ``capabilities.projection.obligations``.

A **Lease quote** is an Obligation with ``status='quote'``: an offer being considered on a Salary,
stated by hand with the same fields as a Lease. It is excluded from every household figure; only
these routes read it. Same shapes as ``/api/leases``.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from finance360.api.household import ERRORS, ContextDep, SessionDep
from finance360.api.leases import LeaseIn, LeaseOut, lease_input, lease_out
from finance360.capabilities.household.service import household_today
from finance360.capabilities.projection import obligations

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
