"""Notices through the service and the API against a real temporary SQLite database (ADR-0033):
the write and its Notice are one transaction, a failing capture never blocks the write, no
identifier leaks into a Notice, expiry and dismissal."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from finance360.behaviours.holdings_based import derive_value
from finance360.capabilities.household import service as household
from finance360.capabilities.imports import account_identifiers
from finance360.capabilities.imports import commit as import_commit
from finance360.capabilities.imports import service as import_service
from finance360.capabilities.notices import service as notices
from finance360.capabilities.position import accounts, derived, super_statements, valuations
from finance360.capabilities.reference import instruments as reference
from finance360.config import Settings
from finance360.core import due as core_due
from finance360.core import questions as core_questions
from finance360.core.audit import AuditContext
from finance360.core.catalogue import seed_catalogue
from finance360.core.errors import NotFoundError, ValidationError
from finance360.core.models.account import Account
from finance360.core.models.imports import Import
from finance360.core.models.notice import Notice
from finance360.core.models.super_statement import SuperStatement
from finance360.core.models.valuation import Valuation
from finance360.main import create_app, register_due_rules, register_questions
from support import TestClient, owner_client

CTX = AuditContext("owner", "login:1", "api")
RECENT = date.today() - timedelta(days=2)  # fresh, and never ahead of the Household's today


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@pytest.fixture(autouse=True)
def registered() -> Iterator[None]:
    """The real Due rules and Questions, registered as ``main.py`` does."""
    rules = dict(core_due._RULES)
    questions, inputs = dict(core_questions._QUESTIONS), dict(core_questions._INPUTS)
    core_due._RULES.clear()
    core_questions._QUESTIONS.clear()
    core_questions._INPUTS.clear()
    register_due_rules()
    register_questions()
    yield
    core_due._RULES.clear()
    core_due._RULES.update(rules)
    core_questions._QUESTIONS.clear()
    core_questions._QUESTIONS.update(questions)
    core_questions._INPUTS.clear()
    core_questions._INPUTS.update(inputs)


def _input(amount: str, as_at: date = RECENT) -> valuations.ValuationInput:
    return valuations.ValuationInput(as_at, amount, "statement", "Invented statement")


class Db:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory
        with factory.begin() as s:
            household.ensure_household(s)
            seed_catalogue(s)
            self.member = household.add_member(s, CTX, "Alex Sample", date(1984, 3, 12)).id

    def account(self, name: str = "Sample Savings") -> int:
        with self.factory.begin() as s:
            data = accounts.AccountInput(
                name=name,
                category_key="cash",
                account_type_key="savings_account",
                owners=[accounts.OwnerInput(self.member)],
            )
            return accounts.create_account(s, CTX, data).id

    def valued(self, amount: str, name: str = "Sample Savings") -> tuple[int, int]:
        account_id = self.account(name)
        with self.factory.begin() as s:
            v = valuations.add_valuation(s, CTX, account_id, _input(amount))
            return account_id, v.id

    def notices(self) -> list[Notice]:
        with self.factory() as s:
            return list(s.scalars(select(Notice).order_by(Notice.id)))

    def valuation_count(self) -> int:
        with self.factory() as s:
            return s.scalar(select(func.count()).select_from(Valuation)) or 0


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Db:
    return Db(session_factory)


def test_the_migration_creates_the_notice_table(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as s:
        columns = {c["name"] for c in inspect(s.get_bind()).get_columns("notice")}
    assert {"created_at", "kind", "headline", "effect", "delta_minor", "delta_currency"} <= columns
    assert {"link_path", "dismissed_at"} <= columns


def test_adding_a_valuation_records_a_notice_with_the_exact_net_change(db: Db) -> None:
    account_id = db.account()
    with db.factory.begin() as s:
        _, notice = notices.add_valuation(s, CTX, account_id, _input("1200.50"))
        assert notice is not None
    [stored] = db.notices()
    assert stored.kind == "valuation.added"
    assert stored.headline == "You added a Valuation for Sample Savings."
    assert (stored.delta_minor, stored.delta_currency) == (120_050, "AUD")
    assert stored.effect is not None and "Net position moved by $1,200.50 (up)." in stored.effect
    assert stored.link_path == "/position"
    assert stored.dismissed_at is None


def test_correcting_a_valuation_records_the_difference(db: Db) -> None:
    _, valuation_id = db.valued("1000.00")
    with db.factory.begin() as s:
        _, notice = notices.correct_valuation(s, CTX, valuation_id, _input("400.00"))
        assert notice is not None
    stored = db.notices()[-1]
    assert stored.kind == "valuation.corrected"
    assert stored.headline == "You corrected a Valuation for Sample Savings."
    assert (stored.delta_minor, stored.delta_currency) == (-60_000, "AUD")
    assert stored.effect is not None and "(down)" in stored.effect


def test_a_write_that_changes_nothing_makes_no_notice(db: Db) -> None:
    _, valuation_id = db.valued("1000.00")
    before = len(db.notices())
    with db.factory.begin() as s:
        _, notice = notices.correct_valuation(s, CTX, valuation_id, _input("1000.00"))
        assert notice is None
    assert len(db.notices()) == before


def test_a_change_below_the_tolerance_makes_no_notice(db: Db) -> None:
    _, valuation_id = db.valued("1000.00")
    before = len(db.notices())
    with db.factory.begin() as s:
        _, notice = notices.correct_valuation(s, CTX, valuation_id, _input("1000.99"))
        assert notice is None
    assert len(db.notices()) == before


def test_a_readiness_change_alone_makes_a_notice_with_no_figure(db: Db) -> None:
    db.valued("1000.00", name="Counted")
    never_valued = db.account("Never valued")  # leaves "own and owe" Partly ready
    with db.factory.begin() as s:
        _, notice = notices.add_valuation(s, CTX, never_valued, _input("0.00"))
        assert notice is not None
    stored = db.notices()[-1]
    assert (stored.delta_minor, stored.delta_currency) == (None, None)
    assert stored.effect is not None
    assert "What do we own and owe? went from Partly ready to Ready." in stored.effect
    assert "Net position" not in stored.effect


def test_no_account_number_or_provider_reference_is_stored(db: Db) -> None:
    account_id, valuation_id = db.valued("100.00")
    number, provider = "00998877665544", "Invented Provider Pty Ltd"
    ident = account_identifiers.IdentifierInput("member_number", number, provider)
    with db.factory.begin() as s:
        account_identifiers.add_identifier(s, CTX, account_id, ident)
    with db.factory.begin() as s:
        notices.correct_valuation(s, CTX, valuation_id, _input("800.00"))
    stored = db.notices()
    assert len(stored) >= 1
    for notice in stored:
        for field in (
            notice.kind,
            notice.headline,
            notice.effect,
            notice.link_path,
            notice.delta_currency,
        ):
            assert number not in (field or "")
            assert provider not in (field or "")
            assert number[-4:] not in (field or "")


def test_a_failed_write_leaves_no_notice_and_no_valuation(db: Db) -> None:
    account_id = db.account()
    future = date.today() + timedelta(days=30)
    with pytest.raises(ValidationError), db.factory.begin() as s:
        notices.add_valuation(s, CTX, account_id, _input("10.00", as_at=future))
    assert db.notices() == []
    assert db.valuation_count() == 0


def test_the_notice_and_the_write_are_one_transaction(db: Db) -> None:
    """The caller's commit decides both: a later failure in the request loses both."""
    account_id = db.account()

    class Boom(Exception):
        pass

    with pytest.raises(Boom), db.factory.begin() as s:
        _, notice = notices.add_valuation(s, CTX, account_id, _input("500.00"))
        assert notice is not None  # made in the session...
        raise Boom  # ...and rolled back with the write
    assert db.notices() == []
    assert db.valuation_count() == 0


