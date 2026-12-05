"""Saved Import profiles: the store, activation and start-up load (ADR-0036 section 4).

The counterpart of ``capabilities.documents.store`` for ``document_profile`` rows of kind
``import``: the same append-only table, the same states and the same rules (ADR-0027 section 5).

- ``propose`` validates and stores a **Proposed profile**; it is inactive and reads nothing.
- ``activate`` (owner only; the caller has already re-tested it on its file) ends the key's
  previously active row and activates this one. ``retire`` ends a proposed or active row. The
  registry follows only after the transaction commits, so it never shows a change the database lost.
- ``load_active`` runs at start-up: it registers every active row over the shipped profiles. A row
  that fails to validate is **skipped, logged by key and reason only, and recorded for Settings as
  "failed to load"**. Nothing about a saved row can stop the app starting.

A profile holds no values and no personal text: the real-data guard is ``profile.load_profile``,
which runs on save (``parse_profile``) and again on every load (``profile_of``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from finance360.capabilities.imports import profile_registry, targets
from finance360.capabilities.imports.profile import ImportProfile, ProfileError, load_profile
from finance360.capabilities.imports.profile_report import (
    ProfileReport,
    explanation,
    snapshot_of,
)
from finance360.core import audit
from finance360.core.audit import AuditContext
from finance360.core.errors import FieldError, NotFoundError, ValidationError
from finance360.core.models.document_profile import ACTIVE, PROPOSED, RETIRED, DocumentProfile

#: Only ``import`` rows are Import profiles; ``document`` rows (ADR-0024) share the table.
KIND = "import"

log = logging.getLogger(__name__)

#: The most JSON text a profile may be. Far above any real profile; keeps a proposal bounded.
MAX_JSON = 100_000
REPLACED, RETIRED_BY_OWNER = "replaced", "retired"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # naive UTC, as every timestamp here


def status_of(row: DocumentProfile) -> str:
    """``proposed``, ``active`` or ``retired``, derived from the set-once timestamps."""
    if row.ended_at is not None:
        return RETIRED
    return ACTIVE if row.activated_at is not None else PROPOSED


# --- validation ------------------------------------------------------------------------------


def parse_profile(text: str) -> tuple[ImportProfile, dict[str, Any]]:
    """The draft JSON text as a validated profile (schema, target, the no-digit-run guard) and its
    parsed JSON. Raises ``ValidationError`` on field ``profile``; the message names a key or a
    path, never anything the text said."""
    if len(text) > MAX_JSON:
        raise ValidationError([FieldError("profile", "The profile is too long.")])
    try:
        raw = json.loads(text)
    except ValueError:
        raise ValidationError([FieldError("profile", "The profile is not valid JSON.")]) from None
    try:
        profile = load_profile(raw)
    except ProfileError as problem:
        raise ValidationError([FieldError("profile", str(problem))]) from None
    return profile, raw


def profile_of(row: DocumentProfile) -> ImportProfile:
    """The row's profile, validated again (it may predate a change to the schema or its target).
    Raises ``ProfileError``."""
    profile = load_profile(row.profile_json)
    if (profile.key, profile.version, profile.target) != (row.key, row.version, row.target):
        raise ProfileError("The saved profile does not match its own key, version and target.")
    return profile


def reason_of(problem: Exception) -> str:
    """Why a row failed, safe to show: a profile error's own message names keys and paths only;
    anything else is reduced to its type, since its text could echo stored content."""
    if isinstance(problem, ProfileError):
        return str(problem)
    return f"The saved profile could not be read ({type(problem).__name__})."


# --- reading rows ----------------------------------------------------------------------------


def get(session: Session, profile_id: int) -> DocumentProfile:
    row = session.get(DocumentProfile, profile_id)
    if row is None or row.kind != KIND:
        raise NotFoundError(f"Import profile {profile_id} is not saved.")
    return row


def list_rows(session: Session) -> list[DocumentProfile]:
    """Every saved row, the newest first."""
    return list(
        session.scalars(
            select(DocumentProfile)
            .where(DocumentProfile.kind == KIND)
            .order_by(DocumentProfile.created_at.desc(), DocumentProfile.id.desc())
        )
    )


def active_row(session: Session, key: str) -> DocumentProfile | None:
    return session.scalars(
        select(DocumentProfile).where(
            DocumentProfile.kind == KIND,
            DocumentProfile.key == key,
            DocumentProfile.activated_at.is_not(None),
            DocumentProfile.ended_at.is_(None),
        )
    ).one_or_none()


def target_of(session: Session, key: str, version: int) -> targets.ImportTarget | None:
    """The Import target the profile ``key`` at ``version`` reads into, however it has since been
    replaced or retired: the saved row (rows are append-only, so it never changes) or else the
    shipped profile of that key and version. ``None`` when neither is known.

    This is how an old Import keeps its answer to "is this a balance source?" once a saved
    profile can replace or retire the one it was read with (ADR-0036 section 3)."""
    saved = session.scalars(
        select(DocumentProfile.target).where(
            DocumentProfile.kind == KIND,
            DocumentProfile.key == key,
            DocumentProfile.version == version,
        )
    ).first()
    if saved is not None:
        return targets.get(saved)
    shipped = profile_registry.shipped_profile(key)
    if shipped is not None and shipped.version == version:
        return targets.get(shipped.target)
    return None


# --- writes ----------------------------------------------------------------------------------


def _summary(row: DocumentProfile) -> dict[str, Any]:
    return {
        "key": row.key,
        "version": row.version,
        "target": row.target,
        "source": row.source,
        "status": status_of(row),
    }


def propose(
    session: Session,
    context: AuditContext,
    *,
    profile: ImportProfile,
    raw: dict[str, Any],
    source: str,
    document_id: int,
    document_sha256: str,
    report: ProfileReport,
    token_id: int | None = None,
) -> DocumentProfile:
    """Save a validated profile as a **Proposed profile**: inactive, with its test snapshot.

    Refused unless the report is acceptable (ADR-0036 section 6), or when this key and version
    are already saved (a revision is a new version). Audited."""
    if not report.acceptable:
        raise ValidationError(
            [
                FieldError(
                    "profile",
                    f"The profile did not read the file ({explanation(report)}), so it was not "
                    "saved.",
                )
            ]
        )
    if session.scalars(
        select(DocumentProfile.id).where(
            DocumentProfile.kind == KIND,
            DocumentProfile.key == profile.key,
            DocumentProfile.version == profile.version,
        )
    ).first():
        raise ValidationError(
            [
                FieldError(
                    "profile",
                    f"Version {profile.version} of '{profile.key}' is already saved; "
                    "raise the version number.",
                )
            ]
        )
    row = DocumentProfile(
        kind=KIND,
        key=profile.key,
        version=profile.version,
        target=profile.target,
        profile_json=raw,
        source=source,
        proposed_by=context.actor_ref,
        proposed_token_id=token_id,
        created_at=_now(),
        test_document_id=document_id,
        test_document_sha256=document_sha256,
        test_snapshot=snapshot_of(report),
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        context,
        entity_type="document_profile",
        entity_id=row.id,
        action="create",
        summary=f"Proposed Import profile {row.key} v{row.version} ({source})",
        after=_summary(row),
    )
    return row


def _after_commit(session: Session, change: Callable[[], None]) -> None:
    """Run ``change`` (a registry update) once this transaction has committed."""

    def run(_session: Session) -> None:
        change()

    event.listen(session, "after_commit", run, once=True)


def activate(session: Session, context: AuditContext, row: DocumentProfile) -> ImportProfile:
    """Switch a Proposed profile on. The caller has re-tested it. Ends the key's previously
    active saved row (``replaced``), then activates this one; the registry follows the commit.
    Raises ``ValidationError`` when it is not proposed or no longer validates."""
    if status_of(row) != PROPOSED:
        raise ValidationError([FieldError("status", "Only a proposed profile can be activated.")])
    try:
        profile = profile_of(row)
    except ProfileError as problem:
        raise ValidationError([FieldError("profile", str(problem))]) from None
    now, who = _now(), context.actor_ref
    previous = active_row(session, row.key)
    if previous is not None:
        before = _summary(previous)
        previous.ended_at, previous.ended_by, previous.ended_reason = now, who, REPLACED
        session.flush()
        audit.record(
            session,
            context,
            entity_type="document_profile",
            entity_id=previous.id,
            action="supersede",
            summary=f"Replaced Import profile {previous.key} v{previous.version} "
            f"with v{row.version}",
            before=before,
            after=_summary(previous),
        )
    before = _summary(row)
    row.activated_at, row.activated_by = now, who
    session.flush()
    audit.record(
        session,
        context,
        entity_type="document_profile",
        entity_id=row.id,
        action="update",
        summary=f"Activated Import profile {row.key} v{row.version}",
        before=before,
        after=_summary(row),
    )
    row_id = row.id

    def register() -> None:
        profile_registry.register_saved(profile)
        profile_registry.clear_failed(row_id)

    _after_commit(session, register)
    return profile


def retire(session: Session, context: AuditContext, row: DocumentProfile) -> None:
    """End a proposed or active profile. Retiring an active one unregisters it from the running
    process (and the shipped profile of that key, if there is one, reads again)."""
    state = status_of(row)
    if state == RETIRED:
        raise ValidationError([FieldError("status", "This profile is already retired.")])
    before = _summary(row)
    row.ended_at, row.ended_by, row.ended_reason = _now(), context.actor_ref, RETIRED_BY_OWNER
    session.flush()
    audit.record(
        session,
        context,
        entity_type="document_profile",
        entity_id=row.id,
        action="close",
        summary=f"Retired Import profile {row.key} v{row.version}",
        before=before,
        after=_summary(row),
    )
    if state == ACTIVE:
        key, row_id = row.key, row.id

        def unregister() -> None:
            profile_registry.unregister_saved(key)
            profile_registry.clear_failed(row_id)

        _after_commit(session, unregister)


# --- start-up --------------------------------------------------------------------------------


@dataclass(frozen=True)
class LoadReport:
    loaded: tuple[tuple[int, str], ...]  # (row id, key)
    failed: tuple[tuple[int, str, str], ...]  # (row id, key, reason)


def load_active(session: Session) -> LoadReport:
    """Register every active saved Import profile over the shipped ones; skip and record any that
    fail. **Never raises for a row**: a corrupt or invalid profile, or a target that no longer
    exists, is logged by id, key and reason only and shown in Settings as failed to load; every
    other profile still loads and the app still starts."""
    profile_registry.clear_saved()
    loaded: list[tuple[int, str]] = []
    failed: list[tuple[int, str, str]] = []
    # Plain columns only: a row is then identified even if its JSON cannot be decoded below.
    heads = session.execute(
        select(DocumentProfile.id, DocumentProfile.key)
        .where(
            DocumentProfile.kind == KIND,
            DocumentProfile.activated_at.is_not(None),
            DocumentProfile.ended_at.is_(None),
        )
        .order_by(DocumentProfile.key, DocumentProfile.id)
    ).all()
    for row_id, key in heads:
        try:
            row = session.get(DocumentProfile, row_id)
            if row is None:  # cannot happen: the rows are append-only
                continue
            profile_registry.register_saved(profile_of(row))
            loaded.append((row_id, key))
        except Exception as problem:  # noqa: BLE001 - contain anything a stored row can do
            reason = reason_of(problem)
            profile_registry.mark_failed(row_id, key, reason)
            failed.append((row_id, key, reason))
            log.warning("Import profile %r (row %d) failed to load: %s", key, row_id, reason)
    return LoadReport(tuple(loaded), tuple(failed))
