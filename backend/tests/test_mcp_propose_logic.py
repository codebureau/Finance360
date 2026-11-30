"""``propose_profile`` on in-memory inputs (ADR-0027 sections 2 and 5, issue #18): which Readings
are good enough to save, what a test snapshot may hold, who an agent write is made by, and what the
tool answers. No database. Every name, figure and file is invented."""

from __future__ import annotations

import json
from datetime import date

import pytest

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents import store
from finance360.core.audit import AuditContext
from finance360.core.money import Money
from finance360.mcp import tools
from finance360.mcp.guard import Caller

PLANTED = "Zanzibarquux"


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def reading(
    outcome: str,
    *,
    not_found: tuple[r.NotFound, ...] = (),
    tables: tuple[r.TableRead, ...] = (),
    checks: tuple[r.Check, ...] = (),
    found: tuple[r.Found, ...] | None = None,
) -> r.Reading:
    if found is None:
        found = (
            r.Found("opening", aud(12_345_678), 1, f"{PLANTED} Opening balance"),
            r.Found("employer", f"{PLANTED} Pty Ltd", 1, "Employer"),
            r.Found("paid_on", date(2026, 7, 15), 2, "Paid"),
        )
    return r.Reading(outcome, "sample-layout", 1, found, not_found, checks, tables)


def table(status: str, *, required: bool) -> r.TableRead:
    return r.TableRead("options", status, None, required, (), 0, False)


OPTIONAL_MISSING = (r.NotFound("fees", r.LABEL_NOT_FOUND, False),)
REQUIRED_MISSING = (r.NotFound("tax", r.LABEL_NOT_FOUND, True),)
DISAGREES = (r.Check("sum", r.DISAGREE, ("closing", "opening"), f"{PLANTED} does not add up."),)

ACCEPTED = [
    pytest.param(reading(r.OK), id="ok"),
    pytest.param(reading(r.OK, tables=(table(r.TABLE_READ, required=True),)), id="ok-with-table"),
    pytest.param(reading(r.WARNINGS, not_found=OPTIONAL_MISSING), id="warnings-optional-missing"),
    pytest.param(reading(r.WARNINGS, checks=DISAGREES), id="warnings-a-check-disagrees"),
    pytest.param(
        reading(r.WARNINGS, tables=(table(r.TABLE_NOT_FOUND, required=False),)),
        id="warnings-optional-table-missing",
    ),
]
REFUSED = [
    pytest.param(reading(r.NEEDS_REPAIR, not_found=REQUIRED_MISSING), "needs_repair", id="repair"),
    pytest.param(reading(r.UNRECOGNISED), "unrecognised", id="unrecognised"),
    # the outcome says warnings, but a required field or row group is missing: still refused
    pytest.param(
        reading(r.WARNINGS, not_found=REQUIRED_MISSING), "required tax not found", id="field"
    ),
    pytest.param(
        reading(r.WARNINGS, tables=(table(r.TABLE_NOT_FOUND, required=True),)),
        "required options not found",
        id="row-group",
    ),
]


ONE_FIGURE = (r.Found("opening", aud(100), 1, "Opening balance"),)
ABSENT_ONLY = (r.Found("fees", aud(0), 0, "", how=r.ABSENT),)  # a nil line taken as zero
ONE_ROW = (r.RowRead(0, 1, (r.Cell("name", True, "Sample Growth", "Sample Growth", None, None),)),)


def test_the_minimum_a_profile_must_find_is_one_figure_or_one_row() -> None:
    assert store.MIN_FOUND == 1
    nothing = reading(r.WARNINGS, found=(), not_found=OPTIONAL_MISSING)
    assert store.found_count(nothing) == 0
    reason = store.rejection(nothing)
    assert reason == "it found no figure and read no table row"
    assert store.acceptable(nothing) is False
    one_figure = reading(r.WARNINGS, found=ONE_FIGURE, not_found=OPTIONAL_MISSING)
    assert (store.found_count(one_figure), store.rejection(one_figure)) == (1, None)
    one_row = reading(
        r.WARNINGS,
        found=(),
        tables=(r.TableRead("options", r.TABLE_READ, None, False, ONE_ROW, 0, False),),
    )
    assert (store.found_count(one_row), store.rejection(one_row)) == (1, None)


