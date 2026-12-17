"""The ``income_stream`` Link kind (ADR-0026 section 3): a Salary can have documents (a payslip it
was read from).

Built here, in the Capability that owns the records, and registered by ``main.py`` with the
Library's registry. The Library never imports projection. A Salary is edited in place and deleted
by a service call, so its lineage is itself alone; a deleted Salary shows as removed, its link kept.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from finance360.capabilities.library.registry import Described, LinkKind
from finance360.core.models.income_stream import IncomeStream

KEY = "income_stream"
TITLE = "Salary"
CANDIDATE_LIMIT = 20


def _exists(session: Session, stream_id: int) -> bool:
    return session.get(IncomeStream, stream_id) is not None


def _lineage(_session: Session, stream_id: int) -> Sequence[int]:
    return [stream_id]


def _describe(session: Session, ids: Sequence[int]) -> dict[int, Described]:
    found = {
        s.id: s.name
        for s in session.scalars(select(IncomeStream).where(IncomeStream.id.in_(list(ids))))
    }
    return {
        i: Described(found[i], f"/income-streams/{i}", False)
        if i in found
        else Described(f"{TITLE} {i}", None, True)
        for i in ids
    }


def _candidates(session: Session, text: str) -> Sequence[tuple[int, str]]:
    statement = select(IncomeStream).order_by(IncomeStream.name, IncomeStream.id)
    if text.strip():
        statement = statement.where(IncomeStream.name.icontains(text.strip(), autoescape=True))
    return [(s.id, s.name) for s in session.scalars(statement.limit(CANDIDATE_LIMIT))]


KIND = LinkKind(
    key=KEY,
    title=TITLE,
    exists=_exists,
    lineage=_lineage,
    describe=_describe,
    candidates=_candidates,
)
