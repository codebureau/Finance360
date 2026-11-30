"""The ``exposure_profile`` Link kind (ADR-0034 section 7).

Built here, in the Capability that owns the records, and registered by ``main.py`` with the
Library's registry. The Library never imports reference.

A factsheet is evidence for one **as-at profile**, not for the Instrument for ever, so the link
points at the saved profile record. A correction supersedes a profile (ADR-0030), so the lineage is
the whole chain of versions: a corrected profile keeps its documents, and a link is described by the
current profile in the chain.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from finance360.capabilities.library.registry import Described, LinkKind
from finance360.core.models.exposure import ExposureProfile
from finance360.core.models.instrument import Instrument

EXPOSURE_PROFILE_KEY = "exposure_profile"
EXPOSURE_PROFILE_TITLE = "Exposure profile"
CANDIDATE_LIMIT = 20


def _exists(session: Session, profile_id: int) -> bool:
    return session.get(ExposureProfile, profile_id) is not None


def _latest(session: Session, profile_id: int) -> ExposureProfile | None:
    row = session.get(ExposureProfile, profile_id)
    seen: set[int] = set()
    while row is not None and row.superseded_by_id is not None and row.id not in seen:
        seen.add(row.id)
        row = session.get(ExposureProfile, row.superseded_by_id) or row
    return row


def _lineage(session: Session, profile_id: int) -> Sequence[int]:
    """Every version of the profile: those it replaced and those that replaced it."""
    chain = [profile_id]
    seen = {profile_id}
    earlier = [profile_id]
    while earlier:  # walk back: rows whose replacement is already in the chain
        found = session.scalars(
            select(ExposureProfile.id).where(ExposureProfile.superseded_by_id.in_(earlier))
        ).all()
        earlier = [i for i in found if i not in seen]
        seen.update(earlier)
        chain.extend(earlier)
    row = session.get(ExposureProfile, profile_id)
    while row is not None and row.superseded_by_id is not None and row.superseded_by_id not in seen:
        seen.add(row.superseded_by_id)
        chain.append(row.superseded_by_id)
        row = session.get(ExposureProfile, row.superseded_by_id)
    return chain


def _label(session: Session, row: ExposureProfile) -> str:
    instrument = session.get(Instrument, row.instrument_id)
    name = instrument.name if instrument is not None else f"Instrument {row.instrument_id}"
    return f"{EXPOSURE_PROFILE_TITLE} of {name} as at {row.as_at}"


def _describe(session: Session, ids: Sequence[int]) -> dict[int, Described]:
    out: dict[int, Described] = {}
    for i in ids:
        row = _latest(session, i)
        if row is None:
            out[i] = Described(f"{EXPOSURE_PROFILE_TITLE} {i}", None, True)
        else:  # a profile is superseded, never removed
            out[i] = Described(_label(session, row), f"/instruments/{row.instrument_id}", False)
    return out


def _candidates(session: Session, text: str) -> Sequence[tuple[int, str]]:
    query = (
        select(ExposureProfile)
        .join(Instrument, Instrument.id == ExposureProfile.instrument_id)
        .where(ExposureProfile.superseded_at.is_(None))
        .order_by(ExposureProfile.as_at.desc(), ExposureProfile.id.desc())
        .limit(CANDIDATE_LIMIT)
    )
    if text.strip():
        query = query.where(Instrument.name.icontains(text.strip(), autoescape=True))
    return [(row.id, _label(session, row)) for row in session.scalars(query)]


EXPOSURE_PROFILE_KIND = LinkKind(
    key=EXPOSURE_PROFILE_KEY,
    title=EXPOSURE_PROFILE_TITLE,
    exists=_exists,
    lineage=_lineage,
    describe=_describe,
    candidates=_candidates,
)