@pytest.mark.parametrize("failing_call", [1, 2])
def test_a_failing_capture_is_logged_and_never_blocks_the_write(
    db: Db, monkeypatch: pytest.MonkeyPatch, failing_call: int
) -> None:
    account_id = db.account()
    real = notices._capture
    calls = {"n": 0}

    def flaky(session: Session) -> object:
        calls["n"] += 1
        if calls["n"] == failing_call:
            raise RuntimeError("capture failed")
        return real(session)

    monkeypatch.setattr(notices, "_capture", flaky)
    with db.factory.begin() as s:
        valuation, notice = notices.add_valuation(s, CTX, account_id, _input("900.00"))
        assert notice is None
        assert valuation.id is not None
    assert db.valuation_count() == 1  # the write was kept
    assert db.notices() == []


def test_expired_notices_are_deleted_by_the_next_write_and_never_listed(db: Db) -> None:
    account_id = db.account()
    old = _now() - timedelta(days=31)
    with db.factory.begin() as s:
        s.add(
            Notice(created_at=old, kind="valuation.added", headline="Old.", link_path="/position")
        )
    with db.factory() as s:
        assert notices.list_notices(s, include_dismissed=True) == []  # filtered before deletion
    assert len(db.notices()) == 1  # still stored: expiry is lazy
    with db.factory.begin() as s:
        notices.add_valuation(s, CTX, account_id, _input("300.00"))
    assert [n.headline for n in db.notices()] == ["You added a Valuation for Sample Savings."]


