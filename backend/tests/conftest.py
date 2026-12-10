"""Shared fixtures: a real, fully migrated temporary SQLite database (never a mock)."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from sqlalchemy.orm import Session, sessionmaker
from start_up_template import app_on_copy, build_template, build_template_without_income_streams

from finance360.core.db import db_path, make_engine, make_session_factory
from finance360.core.migrate import MIGRATIONS_DIR, alembic_config, migrate
from support import TestClient, owner_client

#: Tier 2 (AGENTS.md "Test tiers"): real servers, concurrency, threads and subprocesses, the
#: populated-database upgrade. CI runs them on every PR; a bare `pytest` skips them. The measured
#: slowest files; add a new real-server or concurrency test file here.
SLOW_FILES = frozenset(
    {
        "test_ai_concurrency.py",
        "test_allowed_hosts.py",
        "test_architecture.py",
        "test_ask_real_server.py",
        "test_auth_concurrency.py",
        "test_commit_before_response.py",
        "test_document_profiles_real_server.py",
        "test_due_real_server.py",
        "test_fetch_api.py",
        "test_fetch_real_server.py",
        "test_imports_commit_real_server.py",
        "test_opening_real_server.py",
        "test_position_history_timing.py",
        "test_imports_real_server.py",
        "test_leases_real_server.py",
        "test_library_real_server.py",
        "test_mcp_real_server.py",
        "test_reference_real_server.py",
        "test_rule_figures_real_server.py",
        "test_scenarios_real_server.py",
        "test_scheduler_fetch.py",
        "test_super_statements_real_server.py",
        "test_tax_real_server.py",
        "test_upgrade_populated.py",
    }
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.path.name in SLOW_FILES:
            item.add_marker(pytest.mark.slow)


# --- test pyramid measurement (issue #139) -----------------------------------------------------
#: A test is integration when it uses one of these fixtures (the database or the API client), or
#: when it migrated a database at run time (catches a per-file fixture or an inline create_app).
#: Anything else is unit. The split is printed at the end of every run, summed across xdist workers.
INTEGRATION_FIXTURES = frozenset(
    {
        "session_factory",
        "sample_factory",
        "started_household",
        "started_household_without_income_streams",
        "client",
        "app",
        "api",
        "db",
        "signed_in",
    }
)
_LAYER_KEY = pytest.StashKey[bool]()  # set when the test migrated a database
_layers: dict[str, str] = {}  # nodeid -> "integration" | "unit" (controller process)
_seconds: dict[str, float] = {}  # nodeid -> setup + call + teardown


def _layer_of(item: pytest.Item) -> str:
    if item.stash.get(_LAYER_KEY, False):
        return "integration"
    names = set(getattr(item, "fixturenames", ()))
    return "integration" if names & INTEGRATION_FIXTURES else "unit"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):  # type: ignore[no-untyped-def]
    outcome = yield
    report = outcome.get_result()
    report.user_properties.append(("layer", _layer_of(item)))


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Runs in the controller under xdist too, so the totals aggregate across workers."""
    layer = str(dict(report.user_properties).get("layer", ""))
    if not layer:
        return
    if layer == "integration" or report.nodeid not in _layers:
        _layers[report.nodeid] = layer
    _seconds[report.nodeid] = _seconds.get(report.nodeid, 0.0) + report.duration


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if not _layers:
        return
    totals = {"unit": [0, 0.0], "integration": [0, 0.0]}
    for nodeid, layer in _layers.items():
        totals[layer][0] += 1
        totals[layer][1] += _seconds.get(nodeid, 0.0)
    terminalreporter.section("test pyramid")
    for layer, (count, seconds) in totals.items():
        terminalreporter.write_line(f"{layer:<12}{count:>6} tests  {seconds:>8.1f}s (summed)")
    summed = totals["unit"][1] + totals["integration"][1]
    share = 100 * totals["integration"][1] / summed if summed else 0.0
    terminalreporter.write_line(
        f"integration share of summed time: {share:.1f}% (must fall, never grow)"
    )


