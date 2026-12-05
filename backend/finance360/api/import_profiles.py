"""``/api/import-profiles``: list, show, review, activate and retire Import profiles (ADR-0036
section 4). Thin: every rule is in ``capabilities.imports`` (``profile_store``, ``service``) and
``capabilities.library.service``.

Shipped profiles are listed read-only beside the saved ones (a saved profile is a Proposed profile
until the owner activates it). A profile is **proposed over MCP**, never from here, so there is no
route that saves one. Reviewing re-runs a saved profile over the Library file it was tested on, live
and never stored. Activating and retiring need the owner's Session: an Access token is refused (401)
like any other route here, and ``/mcp`` has no tool for either.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from finance360.api.deps import SessionDep
from finance360.api.household import ERRORS, ContextDep
from finance360.api.transactions import MoneyOut
from finance360.api.uploads import DataDirDep
from finance360.capabilities.ai import service as ai
from finance360.capabilities.imports import profile_registry, profile_report, profile_store, service
from finance360.capabilities.imports.profile import ImportProfile, ProfileError
from finance360.capabilities.imports.targets import get as get_target
from finance360.capabilities.library import service as library
from finance360.core.errors import FieldError, NotFoundError, ValidationError
from finance360.core.models.document_profile import DocumentProfile
from finance360.core.money import Money, format_amount

router = APIRouter(prefix="/api/import-profiles", tags=["import-profiles"])

FAILED_TO_LOAD = "failed_to_load"
SHIPPED = "shipped"


class ImportProfileKindTotalOut(BaseModel):
    kind: str
    rows: int
    total: MoneyOut = Field(description="The signed sum of the kind's rows, exact.")


class ImportProfileUnmappedTypeOut(BaseModel):
    shown: str = Field(
        description="The Type's wording, masked, or '<text, n chars>' when the Type column has "
        "more than 12 distinct values or any over 40 characters."
    )
    rows: int


class ImportProfileReportOut(BaseModel):
    """What a profile made of its file: counts, kinds and exact amounts. Never a text cell, except
    an unmapped Type's wording under the Type column rule."""

    header_found: bool
    missing_headers: list[str] = Field(
        description="The profile's wording the file's first row does not have exactly once."
    )
    read: int = Field(description="Rows read and mapped to a kind.")
    skipped: dict[str, int] = Field(description="Skipped rows by reason.")
    errored: dict[str, int] = Field(description="Errored rows by reason.")
    kinds: list[ImportProfileKindTotalOut]
    unmapped_types: list[ImportProfileUnmappedTypeOut]
    unmapped_rows: int
    coverage_from: date | None
    coverage_to: date | None
    dated_rows: int
    warnings: list[str]
    blocking: list[str] = Field(description="Why it cannot be activated; empty when it can.")
    explanation: str
    acceptable: bool
    not_a_balance: str | None = Field(
        description="Said when the target's Transactions never derive a balance."
    )


class ImportProfileSnapshotOut(BaseModel):
    """What a test left behind: counts only, never an amount, a date or any text from the file."""

    header_found: bool
    read: int
    skipped: dict[str, int]
    errored: dict[str, int]
    kinds: dict[str, int]
    unmapped_rows: int
    dated_rows: int
    warnings: list[str]


class ImportProfileColumnOut(BaseModel):
    field: str = Field(description="The target's field: date, type, amount, debit, credit...")
    header: str


class ImportProfileTypeMapOut(BaseModel):
    wording: str = Field(description="As the profile holds it: trimmed and case-folded.")
    kind: str


class ImportProfileSummaryOut(BaseModel):
    id: int | None = Field(description="The saved row's id; null for a shipped profile.")
    key: str
    version: int
    title: str
    target: str
    target_title: str
    source: str = Field(description="'shipped', 'pasted', 'mcp' or 'ai'.")
    status: str = Field(
        description="'shipped', 'proposed', 'active', 'retired' or 'failed_to_load'."
    )
    overrides_shipped: bool = Field(
        description="An active saved profile that replaces the shipped one with its key."
    )
    overridden: bool = Field(description="A shipped profile an active saved one replaces.")
    failure: str | None = Field(description="Why a saved profile failed to load.")
    created_at: datetime | None


class ImportProfileFileOut(BaseModel):
    id: int
    file_name: str


class ImportProfileDetailOut(ImportProfileSummaryOut):
    recognise: list[str]
    currency: str
    columns: list[ImportProfileColumnOut]
    types: list[ImportProfileTypeMapOut]
    skip_types: list[str]
    skip_rules: list[str] = Field(description="'blank', 'undated' and 'zero_amount' when set.")
    profile_json: str = Field(description="The profile as JSON, for reading.")
    test_snapshot: ImportProfileSnapshotOut | None
    test_file: ImportProfileFileOut | None = Field(
        description="The Library file it was tested on, if it is still there."
    )
    proposed_by: str | None
    activated_at: datetime | None
    ended_at: datetime | None
    ended_reason: str | None


class ImportProfileReviewOut(BaseModel):
    profile: ImportProfileSummaryOut
    report: ImportProfileReportOut = Field(description="Live; never stored.")
    also_claimed_by: list[str] = Field(
        description="Other active profiles that also recognise this file."
    )


