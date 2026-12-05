"""Saved Import profiles against a real migrated temporary SQLite (integration, ADR-0036 section 4,
issue #154): propose, activate, replace, retire, the start-up load, a row that fails to load, and
that an old Import's "is this a balance source?" never changes when a saved profile replaces or
retires the one it was read with. Every file, name and number is invented."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.imports import (
    profile_registry,
    profile_store,
    service,
    targets,
)
from finance360.capabilities.library import service as library
from finance360.core.audit import AuditContext
from finance360.core.errors import ValidationError
from finance360.core.masking import Masker
from finance360.core.models.account import Account
from finance360.core.models.audit import AuditEvent
from finance360.core.models.document_profile import DocumentProfile
from finance360.core.models.imports import Import
from finance360.core.models.library import LibraryDocument
from finance360.plugins.importers.column_file import SHIPPED_PROFILES

CTX = AuditContext("owner", "owner", "api")
AGENT = AuditContext("agent", "token:7", "mcp")
REPO = Path(__file__).resolve().parents[2]
LAYOUT_A = (
    REPO / "fixtures/sample_household/imports/sample-super-export-layout-a.csv"
).read_bytes()
SHIPPED = next(p for p in SHIPPED_PROFILES if p.key == "example_super_transactions")
SUPER = "Sample Super Fund"


@pytest.fixture(autouse=True)
def _clean_saved_registry() -> Iterator[None]:
    profile_registry.clear_saved()
    yield
    profile_registry.clear_saved()


def draft(**changes: Any) -> str:
    return json.dumps({**SHIPPED.raw, "key": "saved_super_export", **changes})


def add_csv(s: Session, tmp: Path, content: bytes = LAYOUT_A) -> Any:
    return library.add_document(
        s, CTX, tmp, file_name="export.csv", media_type="text/csv", content=content
    ).document


def propose(s: Session, tmp: Path, text: str, content: bytes = LAYOUT_A) -> DocumentProfile:
    doc = add_csv(s, tmp, content)
    row, _ = service.propose_profile(
        s,
        AGENT,
        text,
        content,
        document_id=doc.id,
        document_sha256=doc.sha256,
        masker=Masker(),
        token_id=7,
    )
    return row


def rows(s: Session, key: str = "saved_super_export") -> list[DocumentProfile]:
    return list(s.scalars(select(DocumentProfile).where(DocumentProfile.key == key)))


def test_the_fixture_library_holds_the_csv_and_its_draft_profile_reads_it(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    """What the review slot has: the fixture's Library CSV and the draft proposed over MCP."""
    shutil.copytree(REPO / "fixtures/sample_household", tmp_path / "fx", dirs_exist_ok=True)
    data = tmp_path / "fx"
    with sample_factory.begin() as s:
        assert library.load_fixture_documents(s, data) == 2
        csv = s.scalars(
            select(LibraryDocument).where(LibraryDocument.media_type == "text/csv")
        ).one()
        _, content = library.document_file(s, data, csv.id)
        text = (data / "documents/sample_super_export_layout_c_draft_profile.json").read_text(
            "utf-8"
        )
        row, tested = service.propose_profile(
            s, AGENT, text, content, document_id=csv.id, document_sha256=csv.sha256, masker=Masker()
        )
        assert (row.key, tested.report.read, tested.acceptable) == (
            "sample_super_export_c",
            12,
            True,
        )


# --- propose -----------------------------------------------------------------------------------