def test_a_notice_inside_the_expiry_is_listed(db: Db) -> None:
    with db.factory.begin() as s:
        s.add(
            Notice(
                created_at=_now() - timedelta(days=29),
                kind="valuation.added",
                headline="Recent.",
                link_path="/position",
            )
        )
    with db.factory() as s:
        assert [n.headline for n in notices.list_notices(s)] == ["Recent."]


def test_dismissal_is_idempotent_and_keeps_the_notice_for_the_page(db: Db) -> None:
    account_id = db.account()
    with db.factory.begin() as s:
        _, notice = notices.add_valuation(s, CTX, account_id, _input("300.00"))
        assert notice is not None
        notice_id = notice.id
    with db.factory.begin() as s:
        notices.dismiss(s, notice_id)
    first = db.notices()[0].dismissed_at
    assert first is not None
    with db.factory.begin() as s:
        notices.dismiss(s, notice_id)
    assert db.notices()[0].dismissed_at == first  # the second call changes nothing
    with db.factory() as s:
        assert notices.list_notices(s) == []
        assert len(notices.list_notices(s, include_dismissed=True)) == 1
    with db.factory.begin() as s, pytest.raises(NotFoundError):
        notices.dismiss(s, 9999)


def test_the_list_is_newest_first_and_capped(db: Db) -> None:
    base = _now() - timedelta(days=1)
    with db.factory.begin() as s:
        for i in range(12):
            s.add(
                Notice(
                    created_at=base + timedelta(minutes=i),
                    kind="valuation.added",
                    headline=f"N{i}.",
                    link_path="/position",
                )
            )
    with db.factory() as s:
        assert [n.headline for n in notices.list_notices(s)] == [f"N{i}." for i in range(11, 1, -1)]
        assert len(notices.list_notices(s, limit=500)) == 12


# --- through the API ----------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(data_dir=tmp_path / "data", port=8000, git_sha="dev", static_dir=None)
    with owner_client(create_app(settings)) as c:
        yield c


def _api_account(client: TestClient) -> int:
    member = client.post(
        "/api/household/members", json={"name": "Alex Sample", "date_of_birth": "1990-01-01"}
    ).json()["id"]
    res = client.post(
        "/api/accounts",
        json={
            "name": "Sample Savings",
            "category_key": "cash",
            "account_type_key": "savings_account",
            "currency": "AUD",
            "owners": [{"member_id": member}],
        },
    )
    return int(res.json()["id"])


def test_the_valuation_routes_return_the_notice_and_the_list_shows_it(client: TestClient) -> None:
    account = _api_account(client)
    body = {
        "as_at": RECENT.isoformat(),
        "amount": "2500.00",
        "source": "manual",
        "provenance_note": "Checked",
    }
    added = client.post(f"/api/accounts/{account}/valuations", json=body)
    assert added.status_code == 201
    notice = added.json()["notice"]
    assert notice["headline"] == "You added a Valuation for Sample Savings."
    assert notice["delta"] == {"minor": 250_000, "currency": "AUD", "amount": "2500.00"}
    assert notice["direction"] == "up"
    assert notice["link_path"] == "/position"
    assert notice["dismissed"] is False

    corrected = client.put(
        f"/api/valuations/{added.json()['id']}", json={**body, "amount": "2000.00"}
    )
    assert corrected.json()["notice"]["delta"]["minor"] == -50_000
    assert corrected.json()["notice"]["direction"] == "down"
    unchanged = client.put(
        f"/api/valuations/{corrected.json()['id']}", json={**body, "amount": "2000.00"}
    )
    assert unchanged.json()["notice"] is None

    listed = client.get("/api/notices").json()["items"]
    assert [n["kind"] for n in listed] == ["valuation.corrected", "valuation.added"]
    assert client.get("/api/notices?limit=1").json()["items"][0]["id"] == listed[0]["id"]
    assert client.get("/api/notices?limit=51").status_code == 422


