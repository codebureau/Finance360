"""Obligation services: the novated lease (ADR-0037 section 1).

Reads and writes of ``obligation`` and ``obligation_lease``. Mutating functions take the caller's
``Session`` and an explicit ``AuditContext``, write the audit record (entity type ``obligation``) in
that session and flush, never commit. Rows are edited in place; the Audit trail is the history.

A row is an **existing** lease or a **quote** (``status``). Every list here excludes quotes unless
asked, so a quote can never reach a household figure (ADR-0037); quotes have their own list
(``list_quotes``) and the same create, edit and delete, which keep the row's status. A lease belongs
to the Member who owns its Salary and is packaged from it.
Nothing here changes a figure the household stated: the split check warns (``lease.warnings``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finance360.capabilities.household import service as household
from finance360.capabilities.projection import income, lease
from finance360.core import audit
from finance360.core.audit import AuditContext
from finance360.core.errors import FieldError, NotFoundError, ValidationError
from finance360.core.models.income_stream import IncomeStream
from finance360.core.models.obligation import Obligation, ObligationLease
from finance360.core.money import BASE_CURRENCY, Money, MoneyError, format_amount, parse_amount

NAME_MAX = 200
NOTES_MAX = 500
EXISTING = "existing"
QUOTE = "quote"


@dataclass(frozen=True)
class LeaseInput:
    """What the household states. Amounts are decimal text in AUD (never a float), per pay period
    except the residual and the annual taxable value."""

    name: str
    income_stream_id: int
    frequency: str
    payment: str
    pre_tax_portion: str
    post_tax_portion: str
    residual: str
    start_on: date | None
    end_on: date | None
    running_costs: str | None = None
    taxable_value: str | None = None
    notes: str | None = None


# --- reads ---------------------------------------------------------------------------------


_NOUN = {EXISTING: "Lease", QUOTE: "Lease quote"}


def get_lease(session: Session, obligation_id: int, status: str = EXISTING) -> Obligation:
    """A lease of the given status (existing by default); a quote id is not found as a lease."""
    row = session.get(Obligation, obligation_id)
    if row is None or row.lease is None or row.status != status:
        raise NotFoundError(f"{_NOUN[status]} {obligation_id} does not exist.")
    return row


def list_leases(
    session: Session, *, stream_id: int | None = None, include_quotes: bool = False
) -> list[Obligation]:
    """Leases by name. **Quotes are excluded unless asked for**, so no household figure sees one."""
    statement = (
        select(Obligation)
        .join(ObligationLease, ObligationLease.obligation_id == Obligation.id)
        .where(Obligation.kind_key == lease.NOVATED_LEASE)
        .order_by(Obligation.name, Obligation.id)
    )
    if not include_quotes:
        statement = statement.where(Obligation.status == EXISTING)
    if stream_id is not None:
        statement = statement.where(ObligationLease.income_stream_id == stream_id)
    return list(session.scalars(statement))


def list_quotes(session: Session, *, stream_id: int | None = None) -> list[Obligation]:
    """Lease quotes by name, optionally those on one Salary. Nothing else reads quotes."""
    statement = (
        select(Obligation)
        .join(ObligationLease, ObligationLease.obligation_id == Obligation.id)
        .where(Obligation.kind_key == lease.NOVATED_LEASE, Obligation.status == QUOTE)
        .order_by(Obligation.name, Obligation.id)
    )
    if stream_id is not None:
        statement = statement.where(ObligationLease.income_stream_id == stream_id)
    return list(session.scalars(statement))


def terms_of(row: Obligation) -> ObligationLease:
    """The lease terms of a lease row (a lease always has them; the schema holds both together)."""
    if row.lease is None:
        raise ValueError(f"Obligation {row.id} has no lease terms")
    return row.lease


def figures_of(row: Obligation) -> lease.LeaseFigures:
    """The lease's stated figures as the pure rules read them."""
    terms = terms_of(row)
    return lease.LeaseFigures(
        terms.frequency,
        terms.payment,
        terms.pre_tax_portion,
        terms.post_tax_portion,
        terms.running_costs,
        row.start_on,
        row.end_on,
    )


