"""An opt-in, pre-started household data directory (issue #139).

The lifespan runs about twenty fixture loaders against the synthetic household, 0.5 to 1 s per
test. ``started_household`` (conftest.py) gives a test its own app, started on its own copy of a
data directory that one real start-up has already filled, built once per worker session.

One fixed configuration, named here: the synthetic ``household.json``, default ``Settings`` apart
from the folder, the test composition root's owner sign-in. Nothing is derived from the state of
the process, so a test that patches a constant, an environment variable or a loader does not use
the fixture and starts the app itself. The real lifespan still runs on each copy (every loader
finds its work done).
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from fastapi import FastAPI

from finance360.config import Settings
from finance360.core.db import db_path
from finance360.main import create_app

REPO = Path(__file__).resolve().parents[2]
HOUSEHOLD = REPO / "fixtures" / "sample_household" / "household.json"
LOCK_FILE = "finance360.lock"


def household_settings(data_dir: Path) -> Settings:
    """The named configuration: what every per-file ``sample`` fixture used."""
    return Settings(data_dir=data_dir, port=8000, git_sha="dev", static_dir=None)


def fold_wal(folder: Path) -> None:
    """Leave one self-contained SQLite file (no -wal/-shm) so a plain file copy is exact."""
    connection = sqlite3.connect(db_path(folder))
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    for suffix in ("-wal", "-shm"):
        Path(str(db_path(folder)) + suffix).unlink(missing_ok=True)


def build_template(folder: Path) -> Path:
    """Start the app for real on a data directory holding only the household, shut it down, and
    leave the result as a template."""
    from support import owner_client

    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(HOUSEHOLD, folder / "household.json")
    with owner_client(create_app(household_settings(folder))):
        pass
    fold_wal(folder)
    return folder


def build_template_without_income_streams(folder: Path, household_template: Path) -> Path:
    """The second named configuration: the household before income streams (``support.
    without_income_streams``: no streams, spending only from the last retirement), made once by
    starting the app on a copy of the first template and applying that helper. The copy's
    ``household.json`` loses its ``income_streams`` entry, so a later start does not load them back
    (the loader runs while there are none)."""
    from support import owner_client, without_income_streams

    copy_template(household_template, folder)
    with owner_client(create_app(household_settings(folder))) as client:
        without_income_streams(client)
    path = folder / "household.json"
    household = json.loads(path.read_text(encoding="utf-8"))
    household.pop("income_streams", None)
    household.pop("leases", None)  # a lease is packaged from a stream: it goes with them
    path.write_text(json.dumps(household, indent=2), encoding="utf-8")
    fold_wal(folder)
    return folder


def copy_template(template: Path, data_dir: Path) -> Path:
    shutil.copytree(template, data_dir, ignore=shutil.ignore_patterns(LOCK_FILE))
    return data_dir


def app_on_copy(template: Path, data_dir: Path) -> FastAPI:
    """A new app (not yet started) on its own copy of the template."""
    return create_app(household_settings(copy_template(template, data_dir)))
