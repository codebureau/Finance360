"""The synthetic household's committed Imports, loaded once at first run (a fixture loader).

Reads ``committed_imports`` from ``<data_dir>/household.json``: each entry names a ``file``
(relative to the data directory, under ``imports/``) and the ``account`` it belongs to. Each is
staged and committed through the same services the Imports screen uses, so audit, Coverage and
supersession apply. It runs only while there is no Import at all, so an owner's own Imports are
never touched and a later start never repeats it.

Most synthetic export files are deliberately left uncommitted (the review walk-throughs stage and
commit them by hand, and the golden Position totals depend on that). Only a file that has to have a
visible effect before any hand step is listed: today the super transactions export, so the
Division 293 prediction shows its year-to-date figure.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finance360.capabilities.imports import commit, service
from finance360.core.audit import AuditContext
from finance360.core.models.account import Account
from finance360.core.models.imports import Import

FIXTURE_FILENAME = "household.json"
FIXTURE_CONTEXT = AuditContext("system", "fixture", "fixture")


def load_fixture_imports(session: Session, data_dir: Path) -> int:
    """Stage and commit the fixture's listed Imports, once, while there are none."""
    path = data_dir / FIXTURE_FILENAME
    if not path.is_file() or session.scalar(select(func.count()).select_from(Import)):
        return 0
    entries = json.loads(path.read_text(encoding="utf-8")).get("committed_imports", [])
    by_name = {a.name: a.id for a in session.scalars(select(Account))}
    count = 0
    for entry in entries:
        account_id = by_name.get(entry["account"])
        file = data_dir / entry["file"]
        if account_id is None or not file.is_file():
            continue
        staged = service.stage(session, FIXTURE_CONTEXT, file.read_bytes(), file.name, account_id)
        commit.commit(session, FIXTURE_CONTEXT, staged.import_.id)
        count += 1
    return count