def lease_count_for_stream(session: Session, stream_id: int) -> int:
    """How many leases (of any status) are packaged from this Salary: it cannot be deleted while
    one is."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(ObligationLease)
            .where(ObligationLease.income_stream_id == stream_id)
        )
        or 0
    )


# --- audit snapshots -----------------------------------------------------------------------


def _money(money: Money | None) -> dict[str, object] | None:
    return None if money is None else {"minor": money.amount_minor, "ccy": money.currency}


def _snapshot(row: Obligation) -> dict[str, object]:
    terms = terms_of(row)
    return {
        "name": row.name,
        "kind_key": row.kind_key,
        "status": row.status,
        "member_id": row.member_id,
        "income_stream_id": terms.income_stream_id,
        "frequency": terms.frequency,
        "payment": _money(terms.payment),
        "pre_tax_portion": _money(terms.pre_tax_portion),
        "post_tax_portion": _money(terms.post_tax_portion),
        "running_costs": _money(terms.running_costs),
        "residual": _money(terms.residual),
        "taxable_value": _money(terms.taxable_value),
        "start_on": row.start_on.isoformat() if row.start_on else None,
        "end_on": row.end_on.isoformat() if row.end_on else None,
        "notes": row.notes,
    }


# --- validation ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Checked:
    name: str
    notes: str | None
    stream: IncomeStream
    frequency: str
    payment: Money
    pre_tax: Money
    post_tax: Money
    running_costs: Money | None
    residual: Money
    taxable_value: Money | None
    start_on: date
    end_on: date


def _amount(
    text: str | None, field: str, errors: list[FieldError], *, required: bool
) -> Money | None:
    if text is None or not text.strip():
        if required:
            errors.append(FieldError(field, "Enter an amount."))
        return None
    try:
        money = parse_amount(text, BASE_CURRENCY)
    except MoneyError as error:
        errors.append(FieldError(field, str(error)))
        return None
    if money.amount_minor < 0:
        errors.append(FieldError(field, "Enter an amount of 0 or more."))
        return None
    return money


def _check(session: Session, given: LeaseInput) -> _Checked:
    errors: list[FieldError] = []
    name, name_errors = household.validate_name(given.name)
    errors += [FieldError(e.field, e.message) for e in name_errors]
    notes = (given.notes or "").strip() or None
    if notes is not None and len(notes) > NOTES_MAX:
        errors.append(FieldError("notes", f"Notes must be at most {NOTES_MAX} characters."))

    stream = session.get(IncomeStream, given.income_stream_id)
    if stream is None:
        errors.append(FieldError("income_stream_id", "This Salary does not exist."))
    elif stream.type_key != income.SALARY:
        errors.append(FieldError("income_stream_id", "A lease is packaged from a Salary."))
    if given.frequency not in lease.PERIODS_PER_YEAR:
        errors.append(
            FieldError("frequency", "Choose weekly, fortnightly or monthly, the pay period.")
        )

    payment = _amount(given.payment, "payment", errors, required=True)
    if payment is not None and payment.amount_minor == 0:
        errors.append(FieldError("payment", "Enter an amount above 0."))
    pre_tax = _amount(given.pre_tax_portion, "pre_tax_portion", errors, required=True)
    post_tax = _amount(given.post_tax_portion, "post_tax_portion", errors, required=True)
    running = _amount(given.running_costs, "running_costs", errors, required=False)
    residual = _amount(given.residual, "residual", errors, required=True)
    taxable = _amount(given.taxable_value, "taxable_value", errors, required=False)

    if given.start_on is None:
        errors.append(FieldError("start_on", "Enter the date the lease starts."))
    if given.end_on is None:
        errors.append(FieldError("end_on", "Enter the date the lease ends."))
    if given.start_on and given.end_on and given.end_on <= given.start_on:
        errors.append(FieldError("end_on", "The end date must be after the start date."))

    if (
        errors
        or stream is None
        or payment is None
        or pre_tax is None
        or post_tax is None
        or residual is None
        or given.start_on is None
        or given.end_on is None
    ):
        raise ValidationError(errors)
    return _Checked(
        name,
        notes,
        stream,
        given.frequency,
        payment,
        pre_tax,
        post_tax,
        running,
        residual,
        taxable,
        given.start_on,
        given.end_on,
    )


def _apply(row: Obligation, terms: ObligationLease, c: _Checked) -> None:
    row.name = c.name
    row.notes = c.notes
    row.kind_key = lease.NOVATED_LEASE
    row.member_id = c.stream.owners[0].member_id
    row.start_on, row.end_on = c.start_on, c.end_on
    terms.income_stream_id = c.stream.id
    terms.frequency = c.frequency
    terms.payment = c.payment
    terms.pre_tax_portion = c.pre_tax
    terms.post_tax_portion = c.post_tax
    terms.residual = c.residual
    for field, value in (("running_costs", c.running_costs), ("taxable_value", c.taxable_value)):
        setattr(terms, f"{field}_minor", None if value is None else value.amount_minor)
        setattr(terms, f"{field}_ccy", None if value is None else value.currency)


def _summary(row: Obligation) -> str:
    terms = terms_of(row)
    noun = "lease quote" if row.status == QUOTE else "lease"
    return (
        f"{noun} '{row.name}' "
        f"({format_amount(terms.payment)} a {lease.FREQUENCY_LABEL[terms.frequency]})"
    )


# --- writes --------------------------------------------------------------------------------


def create_lease(
    session: Session, context: AuditContext, given: LeaseInput, status: str = EXISTING
) -> Obligation:
    """State a novated lease on a Salary: an **existing** one, or (``status="quote"``) a quote."""
    c = _check(session, given)
    zero = Money.zero(BASE_CURRENCY)
    row = Obligation(name=c.name, kind_key=lease.NOVATED_LEASE, status=status, member_id=0)
    terms = ObligationLease(
        income_stream_id=c.stream.id,
        frequency=c.frequency,
        payment=zero,
        pre_tax_portion=zero,
        post_tax_portion=zero,
        residual=zero,
    )
    row.lease = terms
    _apply(row, terms, c)
    session.add(row)
    session.flush()
    audit.record(
        session,
        context,
        entity_type="obligation",
        entity_id=row.id,
        action="create",
        after=_snapshot(row),
        summary=f"Added {_summary(row)} on {c.stream.name}",
    )
    return row


def update_lease(
    session: Session,
    context: AuditContext,
    obligation_id: int,
    given: LeaseInput,
    status: str = EXISTING,
) -> Obligation:
    """Correct a lease (or quote) in place; the Audit trail keeps what it said before. The status
    never changes here."""
    row = get_lease(session, obligation_id, status)
    terms = terms_of(row)
    c = _check(session, given)
    before = _snapshot(row)
    _apply(row, terms, c)
    session.flush()
    after = _snapshot(row)
    if after != before:
        audit.record(
            session,
            context,
            entity_type="obligation",
            entity_id=row.id,
            action="update",
            before=before,
            after=after,
            summary=f"Edited {_summary(row)}",
        )
    return row


def delete_lease(
    session: Session, context: AuditContext, obligation_id: int, status: str = EXISTING
) -> None:
    row = get_lease(session, obligation_id, status)
    before = _snapshot(row)
    summary = f"Deleted {_summary(row)}"
    session.delete(row)
    session.flush()
    audit.record(
        session,
        context,
        entity_type="obligation",
        entity_id=obligation_id,
        action="delete",
        before=before,
        summary=summary,
    )


@dataclass(frozen=True)
class Accepted:
    """A quote that is now a Lease, and what to warn about (the acceptance refuses nothing)."""

    row: Obligation
    warnings: list[lease.AcceptanceWarning]


def acceptance_warnings(session: Session, quote_id: int) -> list[lease.AcceptanceWarning]:
    """What accepting this quote would warn about, without changing anything."""
    quote = get_lease(session, quote_id, QUOTE)
    others = [
        lease.SpanOf(r.id, r.name, r.start_on, r.end_on)
        for r in list_leases(session, stream_id=terms_of(quote).income_stream_id)
    ]
    return lease.acceptance_warnings(quote.start_on, quote.end_on, others)


def accept_quote(session: Session, context: AuditContext, quote_id: int) -> Accepted:
    """Make a quote a Lease: its ``status`` changes to ``existing`` and nothing else does. The
    current Lease is never ended or edited here; overlap and a missing start date warn."""
    warnings = acceptance_warnings(session, quote_id)  # read before the status changes
    row = get_lease(session, quote_id, QUOTE)
    before = _snapshot(row)
    row.status = EXISTING
    session.flush()
    audit.record(
        session,
        context,
        entity_type="obligation",
        entity_id=row.id,
        action="update",
        before=before,
        after=_snapshot(row),
        summary=f"Accepted lease quote '{row.name}' as a lease",
    )
    return Accepted(row, warnings)


# --- fixture -------------------------------------------------------------------------------

FIXTURE_CONTEXT = AuditContext("system", "fixture", "fixture")


def load_fixture_leases(session: Session, data_dir: Path) -> int:
    """Create the fixture's leases through the service, once, while there are no obligations.

    Reads ``leases`` from ``<data_dir>/household.json``: each entry names its Salary
    (``income_stream``) and gives a ``name``, ``frequency``, ``payment``, ``pre_tax_portion``,
    ``post_tax_portion``, ``residual``, ``start_on`` and ``end_on``, and optional ``running_costs``,
    ``taxable_value`` and ``notes``, and ``status`` (``existing``, the default, or ``quote``). Run
    after the income streams load.
    """
    path = data_dir / household.FIXTURE_FILENAME
    if not path.is_file():
        return 0
    entries = json.loads(path.read_text(encoding="utf-8")).get("leases", [])
    if not entries or session.scalar(select(func.count()).select_from(Obligation)):
        return 0
    ids = {s.name: s.id for s in session.scalars(select(IncomeStream))}
    for e in entries:
        create_lease(
            session,
            FIXTURE_CONTEXT,
            LeaseInput(
                name=e["name"],
                income_stream_id=ids[e["income_stream"]],
                frequency=e["frequency"],
                payment=e["payment"],
                pre_tax_portion=e["pre_tax_portion"],
                post_tax_portion=e["post_tax_portion"],
                residual=e["residual"],
                start_on=date.fromisoformat(e["start_on"]),
                end_on=date.fromisoformat(e["end_on"]),
                running_costs=e.get("running_costs"),
                taxable_value=e.get("taxable_value"),
                notes=e.get("notes"),
            ),
            e.get("status", EXISTING),
        )
    return len(entries)
