"""``started_household`` (issue #139): an app started on its own copy of a data directory that one
real start-up filled. It must leave the same data as a normal start, and nothing may be shared."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from start_up_template import HOUSEHOLD, app_on_copy, household_settings

from finance360.core.db import db_path
from finance360.main import create_app
from support import TestClient, owner_client, without_income_streams


def _rows(folder: Path) -> dict[str, int]:
    connection = sqlite3.connect(db_path(folder))
    try:
        tables = [
            r[0]
            for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            t: connection.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]  # noqa: S608
            for t in tables
        }
    finally:
        connection.close()


def _files(folder: Path) -> list[str]:
    return sorted(
        p.relative_to(folder).as_posix()
        for p in folder.rglob("*")
        if p.is_file() and not p.name.endswith(("-wal", "-shm", ".lock"))
    )


def test_a_templated_start_leaves_the_same_data_as_a_normal_one(
    tmp_path: Path, started_household: TestClient
) -> None:
    normal = tmp_path / "normal"
    normal.mkdir()
    shutil.copy(HOUSEHOLD, normal / "household.json")
    with owner_client(create_app(household_settings(normal))):
        pass
    templated = started_household.app.state.settings.data_dir  # type: ignore[attr-defined]
    expected = _rows(normal)
    assert expected["account"] > 0
    assert _rows(templated) == expected
    assert _files(templated) == _files(normal)


def test_each_test_has_its_own_copy(
    tmp_path: Path, started_household: TestClient, started_household_template: Path
) -> None:
    before = _rows(started_household_template)
    count = len(started_household.get("/api/instruments").json())
    body = {"name": "Template write probe", "kind": "etf", "currency": "AUD"}
    assert started_household.post("/api/instruments", json=body).status_code == 201
    assert len(started_household.get("/api/instruments").json()) == count + 1
    with owner_client(app_on_copy(started_household_template, tmp_path / "other")) as other:
        assert len(other.get("/api/instruments").json()) == count  # the write is not seen
        other_dir = other.app.state.settings.data_dir  # type: ignore[attr-defined]
    assert db_path(other_dir) != db_path(
        started_household.app.state.settings.data_dir  # type: ignore[attr-defined]
    )
    assert _rows(started_household_template) == before  # and the template itself is untouched


def test_the_household_without_income_streams_equals_the_hand_stripped_one(
    tmp_path: Path, started_household_without_income_streams: TestClient
) -> None:
    """The second template is what ``without_income_streams`` leaves on a normal start: the same
    rows in every table, no streams, the same spending phases, and a start does not load
    them back."""
    by_hand = tmp_path / "by-hand"
    by_hand.mkdir()
    shutil.copy(HOUSEHOLD, by_hand / "household.json")
    with owner_client(create_app(household_settings(by_hand))) as client:
        without_income_streams(client)
        phases = client.get("/api/spending-phases").json()
        scenarios = [s["name"] for s in client.get("/api/scenarios").json()]
    templated = started_household_without_income_streams
    folder = templated.app.state.settings.data_dir  # type: ignore[attr-defined]
    assert _rows(folder) == _rows(by_hand)
    assert templated.get("/api/income-streams").json() == []
    assert templated.get("/api/spending-phases").json() == phases
    assert [s["name"] for s in templated.get("/api/scenarios").json()] == scenarios