class ImportProfileActivatedOut(BaseModel):
    profile: ImportProfileDetailOut
    also_claimed_by: list[str]


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None else None


def _target_title(key: str) -> str:
    target = get_target(key)
    return target.title if target is not None else key


def _money(money: Money) -> MoneyOut:
    return MoneyOut(
        amount=format_amount(money), amount_minor=money.amount_minor, currency=money.currency
    )


def report_out(tested: service.TestedProfile) -> ImportProfileReportOut:
    report = tested.report
    return ImportProfileReportOut(
        header_found=report.header_found,
        missing_headers=list(report.missing_headers),
        read=report.read,
        skipped=report.skipped,
        errored=report.errored,
        kinds=[
            ImportProfileKindTotalOut(kind=k.kind, rows=k.rows, total=_money(k.total))
            for k in report.kinds
        ],
        unmapped_types=[
            ImportProfileUnmappedTypeOut(shown=u.shown, rows=u.rows) for u in report.unmapped_types
        ],
        unmapped_rows=report.unmapped_rows,
        coverage_from=report.coverage[0] if report.coverage else None,
        coverage_to=report.coverage[1] if report.coverage else None,
        dated_rows=report.dated_rows,
        warnings=list(report.warnings),
        blocking=list(report.blocking),
        explanation=profile_report.explanation(report),
        acceptable=report.acceptable,
        not_a_balance=tested.not_a_balance,
    )


def _facts(profile: ImportProfile) -> dict[str, Any]:
    return {
        "key": profile.key,
        "version": profile.version,
        "title": profile.title,
        "target": profile.target,
        "target_title": _target_title(profile.target),
    }


def _shipped_summary(profile: ImportProfile) -> ImportProfileSummaryOut:
    return ImportProfileSummaryOut(
        id=None,
        source=SHIPPED,
        status=SHIPPED,
        overrides_shipped=False,
        overridden=profile_registry.saved_profile(profile.key) is not None,
        failure=None,
        created_at=None,
        **_facts(profile),
    )


def _row_profile(row: DocumentProfile) -> tuple[ImportProfile | None, str | None]:
    """The row's profile and, when it cannot be loaded, why."""
    try:
        return profile_store.profile_of(row), None
    except Exception as problem:  # noqa: BLE001 - a stored row may be anything; show, never raise
        return None, profile_store.reason_of(problem)


def _row_summary(row: DocumentProfile) -> ImportProfileSummaryOut:
    profile, why = _row_profile(row)
    status = profile_store.status_of(row)
    failure = profile_registry.failed().get(row.id, (None, None))[1]
    if status == "active" and (failure is not None or profile is None):
        status, failure = FAILED_TO_LOAD, failure or why
    facts: dict[str, Any] = (
        _facts(profile)
        if profile is not None
        else {
            "key": row.key,
            "version": row.version,
            "title": row.key,
            "target": row.target,
            "target_title": _target_title(row.target),
        }
    )
    return ImportProfileSummaryOut(
        id=row.id,
        source=row.source,
        status=status,
        overrides_shipped=status == "active"
        and profile_registry.shipped_profile(row.key) is not None,
        overridden=False,
        failure=failure,
        created_at=_utc(row.created_at),
        **facts,
    )


def _definition(profile: ImportProfile | None) -> dict[str, Any]:
    if profile is None:
        return {
            "recognise": [],
            "currency": "",
            "columns": [],
            "types": [],
            "skip_types": [],
            "skip_rules": [],
        }
    amount = profile.amount
    columns = [
        ImportProfileColumnOut(field="date", header=profile.date.header),
        ImportProfileColumnOut(field="type", header=profile.type_header),
    ]
    if amount.signed is not None:
        columns.append(ImportProfileColumnOut(field="amount", header=amount.signed))
    else:
        columns.append(ImportProfileColumnOut(field="debit", header=amount.debit or ""))
        columns.append(ImportProfileColumnOut(field="credit", header=amount.credit or ""))
    if profile.description_header is not None:
        columns.append(
            ImportProfileColumnOut(field="description", header=profile.description_header)
        )
    rules = [
        name
        for name, on in (
            ("blank", profile.skip.blank),
            ("undated", profile.skip.undated),
            ("zero_amount", profile.skip.zero_amount),
        )
        if on
    ]
    return {
        "recognise": list(profile.recognise),
        "currency": profile.currency,
        "columns": columns,
        "types": [ImportProfileTypeMapOut(wording=w, kind=k) for w, k in profile.types],
        "skip_types": sorted(profile.skip.types),
        "skip_rules": rules,
    }


def _shipped_detail(profile: ImportProfile) -> ImportProfileDetailOut:
    return ImportProfileDetailOut(
        **_shipped_summary(profile).model_dump(),
        **_definition(profile),
        profile_json=json.dumps(profile.raw, indent=2),
        test_snapshot=None,
        test_file=None,
        proposed_by=None,
        activated_at=None,
        ended_at=None,
        ended_reason=None,
    )


