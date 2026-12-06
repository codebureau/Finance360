"""Importing a column file through an Import profile, against a real migrated temporary SQLite and
the synthetic household (integration): staging, the Import target's suitability check, the
profile and version an Import records, Coverage, diff and confirm, supersession per Import source
and Stream, and the schema changes (ADR-0036 sections 2 to 4).

The reading itself is unit-tested in ``test_column_file_reader.py``; this file does not repeat it.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.documents import store as document_store
from finance360.capabilities.imports import commit, profile_registry, service
from finance360.capabilities.imports.profile import load_profile
from finance360.core import transaction as core_transaction
from finance360.core.audit import AuditContext
from finance360.core.errors import NotFoundError, ValidationError
from finance360.core.models.account import Account
from finance360.core.models.document_profile import DocumentProfile
from finance360.core.models.imports import Import, ImportSource, StagedRow
from finance360.core.models.transaction import Transaction
from finance360.core.money import Money

CTX = AuditContext("owner", "owner", "api")
REPO = Path(__file__).resolve().parents[2]
IMPORTS = REPO / "fixtures" / "sample_household" / "imports"
LAYOUT_A = "sample-super-export-layout-a.csv"
LAYOUT_B = "sample-super-export-layout-b.csv"
SUPER = "Sample Super Fund"
OLD_SUPER = "Dormant super fund (Sample Super)"
PI = "Sample Brokerage account"


def _bytes(name: str) -> bytes:
    return (IMPORTS / name).read_bytes()


def _account(s: Session, name: str = SUPER) -> Account:
    return s.scalars(select(Account).where(Account.name == name)).one()


def _stage(s: Session, name: str = LAYOUT_A, account: str = SUPER) -> Import:
    return service.stage(s, CTX, _bytes(name), name, _account(s, account).id).import_


def _stage_bytes(s: Session, content: bytes, account: str = SUPER) -> Import:
    return service.stage(s, CTX, content, "export.csv", _account(s, account).id).import_


def _current(s: Session, account: str = SUPER) -> list[Transaction]:
    return core_transaction.current(s, _account(s, account).id, "cash")


def _csv(*rows: str) -> bytes:
    return ("\n".join(["Date,Description,Type,Amount", *rows]) + "\n").encode()


# --- staging ---------------------------------------------------------------------------------


def test_a_super_export_stages_through_its_profile_with_coverage_and_the_profile_recorded(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        imp = _stage(s)
        assert (imp.stream, imp.status) == ("cash", "staged")
        assert (imp.profile_key, imp.profile_version) == ("example_super_transactions", 1)
        # Coverage reaches the markers' dates: a file that ends in markers still covers its period.
        assert (imp.coverage_from, imp.coverage_to) == (date(2026, 7, 5), date(2026, 10, 5))
        assert service.row_count(s, imp.id) == 8, "three marker rows are skipped, not staged"
        source = s.get(ImportSource, imp.import_source_id)
        assert source is not None
        assert (source.importer_key, source.config) == (
            "column_file",
            {"profile": "example_super_transactions"},
        )
        assert service.is_balance_source(s, imp) is False
        assert "Contributions and movements, not a balance." in imp.warnings
        assert any("3 rows were skipped" in w for w in imp.warnings)


def test_a_staged_row_holds_exact_money_and_never_a_description(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        imp = _stage(s)
        rows = service.list_rows(s, imp.id, 0, 50)
        assert {r.record["description"] for r in rows} == {None}
        assert not any("Sample employer" in str(r.record) for r in rows)
        by_kind = {(r.record["kind"], r.record["amount"]["minor"]) for r in rows}
        assert ("division_293_release", -120000) in by_kind and ("roll_in", 1000000) in by_kind
        assert {r.record["amount"]["ccy"] for r in rows} == {"AUD"}


def test_the_second_invented_layout_stages_through_its_own_profile(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        imp = _stage(s, LAYOUT_B, OLD_SUPER)
        assert (imp.profile_key, imp.coverage_from, imp.coverage_to) == (
            "example_super_activity",
            date(2026, 7, 20),
            date(2026, 9, 30),
        )
        assert service.row_count(s, imp.id) == 8


def test_staging_the_same_file_again_returns_the_existing_import(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        first = service.stage(s, CTX, _bytes(LAYOUT_A), LAYOUT_A, _account(s).id)
        second = service.stage(s, CTX, _bytes(LAYOUT_A), LAYOUT_A, _account(s).id)
        assert first.created and not second.created
        assert second.import_.id == first.import_.id


def test_the_target_must_suit_the_account(sample_factory: sessionmaker[Session]) -> None:
    with sample_factory.begin() as s, pytest.raises(ValidationError) as caught:
        _stage(s, LAYOUT_A, PI)
    [error] = caught.value.errors
    assert error.field == "account_id" and "Super transactions" in error.message
    assert not s.scalars(select(Import)).all(), "nothing was staged"


def test_a_file_no_profile_describes_is_still_refused_naming_what_is_supported(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s, pytest.raises(ValidationError, match="Import profile"):
        _stage(s, "sample_bank_statement.csv")


def test_a_file_with_an_unreadable_row_stages_nothing_and_names_the_row(
    sample_factory: sessionmaker[Session],
) -> None:
    content = _csv("2026-07-01,x,Employer contribution,10.00", "2026-07-02,x,Fee,5.00")
    with sample_factory.begin() as s, pytest.raises(ValidationError) as caught:
        _stage_bytes(s, content)
    assert "row 3" in caught.value.errors[0].message
    assert not s.scalars(select(Import)).all()


def test_an_unmapped_type_stages_but_blocks_commit_until_the_profile_is_corrected(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        imp = _stage_bytes(s, _csv("2026-07-01,x,Mystery Credit,10.00"))
        [unmapped] = service.unmapped_types(s, imp.id)
        assert (unmapped.raw_type, unmapped.row_count, unmapped.choices) == (
            "Mystery Credit",
            1,
            (),
        )
        with pytest.raises(ValidationError, match="not mapped"):
            commit.commit(s, CTX, imp.id)
        # the fix is the profile, not a per-source map (ADR-0036)
        with pytest.raises(ValidationError, match="Correct the Import profile"):
            service.map_type(s, CTX, imp.id, "Mystery Credit", "fee")
        assert not _current(s)


def test_the_source_names_the_profile_key_and_an_import_uses_the_active_version_then(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        first = _stage_bytes(s, _csv("2026-07-01,x,Employer contribution,10.00"))
    newer = profile_registry.get("example_super_transactions")
    assert newer is not None
    try:
        profile_registry.unregister("example_super_transactions")
        profile_registry.register(_version(newer, 2))
        with sample_factory.begin() as s:
            second = _stage_bytes(s, _csv("2026-07-02,x,Employer contribution,11.00"))
            assert (first.profile_version, second.profile_version) == (1, 2)
            earlier = s.get(Import, first.id)
            assert earlier is not None and earlier.profile_version == 1, "never re-read"
    finally:
        profile_registry.unregister("example_super_transactions")
        profile_registry.register(newer)


def _version(profile: Any, version: int) -> Any:
    from dataclasses import replace

    return replace(profile, version=version)


def test_a_source_pinned_to_a_retired_profile_switches_to_the_profile_that_reads_the_file(
    sample_factory: sessionmaker[Session],
) -> None:
    # Retiring a profile must not strand its Account (#154): the active profile that reads the
    # next file takes over, audited, and the Import says so.
    with sample_factory.begin() as s:
        imp = _stage_bytes(s, _csv("2026-07-01,x,Employer contribution,10.00"))
        source = s.get(ImportSource, imp.import_source_id)
        assert source is not None
        source.config = {"profile": "retired_profile"}
        source_id = source.id
    with sample_factory.begin() as s:
        later = _stage_bytes(s, _csv("2026-07-02,x,Employer contribution,11.00"))
        assert later.profile_key == "example_super_transactions"
        assert any("retired_profile is no longer active" in w for w in later.warnings)
        source = s.get(ImportSource, source_id)
        assert source is not None
        assert source.config == {"profile": "example_super_transactions"}


def test_a_source_switches_to_the_one_other_profile_that_reads_a_changed_layout(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        _stage(s, LAYOUT_A)
    with sample_factory.begin() as s:
        imp = _stage(s, LAYOUT_B)
        assert imp.profile_key == "example_super_activity"
        assert service.row_count(s, imp.id) == 8
        source = s.get(ImportSource, imp.import_source_id)
        assert source is not None and source.config == {"profile": "example_super_activity"}
        assert any("now uses example_super_activity" in w for w in imp.warnings)
        assert sum(1 for i in s.scalars(select(ImportSource))) == 1, "the same source, repointed"


# --- confirm, diff and supersession ---------------------------------------------------------


def test_commit_writes_the_new_kinds_as_exact_cash_transactions(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        imp = _stage(s)
        plan = commit.preview(s, imp.id)
        assert (len(plan.added), len(plan.unchanged), len(plan.removed)) == (8, 0, 0)
        assert (plan.scope_from, plan.scope_to) == (date(2026, 7, 5), date(2026, 10, 5))
        result = commit.commit(s, CTX, imp.id)
        assert (result.added, result.removed) == (8, 0)
        rows = _current(s)
        totals: dict[str, int] = {}
        for t in rows:
            assert t.amount is not None and t.stream == "cash" and t.instrument_id is None
            totals[t.kind] = totals.get(t.kind, 0) + t.amount.amount_minor
        assert totals == {
            "concessional_contribution": 3 * 165000 + 50000,
            "non_concessional_contribution": 200000,
            "division_293_release": -120000,
            "roll_in": 1000000,
            "fee": -3750,
        }
        assert {t.import_id for t in rows} == {imp.id}


def test_both_layouts_land_the_same_figures(sample_factory: sessionmaker[Session]) -> None:
    with sample_factory.begin() as s:
        commit.commit(s, CTX, _stage(s, LAYOUT_A, SUPER).id)
        commit.commit(s, CTX, _stage(s, LAYOUT_B, OLD_SUPER).id)

        def landed(account: str) -> list[tuple[str, int]]:
            return sorted(
                (t.kind, t.amount.amount_minor if t.amount else 0) for t in _current(s, account)
            )

        assert landed(SUPER) == landed(OLD_SUPER)


def test_a_super_export_does_not_warn_of_a_missing_opening_position(
    sample_factory: sessionmaker[Session],
) -> None:
    """A file that is not a balance source says nothing about a balance, so a fee with no money
    before it is not "cash would go negative: possible missing Opening position"."""
    with sample_factory.begin() as s:
        imp = _stage_bytes(s, _csv("2026-07-01,x,Fee,-5.00"))
        assert commit.preview(s, imp.id).warnings == ()
        commit.commit(s, CTX, imp.id)
        assert core_transaction.cash_balance(s, _account(s).id, "AUD") == Money(-500, "AUD")


def test_a_corrected_export_supersedes_only_what_changed_in_its_source_and_stream(
    sample_factory: sessionmaker[Session],
) -> None:
    original = _bytes(LAYOUT_A).decode()
    corrected = (
        original.replace(
            "2026-08-14,Sample personal contribution,Personal contribution,2000.00\n", ""
        ).replace(
            "Employer contribution,1650.00\n2026-07-20", "Employer contribution,1700.00\n2026-07-20"
        )
    ).encode()
    assert corrected != original.encode()
    with sample_factory.begin() as s:
        first = _stage(s)
        commit.commit(s, CTX, first.id)
        other = _stage(s, LAYOUT_B, OLD_SUPER)  # another Import source, same Stream
        commit.commit(s, CTX, other.id)
        before_other = {t.id for t in _current(s, OLD_SUPER)}

        second = _stage_bytes(s, corrected)
        plan = commit.preview(s, second.id)
        # One row gone, one changed (a removed row plus an added one): "changed" is not a state.
        assert (len(plan.added), len(plan.removed), len(plan.unchanged)) == (1, 2, 6)
        commit.commit(s, CTX, second.id)

        rows = _current(s)
        assert len(rows) == 7
        assert 170000 in {t.amount.amount_minor for t in rows if t.amount}
        assert 200000 not in {t.amount.amount_minor for t in rows if t.amount}
        gone = s.scalars(
            select(Transaction).where(
                Transaction.import_id == first.id, Transaction.superseded_at.is_not(None)
            )
        ).all()
        assert len(gone) == 2, "superseded rows stay retrievable"
        assert {t.id for t in _current(s, OLD_SUPER)} == before_other, "another source is untouched"


def test_a_file_that_covers_only_markers_still_supersedes_its_period(
    sample_factory: sessionmaker[Session],
) -> None:
    """Coverage includes skipped rows, so a later export with no movements empties its period."""
    with sample_factory.begin() as s:
        commit.commit(s, CTX, _stage(s).id)
        empty = _csv("2026-07-05,x,Rebalance,0.00", "2026-10-05,x,Rebalance,0.00")
        later = _stage_bytes(s, empty)
        assert (later.coverage_from, later.coverage_to) == (date(2026, 7, 5), date(2026, 10, 5))
        result = commit.commit(s, CTX, later.id)
        assert (result.added, result.removed) == (0, 8)
        assert _current(s) == []


# --- the schema ---------------------------------------------------------------------------


def _profile_row(kind: str, key: str = "k", version: int = 1) -> DocumentProfile:
    return DocumentProfile(
        kind=kind,
        key=key,
        version=version,
        target="t",
        profile_json={},
        source="pasted",
        proposed_by="login:1",
        created_at=datetime(2026, 12, 4),
        test_document_id=1,
        test_document_sha256="0" * 64,
        test_snapshot={},
    )


def test_a_document_and_an_import_profile_may_share_a_key_and_version_but_a_kind_may_not_repeat(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory.begin() as s:
        s.add_all([_profile_row("document"), _profile_row("import")])
    with pytest.raises(IntegrityError), session_factory.begin() as s:
        s.add(_profile_row("import"))
    with pytest.raises(IntegrityError), session_factory.begin() as s:
        s.add(_profile_row("other"))


def test_one_profile_per_kind_and_key_may_be_active_not_one_per_key(
    session_factory: sessionmaker[Session],
) -> None:
    def activate(row: DocumentProfile) -> None:
        row.activated_at, row.activated_by = datetime(2026, 12, 4), "login:1"

    with session_factory.begin() as s:
        document, imported = _profile_row("document"), _profile_row("import")
        s.add_all([document, imported])
        s.flush()
        activate(document)
        activate(imported)
    with pytest.raises(IntegrityError), session_factory.begin() as s:
        later = _profile_row("import", version=2)
        s.add(later)
        s.flush()
        activate(later)


def test_a_profiles_kind_never_changes(session_factory: sessionmaker[Session]) -> None:
    with session_factory.begin() as s:
        s.add(_profile_row("document"))
    # Activating is a move the append-only trigger allows, so this proves the kind trigger alone.
    change = (
        "UPDATE document_profile SET kind = 'import', activated_at = '2026-12-04 00:00:00', "
        "activated_by = 'login:1'"
    )
    with pytest.raises(Exception, match="append-only"), session_factory.begin() as s:
        s.execute(text(change))


def test_document_profile_listing_and_loading_see_only_document_rows(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory.begin() as s:
        s.add_all([_profile_row("document", "doc"), _profile_row("import", "imp")])
        s.flush()
        for row in s.scalars(select(DocumentProfile)):
            row.activated_at, row.activated_by = datetime(2026, 12, 4), "login:1"
    with session_factory.begin() as s:
        assert [r.key for r in document_store.list_rows(s)] == ["doc"]
        assert document_store.active_row(s, "imp") is None
        imported = s.scalars(select(DocumentProfile).where(DocumentProfile.kind == "import")).one()
        with pytest.raises(NotFoundError):
            document_store.get(s, imported.id)
        report = document_store.load_active(s)
        # The document row's JSON is a stub, so it fails to load; the import row is never tried.
        assert report.loaded == () and [key for _, key, _ in report.failed] == ["doc"]


@pytest.mark.parametrize(
    ("stream", "kind", "ok"),
    [
        ("cash", "concessional_contribution", True),
        ("cash", "non_concessional_contribution", True),
        ("cash", "division_293_release", True),
        ("cash", "roll_in", True),
        ("cash", "roll_out", True),
        ("cash", "deposit", True),
        ("trade", "roll_in", False),
        ("cash", "buy", False),
        ("cash", "made_up", False),
    ],
)
def test_the_transaction_table_admits_the_new_kinds_in_the_cash_stream_only(
    sample_factory: sessionmaker[Session], stream: str, kind: str, ok: bool
) -> None:
    with sample_factory.begin() as s:
        account = _account(s)
        row = Transaction(
            account_id=account.id,
            stream=stream,
            occurred_on=date(2026, 7, 1),
            kind=kind,
            quantity=None if stream == "cash" else Decimal(1),
            amount_minor=100 if stream == "cash" else None,
            amount_ccy="AUD" if stream == "cash" else None,
            recorded_at=datetime(2026, 12, 4),
        )
        s.add(row)
        if ok:
            s.flush()
            assert s.get(Transaction, row.id) is not None
        else:
            with pytest.raises(IntegrityError):
                s.flush()
            s.rollback()


def test_the_import_records_no_profile_for_an_importer_that_has_none(
    sample_factory: sessionmaker[Session],
) -> None:
    name = "cash_transactions_accSAMPLE-PI-0001_01-Jul-2026_30-Sep-2026.csv"
    with sample_factory.begin() as s:
        imp = service.stage(s, CTX, _bytes(name), name, _account(s, PI).id).import_
        assert (imp.profile_key, imp.profile_version) == (None, None)
        assert service.is_balance_source(s, imp) is True
        assert imp.stream == "cash" and s.scalars(select(StagedRow)).first() is not None


def test_a_saved_profile_with_the_examples_header_reads_the_file_until_it_is_retired(
    sample_factory: sessionmaker[Session],
) -> None:
    """#160: the owner's active profile and the shipped example both recognise layout A; the
    owner's reads it. Retired, the shipped example reads it again."""
    shipped = profile_registry.shipped_profile("example_super_transactions")
    assert shipped is not None
    own = load_profile({**shipped.raw, "key": "owner_super_export", "title": "Owner export"})
    profile_registry.register_saved(own)
    try:
        with sample_factory.begin() as s:
            imp = _stage(s)
            assert imp.profile_key == "owner_super_export"
            assert service.row_count(s, imp.id) == 8
    finally:
        profile_registry.unregister_saved(own.key)
    with sample_factory.begin() as s:
        again = _stage(s, LAYOUT_A, OLD_SUPER)
        assert again.profile_key == "example_super_transactions"