class NetworkInTests(BaseException):  # noqa: N818 - not an Exception on purpose: nothing may swallow it
    """A test reached for the outside world. Derives from BaseException so the fetch service's
    "contain any plug-in error" handlers cannot hide it: it must fail the test loudly."""


REPO = Path(__file__).resolve().parents[2]
_real_upgrade = command.upgrade
#: Files whose point is to run the real migrations from scratch (and so never take the template).
REAL_MIGRATION_FILES = frozenset({"test_migrate.py"})
_template: dict[str, Path] = {}


def _fold_wal(engine: Any, folder: Path) -> None:
    """Leave one self-contained SQLite file (no -wal/-shm) so a plain file copy is exact."""
    engine.dispose()
    connection = sqlite3.connect(db_path(folder))
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    for suffix in ("-wal", "-shm"):
        Path(str(db_path(folder)) + suffix).unlink(missing_ok=True)


@pytest.fixture(scope="session")
def migrated_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A database migrated once, by the real Alembic scripts, copied for each test that needs a
    fresh migrated database. Triggers, CHECKs and the version table are all in the file."""
    folder = tmp_path_factory.mktemp("migrated-template")
    _real_upgrade(alembic_config(folder, MIGRATIONS_DIR), "head")
    _fold_wal(make_engine(db_path(folder)), folder)
    return folder


@pytest.fixture(autouse=True)
def template_migrations(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """``migrate()`` on a fresh data directory copies the session's migrated template instead of
    running every migration again. Anything else (an older target revision, an invented scripts
    folder, an existing database) runs Alembic for real, and test_migrate.py always does."""
    item = request.node
    real_only = item.path.name in REAL_MIGRATION_FILES

    def upgrade(config: Any, revision: str = "head", *args: Any, **kwargs: Any) -> None:
        data_dir = config.attributes.get("data_dir")
        target = Path(str(data_dir)) if data_dir else None
        item.stash[_LAYER_KEY] = True  # this test has a migrated database: integration
        fresh = (
            target is not None
            and revision == "head"
            and not real_only
            and config.get_main_option("script_location") == str(MIGRATIONS_DIR)
            and not (db_path(target).exists() and db_path(target).stat().st_size)
        )
        if fresh and target is not None:
            if "path" not in _template:
                _template["path"] = request.getfixturevalue("migrated_template")
            shutil.copyfile(db_path(_template["path"]), db_path(target))
            return
        _real_upgrade(config, revision, *args, **kwargs)

    monkeypatch.setattr(command, "upgrade", upgrade)


@pytest.fixture(scope="session")
def started_household_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The data directory of one real start-up on the synthetic household, built once per session
    (per xdist worker). Use ``started_household``, not this."""
    return build_template(tmp_path_factory.mktemp("started-household") / "data")


@pytest.fixture
def started_household(tmp_path: Path, started_household_template: Path) -> Iterator[TestClient]:
    """Opt-in: the app, started and signed in as the owner, on its own copy of the synthetic
    household's data directory. For a test that starts the app plainly on the household; a test
    that patches anything (a constant, an environment variable, a loader, a Rule pack) or needs a
    different Settings starts its own app instead. See ``start_up_template.py``."""
    with owner_client(app_on_copy(started_household_template, tmp_path / "data")) as client:
        yield client


@pytest.fixture(scope="session")
def started_household_without_income_streams_template(
    tmp_path_factory: pytest.TempPathFactory, started_household_template: Path
) -> Path:
    """The second named template: the household before income streams, built once per session
    from the first. Use ``started_household_without_income_streams``, not this."""
    return build_template_without_income_streams(
        tmp_path_factory.mktemp("started-household-without-streams") / "data",
        started_household_template,
    )


@pytest.fixture
def started_household_without_income_streams(
    tmp_path: Path, started_household_without_income_streams_template: Path
) -> Iterator[TestClient]:
    """Opt-in, like ``started_household``, for a test that wants the household as it was before
    income streams (no salaries; spending only from the last retirement; see
    ``support.without_income_streams``) instead of deleting them in every test."""
    template = started_household_without_income_streams_template
    with owner_client(app_on_copy(template, tmp_path / "data")) as client:
        yield client