def test_dismiss_returns_204_twice_and_hides_from_home(client: TestClient) -> None:
    account = _api_account(client)
    created = client.post(
        f"/api/accounts/{account}/valuations",
        json={
            "as_at": RECENT.isoformat(),
            "amount": "10.00",
            "source": "manual",
            "provenance_note": "Checked",
        },
    ).json()["notice"]
    assert client.post(f"/api/notices/{created['id']}/dismiss").status_code == 204
    assert client.post(f"/api/notices/{created['id']}/dismiss").status_code == 204
    assert client.get("/api/notices").json()["items"] == []
    page = client.get("/api/notices?include_dismissed=true").json()["items"]
    assert [n["dismissed"] for n in page] == [True]
    assert client.post("/api/notices/9999/dismiss").status_code == 404


def test_a_rejected_valuation_makes_no_notice(client: TestClient) -> None:
    account = _api_account(client)
    res = client.post(
        f"/api/accounts/{account}/valuations", json={"as_at": RECENT.isoformat(), "amount": "abc"}
    )
    assert res.status_code == 422
    assert res.json()["errors"]
    assert client.get("/api/notices?include_dismissed=true").json()["items"] == []


# --- the Super statement producer (ADR-0033 section 10, #131) ----------------------------------


def _super_data(closing: str = "1220.00", **over: Any) -> super_statements.SuperStatementInput:
    fields: dict[str, Any] = {
        "period_start": date(2024, 7, 1),
        "period_end": date(2025, 6, 30),
        "opening": "1000.00",
        "contributions_in": "200.00",
        "investment_returns": "50.00",
        "withdrawals": "30.00",
        "closing": closing,
    }
    fields.update(over)
    return super_statements.SuperStatementInput(**fields)


def _super_account(db: Db, name: str = "Sample Super") -> int:
    with db.factory.begin() as s:
        data = accounts.AccountInput(
            name=name,
            category_key="superannuation",
            account_type_key="super_fund_account",
            owners=[accounts.OwnerInput(db.member)],
        )
        return accounts.create_account(s, CTX, data).id


def test_saving_a_super_statement_makes_one_notice_with_the_exact_net_change(db: Db) -> None:
    account_id = _super_account(db)
    with db.factory.begin() as s:
        statement, notice = notices.create_super_statement(s, CTX, account_id, _super_data())
        assert notice is not None and statement.id
    [stored] = db.notices()
    assert stored.kind == "super_statement.saved"
    assert stored.headline == "You saved a Super statement for Sample Super."
    assert (stored.delta_minor, stored.delta_currency) == (122_000, "AUD")
    assert stored.effect is not None and "Net position moved by $1,220.00 (up)." in stored.effect
    assert stored.link_path == "/position"


def test_a_super_statement_that_moves_nothing_makes_no_notice(db: Db) -> None:
    """The closing balance equals the Valuation already on the Account: the picture is unchanged."""
    account_id = _super_account(db)
    with db.factory.begin() as s:
        valuations.add_valuation(
            s,
            CTX,
            account_id,
            valuations.ValuationInput(date(2024, 12, 31), "1220.00", "manual", "Invented"),
        )
    before = len(db.notices())
    with db.factory.begin() as s:
        statement, notice = notices.create_super_statement(s, CTX, account_id, _super_data())
        assert notice is None and statement.id
    assert len(db.notices()) == before


def test_a_super_statement_refused_for_an_unticked_check_leaves_no_notice_and_no_rows(
    db: Db,
) -> None:
    account_id = _super_account(db)
    with pytest.raises(ValidationError), db.factory.begin() as s:
        notices.create_super_statement(s, CTX, account_id, _super_data(closing="9999.00"))
    assert db.notices() == []
    assert db.valuation_count() == 0
    with db.factory() as s:
        assert s.scalar(select(func.count()).select_from(SuperStatement)) == 0


def test_the_super_statement_and_its_notice_are_one_transaction(db: Db) -> None:
    account_id = _super_account(db)

    class Boom(Exception):
        pass

    with pytest.raises(Boom), db.factory.begin() as s:
        _, notice = notices.create_super_statement(s, CTX, account_id, _super_data())
        assert notice is not None
        raise Boom
    assert db.notices() == []
    with db.factory() as s:
        assert s.scalar(select(func.count()).select_from(SuperStatement)) == 0


