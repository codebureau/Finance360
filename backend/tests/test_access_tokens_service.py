"""The Access token service against a real temporary SQLite database (ADR-0027 section 3): the
lifecycle in the database, expiry and revocation checked on every call, and the audit rows."""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.auth import logins, tokens
from finance360.core.errors import NotFoundError, ValidationError
from finance360.core.models.access_token import SCOPE_PROFILES, AccessToken
from finance360.core.models.auth import AuthEvent

pytestmark = pytest.mark.usefixtures("fast_hash")

NOW = datetime(2026, 11, 30, 9, 0, 0)


@pytest.fixture
def login_id(session_factory: sessionmaker[Session]) -> int:
    with session_factory.begin() as s:
        return logins.create_login(s, "synthetic-test-passphrase", now=NOW, event=None).id


def test_a_created_token_authenticates_until_it_expires(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, token = tokens.create(s, login_id, "  Sample laptop ", 10, now=NOW)
        assert row.label == "Sample laptop"
    expiry = NOW + timedelta(days=10)
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, expiry - timedelta(seconds=1)) is not None
        assert tokens.authenticate(s, token, expiry) is None  # expired at the instant
        assert tokens.authenticate(s, token, expiry + timedelta(days=1)) is None


def test_a_wrong_or_truncated_token_never_authenticates(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        _, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
    with session_factory.begin() as s:
        for wrong in ("", "f360_", token[:-1], token + "x", token.upper(), "f360_" + "a" * 43):
            assert tokens.authenticate(s, wrong, NOW) is None, wrong
        assert tokens.authenticate(s, token, NOW) is not None


def test_revocation_is_checked_on_every_call(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
        token_id = row.id
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, NOW) is not None
        tokens.revoke(s, token_id, login_id, now=NOW)
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, NOW) is None
        stored = s.get(AccessToken, token_id)
        assert stored is not None and stored.revoked_at == NOW


def test_a_token_without_the_scope_does_not_authenticate_for_it(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        _, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, NOW, SCOPE_PROFILES) is not None
        assert tokens.authenticate(s, token, NOW, "mcp:household") is None


def test_the_stored_and_offered_hashes_are_compared_in_constant_time(
    session_factory: sessionmaker[Session], login_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    with session_factory.begin() as s:
        _, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
    compared: list[tuple[str, str]] = []
    real = hmac.compare_digest

    def recording(a: str, b: str) -> bool:
        compared.append((a, b))
        return real(a, b)

    monkeypatch.setattr(tokens.hmac, "compare_digest", recording)
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, NOW) is not None
    assert compared == [(tokens.hash_token(token),) * 2]


def test_last_use_is_touched_at_most_once_a_minute(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
        token_id = row.id
        assert row.last_used_at is None
    for moment, expected in (
        (NOW, NOW),
        (NOW + timedelta(seconds=30), NOW),
        (NOW + timedelta(seconds=61), NOW + timedelta(seconds=61)),
    ):
        with session_factory.begin() as s:
            assert tokens.authenticate(s, token, moment) is not None
        with session_factory() as s:
            stored = s.get(AccessToken, token_id)
            assert stored is not None and stored.last_used_at == expected


def test_a_refused_call_changes_nothing(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, token = tokens.create(s, login_id, "Sample laptop", None, now=NOW)
        tokens.revoke(s, row.id, login_id, now=NOW)
    with session_factory.begin() as s:
        assert tokens.authenticate(s, token, NOW + timedelta(minutes=5)) is None
    with session_factory() as s:
        stored = s.scalars(select(AccessToken)).one()
        assert stored.last_used_at is None


def test_two_tokens_never_share_a_hash(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, _ = tokens.create(s, login_id, "First", None, now=NOW)
        duplicate = AccessToken(
            label="Copy",
            token_hash=row.token_hash,
            prefix=row.prefix,
            scopes=[SCOPE_PROFILES],
            login_id=login_id,
            created_at=NOW,
            expires_at=NOW + timedelta(days=1),
        )
        s.add(duplicate)
        with pytest.raises(IntegrityError):
            s.flush()


def test_a_bad_request_is_refused_and_leaves_no_token_or_event(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        for label, days in (("", None), ("ok", 0), ("ok", 366), ("x" * 81, 5)):
            with pytest.raises(ValidationError):
                tokens.create(s, login_id, label, days, now=NOW)
        with pytest.raises(NotFoundError):
            tokens.revoke(s, 99, login_id, now=NOW)
    with session_factory() as s:
        assert s.scalars(select(AccessToken)).all() == []
        assert [e.kind for e in s.scalars(select(AuthEvent))] == []


def test_the_audit_rows_carry_ids_and_counts_and_never_the_token(
    session_factory: sessionmaker[Session], login_id: int
) -> None:
    with session_factory.begin() as s:
        row, token = tokens.create(s, login_id, "Sample laptop", 30, now=NOW)
        tokens.record_call(
            s, row.id, login_id, "list_profiles", now=NOW, detail={"outcome": "ok", "count": 2}
        )
        tokens.revoke(s, row.id, login_id, now=NOW)
    with session_factory() as s:
        events = list(s.scalars(select(AuthEvent).order_by(AuthEvent.id)))
    assert [(e.kind, e.detail) for e in events] == [
        ("token_created", {"token_id": 1, "scopes": ["mcp:profiles"], "days": 30}),
        ("mcp_call", {"token_id": 1, "tool": "list_profiles", "outcome": "ok", "count": 2}),
        ("token_revoked", {"token_id": 1}),
    ]
    assert all(token not in str(e.detail) for e in events)