@pytest.fixture(autouse=True, scope="session")
def au_rule_pack() -> None:
    """The AU Rule pack is registered at start-up by ``create_app``; tests of the service layer
    that build no app need it registered too (the test composition root)."""
    from finance360.core.rulepack import register
    from finance360.rulepacks.au import PACK

    register(PACK)


@pytest.fixture(autouse=True)
def no_provider_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test ever reaches Yahoo or the RBA (AGENTS.md: no network in tests or CI). The live
    transports are replaced for every test; tests of a transport pass it a fake ticker or feed."""
    import finance360.plugins.providers.rba as rba
    import finance360.plugins.providers.yfinance as yfinance_plugin

    def refuse(*_args: object, **_kwargs: object) -> object:
        raise NetworkInTests(
            "A test tried to reach a live provider; use a fake or sample transport."
        )

    monkeypatch.setattr(yfinance_plugin, "yfinance_history", refuse)
    monkeypatch.setattr(rba, "fetch_f11", refuse)


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    """Sessions on a database built by the real migrations (so triggers and CHECKs exist)."""
    migrate(tmp_path)
    engine = make_engine(db_path(tmp_path))
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def fast_hash(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Cheap argon2 parameters so tests don't pay ~100 ms per hash. The real parameters are
    asserted separately (test_auth_service.test_hashes_use_the_documented_argon2id_parameters)."""
    from argon2 import PasswordHasher

    from finance360.capabilities.auth import passwords

    monkeypatch.setattr(
        passwords, "_HASHER", PasswordHasher(memory_cost=1024, time_cost=1, parallelism=1)
    )
    yield


@pytest.fixture(scope="session")
def sample_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The migrated database with the synthetic household loaded through the real services, built
    once per session (per xdist worker). Every ``sample_factory`` test gets a copy of this folder:
    the load is a pure function of ``fixtures/sample_household/household.json`` and the code."""
    from finance360.capabilities.household.service import bootstrap
    from finance360.capabilities.imports import account_identifiers
    from finance360.capabilities.position import accounts as position_accounts
    from finance360.capabilities.reference import instruments as reference_instruments
    from finance360.core.catalogue import seed_catalogue

    folder = tmp_path_factory.mktemp("sample-template")
    household = REPO / "fixtures" / "sample_household" / "household.json"
    shutil.copy(household, folder / "household.json")
    migrate(folder)
    engine = make_engine(db_path(folder))
    factory = make_session_factory(engine)
    with factory.begin() as session:
        seed_catalogue(session)
        bootstrap(session, folder)
        position_accounts.load_fixture_accounts(session, folder)
        reference_instruments.load_fixture_instruments(session, folder)
        account_identifiers.load_fixture_account_identifiers(session, folder)
    _fold_wal(engine, folder)
    return folder


@pytest.fixture
def sample_factory(tmp_path: Path, sample_template: Path) -> Iterator[sessionmaker[Session]]:
    """A migrated database filled from the synthetic household (Accounts, Instruments and the
    sample PI Account's identifier): a copy of the session's template, so each test has its own."""
    from finance360.capabilities.imports import profile_registry
    from finance360.capabilities.imports import registry as importers
    from finance360.main import COLUMN_FILE, SHIPPED_IMPORT_PROFILES
    from finance360.plugins.importers.vanguard_pi import IMPORTER

    for entry in sample_template.iterdir():
        shutil.copy(entry, tmp_path / entry.name)
    engine = make_engine(db_path(tmp_path))
    factory = make_session_factory(engine)
    importers.register(IMPORTER)  # the registry is process-wide: register per test
    for profile in SHIPPED_IMPORT_PROFILES:  # the column-file Importer and its shipped profiles
        profile_registry.register(profile)
    importers.register(COLUMN_FILE)
    yield factory
    engine.dispose()