def test_correcting_a_super_statement_records_the_difference_and_an_unchanged_one_none(
    db: Db,
) -> None:
    account_id = _super_account(db)
    with db.factory.begin() as s:
        first, _ = notices.create_super_statement(s, CTX, account_id, _super_data())
        first_id = first.id
    with db.factory.begin() as s:
        _, same = notices.correct_super_statement(s, CTX, first_id, _super_data())
        assert same is None
    with db.factory.begin() as s:
        corrected, notice = notices.correct_super_statement(
            s, CTX, first_id, _super_data("1120.00", investment_returns="-50.00")
        )
        assert notice is not None and corrected.id != first_id
    stored = db.notices()[-1]
    assert (stored.kind, stored.delta_minor) == ("super_statement.saved", -10_000)
    assert stored.effect is not None and "(down)" in stored.effect


def test_a_super_statement_notice_holds_no_identifier_or_document_content(db: Db) -> None:
    account_id = _super_account(db)
    number, provider = "00998877665544", "Invented Provider Pty Ltd"
    ident = account_identifiers.IdentifierInput("member_number", number, provider)
    with db.factory.begin() as s:
        account_identifiers.add_identifier(s, CTX, account_id, ident)
    with db.factory.begin() as s:
        notices.create_super_statement(s, CTX, account_id, _super_data())
    for notice in db.notices():
        for text in (notice.kind, notice.headline, notice.effect, notice.link_path):
            assert number not in (text or "") and provider not in (text or "")
            assert number[-4:] not in (text or "")


# --- the Valuation removal and Import commit producers (#131) ---------------------------------


def test_removing_a_valuation_makes_one_notice_with_the_exact_net_change(db: Db) -> None:
    _, valuation_id = db.valued("1500.00")
    before = len(db.notices())
    with db.factory.begin() as s:
        removed, notice = notices.remove_valuation(s, CTX, valuation_id)
        assert notice is not None and removed.superseded_at is not None
    stored = db.notices()[before:]
    assert [(n.kind, n.headline) for n in stored] == [
        ("valuation.removed", "You removed a Valuation for Sample Savings.")
    ]
    assert (stored[0].delta_minor, stored[0].delta_currency) == (-150_000, "AUD")
    assert stored[0].effect is not None and "(down)" in stored[0].effect
    assert stored[0].link_path == "/position"


def test_removing_a_valuation_that_moves_nothing_makes_no_notice(db: Db) -> None:
    """A back-dated Valuation that a later one already covers does not change today's net."""
    account_id, _ = db.valued("1500.00")  # as at RECENT
    with db.factory.begin() as s:
        old = valuations.add_valuation(
            s, CTX, account_id, _input("900.00", RECENT - timedelta(days=30))
        )
        old_id = old.id
    before = len(db.notices())
    with db.factory.begin() as s:
        _, notice = notices.remove_valuation(s, CTX, old_id)
        assert notice is None
    assert len(db.notices()) == before


def test_a_refused_removal_leaves_no_notice_and_the_valuation_current(db: Db) -> None:
    _, valuation_id = db.valued("1500.00")
    with db.factory.begin() as s:
        notices.remove_valuation(s, CTX, valuation_id)
    before = len(db.notices())
    with pytest.raises(ValidationError), db.factory.begin() as s:
        notices.remove_valuation(s, CTX, valuation_id)  # already removed
    assert len(db.notices()) == before


def test_a_removal_notice_holds_no_identifier(db: Db) -> None:
    account_id, valuation_id = db.valued("1500.00")
    number, provider = "00998877665544", "Invented Provider Pty Ltd"
    ident = account_identifiers.IdentifierInput("vendor_account_id", number, provider)
    with db.factory.begin() as s:
        account_identifiers.add_identifier(s, CTX, account_id, ident)
    with db.factory.begin() as s:
        notices.remove_valuation(s, CTX, valuation_id)
    for notice in db.notices():
        for text in (notice.kind, notice.headline, notice.effect, notice.link_path):
            assert number not in (text or "") and provider not in (text or "")


IMPORT_FILES = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household" / "imports"


