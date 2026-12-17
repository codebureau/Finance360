"""The ``obligation`` Link kind (ADR-0026 section 3): a lease can have documents (the lessor's
schedule, a payslip showing the packaging) and so can a Lease quote (the lessor's quote). Accepting
a quote changes its status and nothing else, so a link made to a quote is still there on the Lease.

Built here, in the Capability that owns the records, and registered by ``main.py`` with the
Library's registry. The Library never imports projection. A lease is edited in place and deleted by
a service call, so its lineage is itself alone. The link is described by the lease's name and
opens the Salary's page, where the lease card sits.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from finance360.capabilities.library.registry import Described, LinkKind
from finance360.capabilities.projection import lease
from finance360.core.models.obligation import Obligation, ObligationLease

KEY = "obligation"
TITLE = "Lease"
CANDIDATE_LIMIT = 20


def _exists(session: Session, obligation_id: int) -> bool:
    return session.get(Obligation, obligation_id) is not None


def _lineage(_session: Session, obligation_id: int) -> Sequence[int]:
    return [obligation_id]


def _describe(session: Session, ids: Sequence[int]) -> dict[int, Described]:
    out: dict[int, Described] = {}
    for i in ids:
        row = session.get(Obligation, i)
        if row is None or row.lease is None:
            out[i] = Described(f"{TITLE} {i}", None, True)
        else:
            out[i] = Described(row.name, f"/income-streams/{row.lease.income_stream_id}", False)
    return out


def _candidates(session: Session, text: str) -> Sequence[tuple[int, str]]:
    statement = (
        select(Obligation)
        .join(ObligationLease, ObligationLease.obligation_id == Obligation.id)
        .where(Obligation.kind_key == lease.NOVATED_LEASE)
        .order_by(Obligation.name, Obligation.id)
    )
    if text.strip():
        statement = statement.where(Obligation.name.icontains(text.strip(), autoescape=True))
    return [
        (row.id, f"{row.name} (quote)" if row.status == "quote" else row.name)
        for row in session.scalars(statement.limit(CANDIDATE_LIMIT))
    ]


KIND = LinkKind(
    key=KEY,
    title=TITLE,
    exists=_exists,
    lineage=_lineage,
    describe=_describe,
    candidates=_candidates,
)
