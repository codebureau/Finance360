"""The Household target allocation and the concentration threshold against a real migrated
temporary SQLite (integration): the replace-as-a-whole write, its audit trail, and that a rejected
write changes nothing (ADR-0030 section 9)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.household.service import ensure_household
from finance360.capabilities.lookthrough import target
from finance360.core.audit import AuditContext
from finance360.core.errors import ValidationError
from finance360.core.exposure_vocab import seed_exposure_vocab
from finance360.core.models.audit import AuditEvent

CTX = AuditContext("owner", "owner", "api")


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> sessionmaker[Session]:
    with session_factory.begin() as s:
        seed_exposure_vocab(s)
        ensure_household(s)
    return session_factory


def _events(factory: sessionmaker[Session], entity: str) -> list[AuditEvent]:
    with factory() as s:
        query = select(AuditEvent).where(AuditEvent.entity_type == entity).order_by(AuditEvent.id)
        return list(s.scalars(query))


def test_a_target_is_replaced_as_a_whole_in_seed_order_and_each_change_is_audited(
    factory: sessionmaker[Session],
) -> None:
    with factory.begin() as s:
        assert target.get_target(s) == ()
        target.set_target(s, CTX, [("cash", "40"), ("australian_shares", "60")])
    with factory() as s:
        assert target.get_target(s) == (("australian_shares", 600_000), ("cash", 400_000))
    with factory.begin() as s:
        target.set_target(s, CTX, [("international_shares", "100")])
        target.set_target(s, CTX, [("international_shares", "100")])  # unchanged: no event
    with factory.begin() as s:
        assert target.get_target(s) == (("international_shares", 1_000_000),)
        target.set_target(s, CTX, [])
    with factory() as s:
        assert target.get_target(s) == ()
    events = _events(factory, "target_allocation")
    assert [(e.action, e.summary) for e in events] == [
        ("create", "Set the target allocation"),
        ("update", "Changed the target allocation"),
        ("delete", "Cleared the target allocation"),
    ]
    assert events[1].before == {
        "dimension": "asset_class",
        "percent": {"australian_shares": "60", "cash": "40"},
    }
    assert events[1].after == {
        "dimension": "asset_class",
        "percent": {"international_shares": "100"},
    }


def test_a_rejected_target_changes_nothing_and_writes_no_audit(
    factory: sessionmaker[Session],
) -> None:
    with factory.begin() as s:
        target.set_target(s, CTX, [("cash", "100")])
    with factory() as s, pytest.raises(ValidationError):
        target.set_target(s, CTX, [("cash", "50"), ("fixed_income", "49.9999")])
    with factory() as s, pytest.raises(ValidationError) as other:
        target.set_target(s, CTX, [("cash", "100")], dimension="region")
    assert [e.field for e in other.value.errors] == ["dimension"]
    with factory() as s:
        assert target.get_target(s) == (("cash", 1_000_000),)
    assert len(_events(factory, "target_allocation")) == 1


def test_the_threshold_shows_the_default_until_set_and_a_reset_returns_to_it(
    factory: sessionmaker[Session],
) -> None:
    with factory() as s:
        assert target.concentration_threshold(s) == target.Threshold(250_000, True)
    with factory.begin() as s:
        assert target.set_concentration_threshold(s, CTX, "20.5") == target.Threshold(
            205_000, False
        )
    with factory.begin() as s:
        assert target.set_concentration_threshold(s, CTX, "") == target.Threshold(250_000, True)
    assert [e.summary for e in _events(factory, "household")] == [
        "Changed the concentration threshold from the default to 20.5%",
        "Changed the concentration threshold from 20.5% to the default",
    ]


@pytest.mark.parametrize("bad", ["0", "100.5", "-1", "abc", "20.00001"])
def test_a_bad_threshold_is_rejected_and_leaves_it_unchanged(
    factory: sessionmaker[Session], bad: str
) -> None:
    with factory() as s, pytest.raises(ValidationError) as caught:
        target.set_concentration_threshold(s, CTX, bad)
    assert [e.field for e in caught.value.errors] == ["percent"]
    with factory() as s:
        assert target.concentration_threshold(s).is_default