def test_a_proposed_profile_is_inactive_audited_and_its_snapshot_holds_no_value(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with sample_factory.begin() as s:
        row = propose(s, tmp_path, draft())
        assert profile_store.status_of(row) == "proposed"
        assert (row.kind, row.source, row.proposed_token_id, row.proposed_by) == (
            "import",
            "mcp",
            7,
            "token:7",
        )
        snapshot = json.dumps(row.test_snapshot)
        for value in ("1650", "2000", "Sample", "Employer", "2026"):
            assert value not in snapshot
        assert row.test_snapshot["read"] == 8
        events = s.scalars(select(AuditEvent).where(AuditEvent.entity_type == "document_profile"))
        assert [(e.action, e.entity_id) for e in events] == [("create", row.id)]
    assert profile_registry.get("saved_super_export") is None  # reads nothing until activated


def test_a_draft_that_does_not_read_the_file_saves_nothing_and_says_why(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with sample_factory.begin() as s:
        unmapped = json.loads(draft())
        del unmapped["types"]["Employer contribution"]
        with pytest.raises(ValidationError) as refused:
            propose(s, tmp_path, json.dumps(unmapped))
        assert "not mapped" in str(refused.value) and "Employer" not in str(refused.value)
        with pytest.raises(ValidationError, match="not valid JSON"):
            propose(s, tmp_path, "{nope")
        digits = json.loads(draft())
        digits["types"]["Account 1234567"] = "fee"
        with pytest.raises(ValidationError, match="run of six or more digits"):
            propose(s, tmp_path, json.dumps(digits))
        assert rows(s) == []


def test_a_key_and_version_already_saved_is_refused_and_a_new_version_is_not(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with sample_factory.begin() as s:
        propose(s, tmp_path, draft())
        with pytest.raises(ValidationError, match="already saved"):
            propose(s, tmp_path, draft())
        propose(s, tmp_path, draft(version=2))
        assert sorted(r.version for r in rows(s)) == [1, 2]


# --- activate, replace, retire -----------------------------------------------------------------


def test_activating_replaces_the_active_version_and_the_registry_follows_the_commit(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with sample_factory.begin() as s:
        first, second = propose(s, tmp_path, draft()), propose(s, tmp_path, draft(version=2))
        profile_store.activate(s, CTX, first)
        assert profile_registry.get("saved_super_export") is None  # not until the commit
    assert (profile_registry.get("saved_super_export") or SHIPPED).version == 1
    with sample_factory.begin() as s:
        profile_store.activate(s, CTX, profile_store.get(s, second.id))
    assert (profile_registry.get("saved_super_export") or SHIPPED).version == 2
    with sample_factory() as s:
        states = {r.version: profile_store.status_of(r) for r in rows(s)}
        assert states == {1: "retired", 2: "active"}
        assert profile_store.get(s, first.id).ended_reason == "replaced"
        with pytest.raises(ValidationError, match="Only a proposed"):
            profile_store.activate(s, CTX, profile_store.get(s, second.id))


def test_a_saved_profile_with_the_key_of_a_shipped_one_replaces_it_until_retired(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    profile_registry.register(SHIPPED)
    try:
        with sample_factory.begin() as s:
            row = propose(s, tmp_path, draft(key=SHIPPED.key, version=2))
            profile_store.activate(s, CTX, row)
            row_id = row.id
        assert profile_registry.get(SHIPPED.key).version == 2  # type: ignore[union-attr]
        with sample_factory.begin() as s:
            profile_store.retire(s, CTX, profile_store.get(s, row_id))
        assert profile_registry.get(SHIPPED.key) is SHIPPED
        with sample_factory() as s:
            audits = s.scalars(select(AuditEvent.action).order_by(AuditEvent.id))
            assert list(audits)[-2:] == ["update", "close"]
            with pytest.raises(ValidationError, match="already retired"):
                profile_store.retire(s, CTX, profile_store.get(s, row_id))
    finally:
        profile_registry.unregister(SHIPPED.key)


def test_retiring_a_proposed_profile_never_activates_it(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with sample_factory.begin() as s:
        row = propose(s, tmp_path, draft())
        profile_store.retire(s, CTX, row)
        with pytest.raises(ValidationError, match="Only a proposed"):
            profile_store.activate(s, CTX, row)
    assert profile_registry.get("saved_super_export") is None


# --- the start-up load -------------------------------------------------------------------------


def test_load_active_registers_active_rows_and_a_row_that_fails_is_recorded_not_used(
    sample_factory: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with sample_factory.begin() as s:
        good = propose(s, tmp_path, draft(key="saved_good"))
        bad = propose(s, tmp_path, draft(key="saved_bad"))
        profile_store.activate(s, CTX, good)
        profile_store.activate(s, CTX, bad)
        ids = (good.id, bad.id)
    profile_registry.clear_saved()
    # the target a saved profile names no longer exists: its row cannot be validated on load
    monkeypatch.setattr(targets, "get", lambda key: None)
    with sample_factory.begin() as s:
        report = profile_store.load_active(s)
    assert report.loaded == () and len(report.failed) == 2
    assert all("unknown target" in why for _, _, why in report.failed)
    assert profile_registry.get("saved_good") is None and profile_registry.get("saved_bad") is None
    assert set(profile_registry.failed()) == set(ids)
    monkeypatch.undo()
    with sample_factory.begin() as s:
        report = profile_store.load_active(s)  # healthy again: both load and the record clears
    assert {key for _, key in report.loaded} == {"saved_good", "saved_bad"}
    assert profile_registry.failed() == {}


# --- an old Import's answer never changes -------------------------------------------------------


def test_an_old_imports_balance_source_answer_survives_a_saved_profile_replacing_or_retiring_it(
    sample_factory: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shipped profile reads a super export (not a balance source). A saved profile with the
    same key, version 2, reads a (test-only) target that is one; the first Import must not move."""
    from finance360.capabilities.imports import registry as importers
    from finance360.main import COLUMN_FILE

    profile_registry.register(SHIPPED)
    importers.register(COLUMN_FILE)
    ledger = targets.ImportTarget(
        key="test_ledger",
        title="Test ledger",
        stream="cash",
        kinds=(("deposit", targets.POSITIVE), ("withdrawal", targets.NEGATIVE)),
        balance_source=True,
        keeps_description=False,
        account_categories=("superannuation",),
    )
    monkeypatch.setattr(targets, "TARGETS", (*targets.TARGETS, ledger))
    try:
        with sample_factory.begin() as s:
            account = s.scalars(select(Account).where(Account.name == SUPER)).one()
            old = service.stage(s, CTX, LAYOUT_A, "a.csv", account.id).import_
            assert service.is_balance_source(s, old) is False
            v2 = json.loads(draft(key=SHIPPED.key, version=2, target="test_ledger"))
            v2["types"] = {"Employer contribution": "deposit"}
            v2["skip"]["types"] = ["Rebalance", "Salary sacrifice contribution", "Fee"]
            v2["skip"]["types"] += ["Personal contribution", "Division 293 payment", "Roll in"]
            v2["skip"]["types"] += ["Roll out"]
            row = propose(s, tmp_path, json.dumps(v2))
            profile_store.activate(s, CTX, row)
            row_id, old_id = row.id, old.id
        with sample_factory.begin() as s:
            account = s.scalars(select(Account).where(Account.name == SUPER)).one()
            new = service.stage(
                s, CTX, LAYOUT_A.replace(b"2026-07-31", b"2026-07-30"), "b.csv", account.id
            ).import_
            assert (new.profile_key, new.profile_version) == (SHIPPED.key, 2)
            assert service.is_balance_source(s, new) is True
            assert service.is_balance_source(s, s.get(Import, old_id)) is False  # type: ignore[arg-type]
            profile_store.retire(s, CTX, profile_store.get(s, row_id))
            new_id = new.id
        with sample_factory() as s:
            assert service.is_balance_source(s, s.get(Import, old_id)) is False  # type: ignore[arg-type]
            assert service.is_balance_source(s, s.get(Import, new_id)) is True  # type: ignore[arg-type]
    finally:
        profile_registry.unregister(SHIPPED.key)
        importers.unregister("column_file")


def test_an_import_whose_profile_cannot_be_found_is_not_presented_as_a_balance_source(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory() as s:
        assert profile_store.target_of(s, "no_such_profile", 1) is None
        assert profile_store.target_of(s, SHIPPED.key, 9) is None  # only version 1 ships


def test_retiring_the_profile_an_account_is_pinned_to_does_not_strand_the_account(
    sample_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    """Stage with a saved profile, retire it, stage again: the active profile that reads the file
    takes over the Account's Import source (audited, noted on the Import), not a refusal."""
    from finance360.capabilities.imports import registry as importers
    from finance360.core.models.imports import ImportSource
    from finance360.main import COLUMN_FILE

    importers.register(COLUMN_FILE)
    profile_registry.unregister(SHIPPED.key)  # only the saved profile reads the first file
    try:
        with sample_factory.begin() as s:
            row = propose(s, tmp_path, draft())
            profile_store.activate(s, CTX, row)
            row_id = row.id
        with sample_factory.begin() as s:
            account = s.scalars(select(Account).where(Account.name == SUPER)).one()
            first = service.stage(s, CTX, LAYOUT_A, "a.csv", account.id).import_
            assert first.profile_key == "saved_super_export"
            account_id, source_id = account.id, first.import_source_id
        with sample_factory.begin() as s:
            profile_store.retire(s, CTX, profile_store.get(s, row_id))
        profile_registry.register(SHIPPED)
        with sample_factory.begin() as s:
            changed = LAYOUT_A.replace(b"2026-07-31", b"2026-07-30")
            later = service.stage(s, CTX, changed, "b.csv", account_id).import_
            assert later.profile_key == SHIPPED.key
            assert any("saved_super_export is no longer active" in w for w in later.warnings)
            source = s.get(ImportSource, source_id)
            assert source is not None and source.config == {"profile": SHIPPED.key}
    finally:
        profile_registry.unregister(SHIPPED.key)
        profile_registry.register(SHIPPED)
        importers.unregister("column_file")