def _row_detail(session: Session, row: DocumentProfile) -> ImportProfileDetailOut:
    profile, _ = _row_profile(row)
    document_id = library.document_id_by_sha256(session, row.test_document_sha256)
    document = library.get_document(session, document_id) if document_id is not None else None
    return ImportProfileDetailOut(
        **_row_summary(row).model_dump(),
        **_definition(profile),
        profile_json=json.dumps(row.profile_json, indent=2),
        test_snapshot=ImportProfileSnapshotOut(**row.test_snapshot),
        test_file=ImportProfileFileOut(id=document.id, file_name=document.file_name)
        if document
        else None,
        proposed_by=row.proposed_by,
        activated_at=_utc(row.activated_at),
        ended_at=_utc(row.ended_at),
        ended_reason=row.ended_reason,
    )


def _review(
    session: Session, data_dir: Any, row: DocumentProfile
) -> tuple[service.TestedProfile, ImportProfile]:
    """Re-run a saved profile over its test file, live. Raises ``ValidationError`` when the row no
    longer validates or its file is no longer in the Library (or is not a CSV any more)."""
    try:
        profile = profile_store.profile_of(row)
    except ProfileError as problem:
        raise ValidationError([FieldError("profile", str(problem))]) from None
    document_id = library.document_id_by_sha256(session, row.test_document_sha256)
    if document_id is None:
        raise ValidationError(
            [FieldError("document", "The file it was tested on is not in the Library.")]
        )
    _, content = library.csv_file(session, data_dir, document_id)
    masker = ai.masker_from(ai.load_vocabulary(session))
    return service.read_profile(profile, row.profile_json, content, masker), profile


@router.get(
    "",
    response_model=list[ImportProfileSummaryOut],
    operation_id="listImportProfiles",
    responses=ERRORS,  # type: ignore[arg-type]
)
def list_profiles(session: SessionDep) -> list[ImportProfileSummaryOut]:
    """Every profile: the shipped ones, then the saved ones, the newest first."""
    return [
        *(_shipped_summary(p) for p in profile_registry.shipped()),
        *(_row_summary(r) for r in profile_store.list_rows(session)),
    ]


@router.get(
    "/shipped/{key}",
    response_model=ImportProfileDetailOut,
    operation_id="getShippedImportProfile",
    responses=ERRORS,  # type: ignore[arg-type]
)
def get_shipped(key: str) -> ImportProfileDetailOut:
    profile = profile_registry.shipped_profile(key)
    if profile is None:
        raise NotFoundError(f"No shipped Import profile '{key}'.")
    return _shipped_detail(profile)


@router.get(
    "/{profile_id}",
    response_model=ImportProfileDetailOut,
    operation_id="getImportProfile",
    responses=ERRORS,  # type: ignore[arg-type]
)
def get_profile(profile_id: int, session: SessionDep) -> ImportProfileDetailOut:
    return _row_detail(session, profile_store.get(session, profile_id))


@router.get(
    "/{profile_id}/review",
    response_model=ImportProfileReviewOut,
    operation_id="reviewImportProfile",
    responses=ERRORS,  # type: ignore[arg-type]
)
def review(profile_id: int, session: SessionDep, data_dir: DataDirDep) -> ImportProfileReviewOut:
    """The saved profile re-run, live, over the Library file it was tested on. Nothing is stored."""
    row = profile_store.get(session, profile_id)
    tested, _ = _review(session, data_dir, row)
    return ImportProfileReviewOut(
        profile=_row_summary(row),
        report=report_out(tested),
        also_claimed_by=list(tested.also_claimed_by),
    )


@router.post(
    "/{profile_id}/activate",
    response_model=ImportProfileActivatedOut,
    operation_id="activateImportProfile",
    responses=ERRORS,  # type: ignore[arg-type]
)
def activate(
    profile_id: int, session: SessionDep, ctx: ContextDep, data_dir: DataDirDep
) -> ImportProfileActivatedOut:
    """Switch a Proposed profile on, after re-testing it on its file (refused unless it still
    reads it). Another profile recognising the file is a warning, not a refusal."""
    row = profile_store.get(session, profile_id)
    if profile_store.status_of(row) != "proposed":
        raise ValidationError([FieldError("status", "Only a proposed profile can be activated.")])
    tested, _ = _review(session, data_dir, row)
    if not tested.acceptable:
        raise ValidationError(
            [
                FieldError(
                    "profile",
                    "This profile no longer reads its test file, so it was not activated.",
                )
            ]
        )
    profile_store.activate(session, ctx, row)
    return ImportProfileActivatedOut(
        profile=_row_detail(session, row), also_claimed_by=list(tested.also_claimed_by)
    )


@router.post(
    "/{profile_id}/retire",
    response_model=ImportProfileDetailOut,
    operation_id="retireImportProfile",
    responses=ERRORS,  # type: ignore[arg-type]
)
def retire(profile_id: int, session: SessionDep, ctx: ContextDep) -> ImportProfileDetailOut:
    """Retire a proposed or active profile. An active one stops reading at once, and the shipped
    profile with its key, if any, reads again."""
    row = profile_store.get(session, profile_id)
    profile_store.retire(session, ctx, row)
    return _row_detail(session, row)
