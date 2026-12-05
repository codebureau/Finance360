"""Division 293 reads the year-to-date concessional contributions from committed Imports of a
super transactions export (#155, ADR-0036), end to end on the synthetic household.

The fixture commits the invented super export for Sample Super Fund (Alex) at first run: three
employer contributions of 1,650.00 and a salary sacrifice of 500.00 between 1 July and 5 October
2026 (FY 2026-27), and a Division 293 payment of 1,200.00 released. The selection itself is unit
tested in ``test_imported_contributions.py``; here: the loader and the prediction (integration), and
the response and the order of sources (API).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from start_up_template import app_on_copy

from support import TestClient, owner_client

REPO = Path(__file__).resolve().parents[2]
IMPORTS = REPO / "fixtures" / "sample_household" / "imports"
ALEX, JORDAN = 1, 2
FY_NOW, FY_LAST = 2027, 2026
OCTET = {"Content-Type": "application/octet-stream"}


def estimate(client: TestClient, fy: int) -> dict[str, Any]:
    res = client.post(
        "/api/tax/estimate",
        json={"financial_year": fy, "dependants": 0, "member_ids": [ALEX, JORDAN]},
    )
    assert res.status_code == 200, res.text
    return dict(res.json()["division_293"])


def start_year(client: TestClient, fy: int) -> None:
    """ "Start from" last year's figures on Rule figures: the Rule pack holds no tax figures for the
    current financial year until the owner captures or carries them, and an estimate refuses
    without them."""
    res = client.post("/api/rule-figures/carry", json={"financial_year": fy})
    assert res.status_code == 200, res.text


def member(data: dict[str, Any], member_id: int) -> dict[str, Any]:
    return next(m for m in data["members"] if m["member_id"] == member_id)


def commit_csv(client: TestClient, account: str, *rows: str) -> dict[str, Any]:
    """Stage and commit an invented super export (layout A) for the named Account."""
    [found] = [a for a in client.get("/api/accounts").json() if a["name"] == account]
    content = ("\n".join(["Date,Description,Type,Amount", *rows]) + "\n").encode()
    staged = client.post(
        "/api/imports",
        content=content,
        headers=OCTET,
        params={"account_id": found["id"], "file_name": "invented-super.csv"},
    )
    assert staged.status_code in (200, 201), staged.text
    done = client.post(f"/api/imports/{staged.json()['id']}/commit")
    assert done.status_code == 200, done.text
    return dict(done.json())


def test_the_committed_fixture_import_reaches_the_prediction(
    started_household_template: Path, tmp_path: Path
) -> None:
    data = tmp_path / "data"
    shutil.copytree(started_household_template, data, ignore=shutil.ignore_patterns("*.lock"))
    shutil.copytree(IMPORTS, data / "imports")  # the files the fixture lists are now present
    with owner_client(app_on_copy(data, tmp_path / "second")) as client:
        start_year(client, FY_NOW)
        alex = member(estimate(client, FY_NOW), ALEX)
        assert (alex["contributions_source"], alex["received"]) == (
            "imported_transactions",
            "5450.00",  # 3 x 1,650.00 employer + 500.00 salary sacrifice; a release is not one
        )
        [line] = [
            i
            for i in alex["inputs"]
            if i["label"].startswith("Concessional contributions received")
        ]
        assert line["label"] == (
            "Concessional contributions received, year to date: Sample Super Fund"
        )
        assert line["amount"] == "5450.00"
        assert (
            "layout-a.csv" in line["source"]
            and "Coverage 5 Jul 2026 to 5 Oct 2026" in line["source"]
        )
        assert any(
            "year to date" in n and "5 Oct 2026" in n and "not a full-year" in n
            for n in alex["notes"]
        )
        assert any(
            "already released from super this year: 1200.00" in n and "not taken off" in n
            for n in alex["notes"]
        )


def test_the_response_carries_the_new_source_and_the_plain_notes(
    started_household: TestClient,
) -> None:
    commit_csv(
        started_household,
        "Sample Super Fund",
        "2026-08-31,Invented employer super,Employer contribution,1650.00",
        "2026-09-30,Invented employer super,Employer contribution,1650.00",
    )
    start_year(started_household, FY_NOW)
    alex = member(estimate(started_household, FY_NOW), ALEX)
    assert (alex["contributions_source"], alex["received"]) == ("imported_transactions", "3300.00")


def test_without_an_import_for_the_year_the_current_source_is_used_and_the_note_says_so(
    started_household: TestClient,
) -> None:
    jordan = member(estimate(started_household, FY_LAST), JORDAN)
    assert jordan["contributions_source"] == "income_statement"
    assert any(
        "No committed Import of super transactions" in n and "FY 2025-26" in n
        for n in jordan["notes"]
    )


def test_a_super_statement_beats_an_import_and_they_are_not_added(
    started_household: TestClient,
) -> None:
    commit_csv(
        started_household,
        "Sample Super Fund",
        "2026-03-31,Invented employer super,Employer contribution,999.00",
    )
    alex = member(estimate(started_household, FY_LAST), ALEX)
    assert (alex["contributions_source"], alex["received"]) == ("statement", "14400.00")


def test_an_import_beats_an_income_statement_and_they_are_not_added(
    started_household: TestClient,
) -> None:
    before = member(estimate(started_household, FY_LAST), JORDAN)
    assert before["contributions_source"] == "income_statement"  # 12,000.00
    commit_csv(
        started_household,
        "Dormant super fund (Sample Super)",
        "2026-02-28,Invented employer super,Employer contribution,2500.00",
        "2026-05-31,Invented employer super,Employer contribution,2500.00",
    )
    after = member(estimate(started_household, FY_LAST), JORDAN)
    assert (after["contributions_source"], after["received"]) == (
        "imported_transactions",
        "5000.00",
    )


@pytest.mark.parametrize("fy", [FY_LAST])
def test_a_superseded_contribution_is_not_counted(started_household: TestClient, fy: int) -> None:
    commit_csv(
        started_household,
        "Dormant super fund (Sample Super)",
        "2026-02-28,Invented employer super,Employer contribution,2500.00",
        "2026-05-31,Invented employer super,Employer contribution,2500.00",
    )
    # A corrected export for the same period drops the May row: the old row is superseded.
    commit_csv(
        started_household,
        "Dormant super fund (Sample Super)",
        "2026-02-28,Invented employer super,Employer contribution,2500.00",
        "2026-05-31,Invented zero marker,Rebalance,0.00",
    )
    jordan = member(estimate(started_household, fy), JORDAN)
    assert (jordan["contributions_source"], jordan["received"]) == (
        "imported_transactions",
        "2500.00",
    )