def test_a_nil_line_taken_as_zero_and_an_empty_table_are_not_something_found() -> None:
    read = reading(
        r.WARNINGS,
        found=ABSENT_ONLY,
        tables=(r.TableRead("options", r.TABLE_READ, None, False, (), 0, False),),
    )
    assert store.found_count(read) == 0
    assert store.rejection(read) == "it found no figure and read no table row"


@pytest.mark.parametrize("read", ACCEPTED)
def test_ok_and_warnings_with_every_required_figure_found_are_accepted(read: r.Reading) -> None:
    assert store.rejection(read) is None
    assert store.acceptable(read) is True


@pytest.mark.parametrize(("read", "why"), REFUSED)
def test_anything_else_is_refused_with_a_reason_that_names_keys_never_values(
    read: r.Reading, why: str
) -> None:
    reason = store.rejection(read)
    assert reason is not None and why in reason
    assert store.acceptable(read) is False
    assert PLANTED not in reason and "123,456" not in reason


def test_a_snapshot_holds_the_outcome_and_each_fields_state_and_no_value_or_text() -> None:
    read = reading(
        r.WARNINGS,
        not_found=(r.NotFound("fees", r.AMBIGUOUS, False), r.NotFound("tax", r.NO_VALUE, False)),
        checks=DISAGREES,
        tables=(
            r.TableRead(
                "options",
                r.TABLE_READ,
                None,
                True,
                (
                    r.RowRead(
                        0,
                        1,
                        (
                            r.Cell(
                                "name", True, f"{PLANTED} Growth", f"{PLANTED} Growth", None, None
                            ),
                        ),
                    ),
                ),
                0,
                False,
            ),
        ),
    )
    snapshot = store.snapshot_of(read)
    assert snapshot["outcome"] == "warnings"
    states = {f["key"]: f["state"] for f in snapshot["fields"]}
    assert states == {
        "opening": "found",
        "employer": "found",
        "paid_on": "found",
        "fees": "ambiguous",
        "tax": "not_found",
    }
    assert snapshot["checks"] == [
        {"kind": "sum", "status": "disagree", "fields": ["closing", "opening"]}
    ]
    text = json.dumps(snapshot)
    for value in (PLANTED, "12345678", "123,456", "2026-07-15", "Opening balance", "Growth"):
        assert value not in text


def test_an_agent_write_is_made_by_the_agent_as_the_token_it_came_in_through() -> None:
    context = tools.agent_context(Caller(token_id=7, login_id=1))
    assert context == AuditContext("agent", "token:7", "mcp")


def test_the_answer_names_the_saved_profile_says_it_is_not_active_and_holds_no_value() -> None:
    from finance360.capabilities.documents.profile import Profile

    profile = Profile("sample-layout", 1, "Sample", "sample.form", ("Sample",), (), (), (), ())
    shaped = tools.test_out(reading(r.OK), profile, ["other-layout"], acceptable=True)
    out = tools.proposal_out(5, "sample-layout", 1, "sample.form", shaped)
    assert out["proposed"] is True and out["active"] is False and out["status"] == "proposed"
    assert (out["profile_id"], out["key"], out["version"]) == (5, "sample-layout", 1)
    assert out["outcome"] == "ok" and out["also_claimed_by"] == ["other-layout"]
    assert out["counts"] == {"found": 3, "not_found": 0, "checks": 0, "tables": 0, "rows": 0}
    assert "Settings" in out["next"] and "activates" in out["next"]
    text = json.dumps(out)
    assert PLANTED not in text and "123,456" not in text and "2026-07-15" not in text
