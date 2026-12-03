"""Golden test: the committed synthetic super statement PDF reads to an exact row list
(ADR-0034 section 10). The values are invented (``scripts/make_super_statement_fixtures.py``); the
test never regenerates the PDF, so CI needs no browser."""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from finance360.capabilities.documents import loader, registry, service
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.model import lines_of
from finance360.capabilities.documents.profile import Profile, load_profile
from finance360.core.money import Money
from support import register_super_statement_target

ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = ROOT / "fixtures" / "sample_household" / "documents"
PDF = DOCUMENTS / "super_statement_sample.pdf"
PDF_DIFFERS = DOCUMENTS / "super_statement_sample_sum_differs.pdf"
PROFILE_FILE = DOCUMENTS / "super_statement_sample_profile.json"
TARGET = "position.super_statement"


@pytest.fixture
def profile() -> Iterator[Profile]:
    register_super_statement_target()
    loaded = load_profile(json.loads(PROFILE_FILE.read_text(encoding="utf-8")))
    registry.register(loaded)
    yield loaded
    registry.unregister(loaded.key)
    registry.unregister_target(TARGET)


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


#: Every row the sample statement states: (name, units, unit price, value), exactly.
EXPECTED = [
    ("Sample Growth Option", Decimal("12500.250000"), Decimal("2.480000"), aud(3_100_062)),
    ("Sample Balanced Option", Decimal("20000.000000"), Decimal("1.750000"), aud(3_500_000)),
    ("Sample High Growth Option", Decimal("8000.500000"), Decimal("3.200000"), aud(2_560_160)),
    ("Sample Conservative Option", Decimal("10000.000000"), Decimal("2.569778"), aud(2_569_778)),
]


def test_the_pdf_reads_to_its_exact_rows_with_pages(profile: Profile) -> None:
    reading = service.read_pdf(PDF.read_bytes(), TARGET)
    assert reading.outcome == r.OK
    assert (reading.profile_key, reading.profile_version) == (profile.key, 1)
    [table] = reading.tables
    assert (table.key, table.status, table.required) == ("options", r.TABLE_READ, True)
    # The wrapped note under the options (two lines, no figure) is skipped, not read as a row.
    assert (table.skipped_lines, table.crosses_page) == (2, False)
    got = [tuple(c.value for c in row.cells) for row in table.rows]
    assert got == EXPECTED
    assert [row.page for row in table.rows] == [1, 1, 1, 1]
    # The trailing "Future strategy %" column is read past: it makes no cell.
    assert [c.key for c in table.rows[0].cells] == ["name", "units", "unit_price", "value"]
    assert all(c.found and c.box is not None for row in table.rows for c in row.cells)
    # The cell's box is the extent of its words, on the page: right-aligned figures sit right of
    # the names, and each row is below the one before.
    boxes = [row.cells[3].box for row in table.rows]
    assert all(b is not None and b.x1 > b.x0 for b in boxes)
    tops = [b.top for b in boxes if b is not None]
    assert tops == sorted(tops)


#: Every figure the sample statement states, exactly: the balance roll, the outflow breakdown (fees
#: taken inside the investment are stated but not part of its sum) and contributions received.
EXPECTED_FIGURES = {
    "period": 2026,
    "opening": aud(10_000_000),
    "contributions_in": aud(1_200_000),
    "investment_returns": aud(670_250),
    "withdrawals": aud(140_250),
    "closing": aud(11_730_000),
    "contributions_tax": aud(90_000),
    "fees_before_rebate": aud(45_000),
    "rebate": aud(6_750),
    "fees_inside_investment": aud(52_000),
    "insurance_premiums": aud(12_000),
    "concessional_received": aud(600_000),
    "non_concessional_received": aud(600_000),
}


def test_the_labelled_figures_and_checks_around_the_table(profile: Profile) -> None:
    reading = service.read_pdf(PDF.read_bytes(), TARGET)
    found = {f.key: f.value for f in reading.found}
    assert found == EXPECTED_FIGURES
    assert reading.not_found == ()
    roll, outflows = [c for c in reading.checks if c.kind == "sum"]
    assert (roll.status, roll.fields) == (
        r.AGREE,
        ("closing", "opening", "contributions_in", "investment_returns", "withdrawals"),
    )
    # The outflow parts, the rebate subtracting, equal withdrawals; fees inside the investment are
    # not in the sum.
    assert (outflows.status, outflows.fields) == (
        r.AGREE,
        ("withdrawals", "contributions_tax", "fees_before_rebate", "insurance_premiums", "rebate"),
    )
    rows = next(c for c in reading.checks if c.kind == "rows")
    assert (rows.status, rows.residual, rows.tolerance, rows.unit) == (r.AGREE, 0, 4, "minor")
    assert sum(row.cells[3].value.amount_minor for row in reading.tables[0].rows) == 11_730_000  # type: ignore[union-attr]


def test_the_second_statement_differs_in_one_sum_and_only_that_one(profile: Profile) -> None:
    """The tick flow's file: insurance premiums are 150.00, so the outflow parts are 30.00 over
    withdrawals. The roll and the options still agree; every figure is still read."""
    reading = service.read_pdf(PDF_DIFFERS.read_bytes(), TARGET)
    assert reading.outcome == r.WARNINGS
    found = {f.key: f.value for f in reading.found}
    assert found == {**EXPECTED_FIGURES, "insurance_premiums": aud(15_000)}
    statuses = [(c.kind, c.fields[0], c.status) for c in reading.checks]
    assert statuses == [
        ("sum", "closing", r.AGREE),
        ("sum", "withdrawals", r.DISAGREE),
        ("rows", "closing", r.AGREE),
        ("target", "opening", r.AGREE),  # the form's own roll check
        ("target", "withdrawals", r.DISAGREE),  # and its outflow check, which also disagrees
    ]
    assert [row.cells[3].value for row in reading.tables[0].rows] == [v for *_, v in EXPECTED]


def test_the_same_statement_as_pasted_text_never_guesses_the_table(profile: Profile) -> None:
    words = loader.load_pdf(PDF.read_bytes())
    pasted = "\n".join(
        " ".join(w.text for w in line.words) for page in words.pages for line in lines_of(page)
    )
    reading = service.read_text(pasted, TARGET)
    [table] = reading.tables
    assert (table.status, table.reason, table.rows) == (r.TABLE_NOT_FOUND, r.NO_POSITIONS, ())
    assert reading.outcome == r.NEEDS_REPAIR
    # The labelled figures are still read: only what needs positions is left alone.
    assert {f.key for f in reading.found} >= {"closing", "opening"}
