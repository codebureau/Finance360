"""Access token logic on in-memory inputs: no database, no app (ADR-0027 sections 2 and 3).

Token generation and hashing, expiry arithmetic, the scope check, the rate limiter, the bearer
header, the SDK's host settings, and the shaping of each tool's output from in-memory Fill targets
and profiles. Everything here is invented.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.auth import tokens
from finance360.capabilities.auth.ratelimit import MCP_CALLS_PER_WINDOW, MCP_WINDOW, RateLimiter
from finance360.capabilities.documents import service as documents
from finance360.capabilities.documents.profile import load_profile
from finance360.capabilities.documents.target import (
    FillTarget,
    RowCheck,
    RowGroup,
    TargetColumn,
    TargetField,
)
from finance360.core.models.access_token import SCOPE_PROFILES, AccessToken
from finance360.mcp import tools
from finance360.mcp.guard import bearer_token
from finance360.mcp.server import transport_security

NOW = datetime(2026, 11, 30, 9, 0, 0)


def row(**overrides: object) -> AccessToken:
    values: dict[str, object] = {
        "label": "Sample laptop",
        "token_hash": tokens.hash_token("f360_x"),
        "prefix": "f360_x",
        "scopes": [SCOPE_PROFILES],
        "login_id": 1,
        "created_at": NOW,
        "expires_at": NOW + timedelta(days=90),
        "revoked_at": None,
        "last_used_at": None,
    }
    return AccessToken(**{**values, **overrides})


# --- generation and hashing ------------------------------------------------------------------


def test_a_token_has_the_marker_and_256_random_bits() -> None:
    token = tokens.generate()
    assert token.startswith("f360_")
    assert len(token) - len("f360_") >= 43  # 32 random bytes, url-safe base64 without padding
    assert tokens.generate() != token


def test_the_stored_hash_is_the_sha256_of_the_token_and_never_the_token() -> None:
    token = "f360_synthetic-token-for-a-hash-test"  # noqa: S105
    digest = tokens.hash_token(token)
    assert digest == hashlib.sha256(token.encode()).hexdigest()
    assert len(digest) == 64 and token not in digest


@given(st.text(min_size=1, max_size=80), st.text(min_size=1, max_size=80))
def test_different_tokens_have_different_hashes(a: str, b: str) -> None:
    assert (tokens.hash_token(a) == tokens.hash_token(b)) == (a == b)


# --- expiry and scope ------------------------------------------------------------------------


@given(st.integers(min_value=1, max_value=tokens.MAX_DAYS))
def test_expiry_is_exactly_the_chosen_days_after_creation(days: int) -> None:
    assert tokens.expires_at(NOW, days) - NOW == timedelta(days=days)


def test_the_defaults_are_ninety_days_and_the_maximum_is_a_year() -> None:
    assert tokens.DEFAULT_DAYS == 90
    assert tokens.MAX_DAYS == 365


def test_a_live_token_with_the_scope_is_usable() -> None:
    assert tokens.is_usable(row(), NOW, SCOPE_PROFILES)


def test_a_token_is_refused_at_its_expiry_instant_and_after() -> None:
    token = row(expires_at=NOW + timedelta(days=1))
    assert tokens.is_usable(token, NOW + timedelta(days=1, seconds=-1), SCOPE_PROFILES)
    assert not tokens.is_usable(token, NOW + timedelta(days=1), SCOPE_PROFILES)
    assert not tokens.is_usable(token, NOW + timedelta(days=2), SCOPE_PROFILES)


def test_a_revoked_token_is_refused() -> None:
    assert not tokens.is_usable(row(revoked_at=NOW), NOW, SCOPE_PROFILES)


def test_a_token_without_the_scope_is_refused() -> None:
    assert not tokens.is_usable(row(scopes=["mcp:other"]), NOW, SCOPE_PROFILES)
    assert not tokens.is_usable(row(scopes=[]), NOW, SCOPE_PROFILES)


# --- the rate limit --------------------------------------------------------------------------


def test_the_limit_is_a_named_modest_constant() -> None:
    assert MCP_CALLS_PER_WINDOW == 60
    assert MCP_WINDOW == timedelta(minutes=1)


def test_calls_over_the_limit_in_the_window_are_refused_then_recover() -> None:
    limiter = RateLimiter(limit=3, window=timedelta(seconds=10))
    assert [limiter.allow(1, t) for t in (0.0, 1.0, 2.0)] == [True, True, True]
    assert limiter.allow(1, 3.0) is False
    assert limiter.retry_after(1, 3.0) == 8  # the call at 0.0 leaves the window at 10.0
    assert limiter.allow(1, 10.5) is True  # the first call has aged out


def test_each_token_has_its_own_budget() -> None:
    limiter = RateLimiter(limit=1, window=timedelta(seconds=10))
    assert limiter.allow(1, 0.0) and not limiter.allow(1, 1.0)
    assert limiter.allow(2, 1.0)


@given(
    st.lists(st.floats(min_value=0, max_value=60, allow_nan=False), min_size=0, max_size=200),
    st.integers(min_value=1, max_value=10),
)
def test_no_window_ever_holds_more_calls_than_the_limit(times: list[float], limit: int) -> None:
    limiter = RateLimiter(limit=limit, window=timedelta(seconds=5))
    allowed = [t for t in sorted(times) if limiter.allow(1, t)]
    for i, start in enumerate(allowed):
        in_window = [t for t in allowed[i:] if t < start + 5]
        assert len(in_window) <= limit


# --- the bearer header -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Bearer f360_abc", "f360_abc"),
        ("bearer f360_abc", "f360_abc"),
        ("Bearer   f360_abc  ", "f360_abc"),
        (None, None),
        ("", None),
        ("Bearer", None),
        ("Bearer ", None),
        ("Basic f360_abc", None),
        ("f360_abc", None),
    ],
)
def test_the_bearer_token_is_read_from_the_header(header: str | None, expected: str | None) -> None:
    assert bearer_token(header) == expected


# --- the SDK's host protection comes from the allowed hosts ----------------------------------


def test_the_sdk_allows_the_same_hosts_as_the_app_with_any_port_for_a_portless_entry() -> None:
    settings = transport_security(["localhost", "192.0.2.10:8443"])
    assert settings.enable_dns_rebinding_protection is True
    assert settings.allowed_hosts == ["localhost", "localhost:*", "192.0.2.10:8443"]
    assert "https://localhost" in settings.allowed_origins
    assert "http://192.0.2.10:8443" in settings.allowed_origins
    assert "https://192.0.2.10" not in settings.allowed_origins  # a port-bound entry stays bound


# --- tool output from in-memory targets and profiles -----------------------------------------

TARGET = FillTarget(
    key="sample.form",
    title="Sample form",
    fields=(TargetField("period", "fy"), TargetField("closing", "money")),
    has_period=True,
    link_kind="sample",
    row_groups=(
        RowGroup(
            "lines",
            "Lines",
            (
                TargetColumn("name", "text", required=True, vocabulary=(("alpha", "Alpha"),)),
                TargetColumn("units", "decimal", scale=4),
                TargetColumn("value", "money", required=True),
            ),
            (
                RowCheck("sum_to_field", "value", 1, "minor", per_row=True, field="closing"),
                RowCheck("sum_to_value", "value", 10, "ppm", value=1_000_000),
            ),
        ),
    ),
)

PROFILE_JSON = {
    "key": "sample-statement",
    "version": 2,
    "title": "Sample statement",
    "target": "sample.form",
    "claim": ["Sample Fund Statement"],
    "fields": [
        {"key": "closing", "type": "money", "labels": ["Closing balance"], "pair": "same_row"}
    ],
}


def test_a_target_is_shaped_with_field_and_row_column_keys_and_types() -> None:
    assert tools.target_out(TARGET) == {
        "key": "sample.form",
        "title": "Sample form",
        "has_period": True,
        "fields": [{"key": "period", "type": "fy"}, {"key": "closing", "type": "money"}],
        "row_groups": [
            {
                "key": "lines",
                "title": "Lines",
                "columns": [
                    {
                        "key": "name",
                        "type": "text",
                        "required": True,
                        "vocabulary": [{"key": "alpha", "name": "Alpha"}],
                    },
                    {"key": "units", "type": "decimal", "required": False, "scale": 4},
                    {"key": "value", "type": "money", "required": True},
                ],
                "checks": [
                    {
                        "kind": "sum_to_field",
                        "column": "value",
                        "tolerance": 1,
                        "unit": "minor",
                        "per_row": True,
                        "field": "closing",
                    },
                    {
                        "kind": "sum_to_value",
                        "column": "value",
                        "tolerance": 10,
                        "unit": "ppm",
                        "per_row": False,
                        "value": 1_000_000,
                    },
                ],
            }
        ],
    }


def test_a_target_with_no_row_groups_shapes_an_empty_list() -> None:
    plain = FillTarget("sample.plain", "Plain", (TargetField("a", "text"),), False, "sample")
    assert tools.target_out(plain)["row_groups"] == []


def test_fill_targets_out_lists_every_target_given() -> None:
    assert [t["key"] for t in tools.fill_targets_out([TARGET])["targets"]] == ["sample.form"]
    assert tools.fill_targets_out([]) == {"targets": []}


def test_a_shipped_profile_carries_its_json_as_a_worked_example_and_a_saved_one_does_not() -> None:
    profile = load_profile(PROFILE_JSON)
    shipped = tools.shipped_entry(profile)
    saved = tools.ProfileEntry(7, "sample-statement", 3, "sample.form", "mcp", "proposed", ("A",))
    out = tools.profiles_out([shipped, saved])["profiles"]
    assert out[0]["source"] == "shipped" and out[0]["status"] == "shipped"
    assert out[0]["id"] is None
    assert out[0]["claim"] == ["Sample Fund Statement"]
    assert out[0]["example"] == documents.to_json(profile)
    assert out[1] == {
        "id": 7,
        "key": "sample-statement",
        "version": 3,
        "target": "sample.form",
        "source": "mcp",
        "status": "proposed",
        "claim": ["A"],
    }


def test_the_profile_schema_is_a_copy_with_the_closed_vocabulary() -> None:
    schema = documents.profile_schema()
    assert schema["schema"]["required"][:3] == ["key", "version", "title"]
    vocabulary = schema["vocabulary"]
    assert vocabulary["pairs"] == ["same_row", "next_line", "in_sentence"]
    assert vocabulary["column_types"] == ["text", "money", "decimal", "percent", "signed_percent"]
    assert vocabulary["max_digit_run"] == 6
    schema["schema"]["required"].clear()  # a caller cannot change what the app validates with
    assert documents.profile_schema()["schema"]["required"]