def _stage_file(s: Session, name: str, account_name: str) -> int:
    account = s.scalars(select(Account).where(Account.name == account_name)).one()
    staged = import_service.stage(s, CTX, (IMPORT_FILES / name).read_bytes(), name, account.id)
    return staged.import_.id


TRADES = "investment_transactions_accSAMPLE-PI-0001_03-Aug-2026_30-Sep-2026.csv"
CASH = "cash_transactions_accSAMPLE-PI-0001_01-Jul-2026_30-Sep-2026.csv"
BROKERAGE = "Sample Brokerage account"
HOLDINGS = "Joint investment account (Sample Brokerage)"  # a holdings-based Account


def _recent_files(end: date) -> tuple[tuple[str, bytes], tuple[str, bytes]]:
    """Synthetic trade and cash exports ending on the Household's today, so Stream Coverage is
    fresh and the holdings-based Account derives a value. Invented: 100 units at 2.00 each."""
    start = end - timedelta(days=30)
    day, first, last = (d.strftime("%d-%b-%Y") for d in (end, start, end))
    trades = (
        "Account number,Investment,Product ID,Product Type,Trade Date,Type,"
        "Unit Price,Quantity,Value,Brokerage\n"
        f"SAMPLE-KIDS-0001,Sample Kids Growth Fund,SKGF,Managed Fund,{day},DRP,2.0000,100,200,\n"
    )
    cash = (
        "Date,Type,Product Type,Product Name,Product ID,Units,Total\n"
        f"{day},Interest,Cash account,Interest paid,CASH,,0.05\n"
    )
    return (
        (f"investment_transactions_accSAMPLE-KIDS-0001_{first}_{last}.csv", trades.encode()),
        (f"cash_transactions_accSAMPLE-KIDS-0001_{first}_{last}.csv", cash.encode()),
    )


def test_committing_an_import_that_moves_the_net_makes_one_notice(
    sample_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(derived._HOOKS, "holdings_based", derive_value)
    with sample_factory.begin() as s:
        (trade_name, trade_bytes), (cash_name, cash_bytes) = _recent_files(
            household.household_today(s)
        )
        account = s.scalars(select(Account).where(Account.name == HOLDINGS)).one()
        cash = import_service.stage(s, CTX, cash_bytes, cash_name, account.id).import_
        import_commit.commit(s, CTX, cash.id)  # the cash Stream alone derives nothing
        trades = import_service.stage(s, CTX, trade_bytes, trade_name, account.id).import_
        fund = reference.InstrumentInput("Sample Kids Growth Fund", "fund", "AUD")
        import_service.create_for_reference(s, CTX, trades.id, "ticker", "SKGF", fund)
        result, notice = notices.commit_import(s, CTX, trades.id)
        assert notice is not None and result.added == 1
    with sample_factory() as s:
        [stored] = list(s.scalars(select(Notice)))
    assert stored.kind == "import.committed"
    assert stored.headline == f"You committed an Import for {HOLDINGS}."
    assert (stored.delta_minor, stored.delta_currency) == (20_005, "AUD")  # 100 x 2.00 + 0.05 cash
    assert stored.effect is not None and "(up)" in stored.effect
    assert stored.link_path == "/position"
    for text in (stored.headline, stored.effect, stored.link_path):
        assert trade_name not in text and "SAMPLE-KIDS-0001" not in text and "SKGF" not in text


def test_committing_an_import_that_moves_nothing_makes_no_notice(
    sample_factory: sessionmaker[Session],
) -> None:
    """A cash export is not a balance source: Transactions are written, Position is unchanged."""
    with sample_factory.begin() as s:
        import_id = _stage_file(s, CASH, BROKERAGE)
        result, notice = notices.commit_import(s, CTX, import_id)
        assert notice is None and result.added > 0
    with sample_factory() as s:
        assert s.scalar(select(func.count()).select_from(Notice)) == 0


def test_a_refused_import_commit_leaves_no_notice_and_the_import_staged(
    sample_factory: sessionmaker[Session],
) -> None:
    with sample_factory.begin() as s:
        import_id = _stage_file(s, TRADES, BROKERAGE)  # SNHX not matched: commit is refused
    with pytest.raises(ValidationError), sample_factory.begin() as s:
        notices.commit_import(s, CTX, import_id)
    with sample_factory() as s:
        assert s.scalar(select(func.count()).select_from(Notice)) == 0
        assert s.get(Import, import_id).status == "staged"  # type: ignore[union-attr]
