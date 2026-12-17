"""Authoring a profile for a lessor's layout over ``/mcp`` (ADR-0027, ADR-0037, issue #192): the
lease form is a listed Fill target, a drafted profile for it reads the synthetic lease schedule and
quote PDFs, and proposing it stores an inactive Proposed profile. Against a real temporary SQLite
database and the synthetic household; every lessor, document and figure is invented."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from test_mcp_documents import DOCUMENTS, add, call, row_counts

from finance360.capabilities.auth import logins, tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.core.models.document_profile import DocumentProfile
from support import TestClient

pytestmark = pytest.mark.usefixtures("fast_hash")

KEY = "another-lessor-lease-layout"


@pytest.fixture
def token(started_household: TestClient) -> str:
    now = utcnow()
    with started_household.app.state.session_factory.begin() as s:  # type: ignore[attr-defined]
        login = logins.create_login(s, "synthetic-test-passphrase", now=now, event=None)
        _, secret = tokens.create(s, login.id, "Sample laptop", None, now=now)
    return secret


def draft(client: TestClient, token: str) -> dict[str, Any]:
    """A lessor's layout as an agent would draft it: the shipped profile's worked example under its
    own key, for a lessor that prints no running costs or taxable value."""
    listed = call(client, token, "list_profiles")["profiles"]
    shipped = next(p for p in listed if p["key"] == "novated-lease-schedule")["example"]
    keep = [f for f in shipped["fields"] if f["key"] not in ("running_costs", "taxable_value")]
    return {**shipped, "key": KEY, "title": "Another lessor's schedule", "fields": keep}


def test_the_lease_form_is_a_listed_fill_target_and_a_drafted_profile_reads_the_schedule_and_quote(
    started_household: TestClient, token: str
) -> None:
    targets = {t["key"]: t for t in call(started_household, token, "list_fill_targets")["targets"]}
    lease = targets["projection.lease"]
    assert {(f["key"], f["type"]) for f in lease["fields"]} == {
        ("frequency", "text"),
        ("payment", "money"),
        ("pre_tax_portion", "money"),
        ("post_tax_portion", "money"),
        ("running_costs", "money"),
        ("residual", "money"),
        ("taxable_value", "money"),
        ("start_on", "date"),
        ("end_on", "date"),
    }
    assert lease["row_groups"] == []
    profile = draft(started_household, token)
    for name, payment, residual, start in (
        ("lease_schedule_sample.pdf", "423.08", "21500.00", "2024-11-25"),
        ("lease_quote_sample.pdf", "380.00", "18000.00", "2027-02-01"),
    ):
        doc = add(started_household, name, (DOCUMENTS / name).read_bytes(), "application/pdf")
        out = call(started_household, token, "test_profile", profile=profile, document_id=doc)
        assert (out["outcome"], out["acceptable"], out["profile_key"]) == ("ok", True, KEY)
        assert out["also_claimed_by"] == ["novated-lease-schedule"]  # the shipped one claims it too
        found = {f["key"]: f["value"] for f in out["found"]}
        assert found["payment"] == payment and found["residual"] == residual
        assert found["start_on"] == start
        assert {"running_costs", "taxable_value"}.isdisjoint(found)  # this layout omits them
        assert out["not_found"] == []


def test_proposing_it_stores_an_inactive_proposed_profile_and_writes_nothing_else(
    started_household: TestClient, token: str
) -> None:
    name = "lease_schedule_sample.pdf"
    doc = add(started_household, name, (DOCUMENTS / name).read_bytes(), "application/pdf")
    profile = draft(started_household, token)
    before = row_counts(started_household)
    out = call(started_household, token, "propose_profile", profile=profile, document_id=doc)
    assert (out["proposed"], out["active"], out["status"], out["outcome"]) == (
        True,
        False,
        "proposed",
        "ok",
    )
    with started_household.app.state.session_factory() as s:  # type: ignore[attr-defined]
        [row] = s.scalars(select(DocumentProfile).where(DocumentProfile.key == KEY))
        assert (row.target, row.source) == ("projection.lease", "mcp")
        assert row.activated_at is None and row.ended_at is None  # inactive: nothing reads with it
    after = row_counts(started_household)
    changed = {t for t in after if after[t] != before[t]}
    assert "document_profile" in changed
    assert not changed & {"obligation", "obligation_lease", "valuation"}  # no figure written
