"""Reviewing and activating saved Document profiles, and the start-up load of the synthetic
household's (ADR-0027 section 5).

Split from ``library.profiles`` (issue #146) so that the MCP server, which may read, test and
propose (``library.profiles``) but never activate, cannot import an activation function: the
import-linter contract exempts ``library.profiles`` alone. Activation needs the owner's Session
(the activate route under ``/api/document-profiles``).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finance360.capabilities.documents import store
from finance360.capabilities.documents.profile import ProfileError
from finance360.capabilities.library.profiles import (
    ProfileTest,
    document_by_sha256,
    propose_profile,
    read_for_test,
)
from finance360.capabilities.library.service import FIXTURE_CONTEXT, FIXTURE_FILENAME, add_document
from finance360.core.audit import AuditContext
from finance360.core.errors import FieldError, ValidationError
from finance360.core.models.document_profile import DocumentProfile

log = logging.getLogger(__name__)


def review_profile(session: Session, data_dir: Path, row: DocumentProfile) -> ProfileTest:
    """Re-run a saved profile over its test document, live. Raises ``ValidationError`` when the
    row no longer validates or its test document is no longer in the Library."""
    try:
        profile = store.profile_of(row)
    except ProfileError as problem:
        raise ValidationError([FieldError("profile", str(problem))]) from None
    document = document_by_sha256(session, row.test_document_sha256)
    if document is None:
        raise ValidationError(
            [FieldError("document", "The document it was tested on is not in the Library.")]
        )
    return read_for_test(session, data_dir, profile, row.profile_json, document)


def activate_profile(
    session: Session, context: AuditContext, data_dir: Path, profile_id: int
) -> ProfileTest:
    """Activate a Proposed profile, only if it still reads its test document (``ok``, or
    ``warnings`` with every required figure found). Another profile claiming the document is
    returned as a warning, not a refusal (the first claiming key reads)."""
    row = store.get(session, profile_id)
    if store.status_of(row) != "proposed":
        raise ValidationError([FieldError("status", "Only a proposed profile can be activated.")])
    tested = review_profile(session, data_dir, row)
    if not tested.acceptable:
        raise ValidationError(
            [
                FieldError(
                    "profile",
                    "This profile no longer reads its test document, so it was not activated.",
                )
            ]
        )
    store.activate(session, context, row)
    return tested


def load_fixture_document_profiles(session: Session, data_dir: Path) -> int:
    """Save the synthetic household's Proposed profiles, once, while none is saved.

    Each entry gives a profile file and the Library document to test it on (added to the Library
    if it is not there, like an upload). It goes through ``propose_profile``, so it is validated and
    tested exactly as a pasted one is; an entry that does not pass is logged and skipped."""
    path = data_dir / FIXTURE_FILENAME
    if not path.is_file():
        return 0
    entries = json.loads(path.read_text(encoding="utf-8")).get("document_profiles", [])
    if not entries or session.scalar(
        select(func.count()).select_from(DocumentProfile).where(DocumentProfile.kind == store.KIND)
    ):
        return 0
    done = 0
    for e in entries:
        profile_file, test_file = data_dir / e["file"], data_dir / e["test_document"]
        if not (profile_file.is_file() and test_file.is_file()):
            continue
        added = add_document(
            session,
            FIXTURE_CONTEXT,
            data_dir,
            file_name=test_file.name,
            media_type=e["media_type"],
            content=test_file.read_bytes(),
        )
        try:
            propose_profile(
                session,
                FIXTURE_CONTEXT,
                data_dir,
                profile_file.read_text(encoding="utf-8"),
                added.document.id,
            )
        except ValidationError as problem:
            log.warning("Fixture Document profile %r was not saved: %s", e["file"], problem)
            continue
        done += 1
    return done
