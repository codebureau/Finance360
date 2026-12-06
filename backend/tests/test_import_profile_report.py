"""What testing an Import profile reports and what blocks proposing it (ADR-0036 section 6,
issue #154): unit tests on in-memory bytes, no database. Each blocking reason, each warning, exact
money per kind and what the report and its snapshot may hold. Every cell, name and number is
invented."""

from __future__ import annotations

import copy
import json
from datetime import date
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finance360.capabilities.imports import profile_registry, profile_report
from finance360.capabilities.imports import service as imports
from finance360.capabilities.imports.cells import records
from finance360.capabilities.imports.profile import ImportProfile, load_profile
from finance360.core.masking import Masker
from finance360.core.money import Money
from finance360.mcp import tools
from finance360.plugins.importers.column_file import SHIPPED_PROFILES, reader

BASE: dict[str, Any] = {
    "key": "t_profile",
    "version": 1,
    "title": "Test profile",
    "target": "super_transactions",
    "recognise": {"header": ["Date", "Description", "Type", "Amount"]},
    "currency": "AUD",
    "columns": {
        "date": {"header": "Date", "formats": ["YYYY-MM-DD"]},
        "type": {"header": "Type"},
        "amount": {"signed": {"header": "Amount"}},
        "description": {"header": "Description", "skip": True},
    },
    "types": {"Contribution": "concessional_contribution", "Fee": "fee"},
    "skip": {"blank": True, "undated": True, "zero_amount": True, "types": ["Rebalance"]},
}
MASKER = Masker(["Sample Household"])
HEADER = "Date,Description,Type,Amount"
MONTH = (
    "2026-07-01,Sample note,Contribution,1650.00",
    "2026-07-15,Sample note,Fee,-37.50",
    "2026-07-31,Sample note,Contribution,500.00",
)


def profile(**changes: Any) -> ImportProfile:
    raw = copy.deepcopy(BASE)
    raw.update(changes)
    return load_profile(raw)


def report_for(*rows: str, header: str = HEADER, p: ImportProfile | None = None) -> Any:
    """The report ``read_profile`` makes, on in-memory bytes (the Importer is the plug-in's)."""
    content = ("\n".join([header, *rows]) + "\n").encode()
    chosen = p or profile()
    first = next(r for r in records(content) if any(c.strip() for c in r))
    unfit = imports._unfit_headers(chosen, first)  # pyright: ignore[reportPrivateUsage]
    if unfit:
        return profile_report.header_not_found(chosen, unfit)
    return profile_report.build(chosen, reader.read(content, chosen), MASKER)


# --- what blocks a proposal --------------------------------------------------------------------


def test_a_good_file_is_acceptable_with_nothing_blocking_and_exact_totals_per_kind() -> None:
    r = report_for(*MONTH)
    assert (r.blocking, r.acceptable, r.header_found) == ((), True, True)
    assert r.read == 3 and r.errored == {} and r.unmapped_rows == 0
    assert [(k.kind, k.rows, k.total) for k in r.kinds] == [
        ("concessional_contribution", 2, Money(215_000, "AUD")),
        ("fee", 1, Money(-3_750, "AUD")),
    ]
    assert r.coverage == (date(2026, 7, 1), date(2026, 7, 31)) and r.dated_rows == 3


def test_a_header_that_is_not_found_blocks_and_names_what_is_missing() -> None:
    r = report_for("2026-07-01,x,Fee,-1.00", header="Date,Notes,Type,Amount")
    assert (r.header_found, r.blocking) == (False, (profile_report.HEADER_NOT_FOUND,))
    assert r.missing_headers == ("Description",)
    assert r.read == 0 and r.kinds == () and r.coverage is None


def test_a_header_that_appears_twice_is_as_unreadable_as_one_that_is_missing() -> None:
    r = report_for("2026-07-01,x,Fee,-1.00,5", header="Date,Description,Type,Amount,Date")
    assert (r.header_found, r.missing_headers) == (False, ("Date",))


def test_an_errored_row_blocks_and_is_counted_by_reason() -> None:
    r = report_for(
        *MONTH, "not a date,x,Fee,-1.00", "2026-07-02,x,Fee,1.00", "2026-07-03,x,Fee,abc"
    )
    assert r.blocking == (profile_report.ERRORED_ROW,)
    assert r.errored == {"bad_date": 1, "sign_unexpected": 1, "bad_amount": 1}
    assert profile_report.explanation(r) == "3 row(s) could not be read."


def test_an_unmapped_type_blocks_and_its_rows_are_not_read() -> None:
    r = report_for(*MONTH, "2026-07-20,x,Bonus,10.00", "2026-07-21,x,bonus,20.00")
    assert r.blocking == (profile_report.UNMAPPED_TYPE,)
    assert (r.read, r.unmapped_rows) == (3, 2)  # case-folded: one Type, two rows
    assert [(u.shown, u.rows) for u in r.unmapped_types] == [("Bonus", 2)]
    assert all(k.kind != "unrecognised" for k in r.kinds)


def test_nothing_read_blocks_and_so_does_no_dated_row() -> None:
    only_markers = report_for("2026-07-01,x,Rebalance,0.00", "2026-07-02,x,Fee,0.00")
    assert only_markers.blocking == (profile_report.NOTHING_READ,)
    assert only_markers.coverage == (date(2026, 7, 1), date(2026, 7, 2))  # skipped rows cover
    no_dates = report_for(",x,Fee,-1.00", ",total,,")
    assert set(no_dates.blocking) == {profile_report.NOTHING_READ, profile_report.NO_DATED_ROW}
    assert no_dates.skipped == {"undated": 2}


def test_the_reasons_are_reported_together_and_explained_without_a_cell() -> None:
    r = report_for("2026-07-01,Sample Household secret,Wobble,1.00", "bad,x,Fee,-1.00")
    assert set(r.blocking) == {
        profile_report.ERRORED_ROW,
        profile_report.UNMAPPED_TYPE,
        profile_report.NOTHING_READ,
    }
    assert "secret" not in profile_report.explanation(r)


# --- warnings do not block ---------------------------------------------------------------------


def test_skipped_rows_a_short_coverage_and_mixed_order_warn_but_do_not_block() -> None:
    r = report_for(
        "2026-07-10,x,Fee,-1.00",
        "2026-07-20,x,Fee,-1.00",
        "2026-07-05,x,Fee,-1.00",
        "2026-07-06,x,Rebalance,0.00",
    )
    assert r.acceptable
    assert r.warnings == (
        profile_report.SKIPPED_ROWS,
        profile_report.MIXED_DATE_ORDER,
        profile_report.SHORT_COVERAGE,
    )


def test_oldest_first_and_newest_first_are_both_in_order_and_a_month_is_not_short() -> None:
    assert report_for(*MONTH).warnings == ()
    assert report_for(*reversed(MONTH)).warnings == ()


def test_another_profile_recognising_the_file_is_a_warning_added_once() -> None:
    r = profile_report.with_warning(report_for(*MONTH), profile_report.ALSO_CLAIMED)
    assert r.warnings == (profile_report.ALSO_CLAIMED,) and r.acceptable
    assert profile_report.with_warning(r, profile_report.ALSO_CLAIMED) is r


# --- what a report may show ---------------------------------------------------------------------


def test_an_unmapped_type_is_shown_masked_while_the_type_column_has_few_short_values() -> None:
    r = report_for("2026-07-01,x,Sample Household bonus,10.00", *MONTH)
    assert [u.shown for u in r.unmapped_types] == ["****** ********* bonus"]


def test_an_unmapped_type_is_hidden_once_the_type_column_has_thirteen_values() -> None:
    odd = [f"2026-07-{n + 1:02d},x,Wording {n},1.00" for n in range(13)]
    r = report_for(*odd)
    assert {u.shown for u in r.unmapped_types} == {"<text, 9 chars>", "<text, 10 chars>"}
    assert "Wording" not in json.dumps(profile_report.snapshot_of(r))


def test_an_unmapped_type_over_forty_characters_is_hidden() -> None:
    long = "A very long transaction type wording over forty characters"
    r = report_for(f"2026-07-01,x,{long},1.00", *MONTH)
    assert [u.shown for u in r.unmapped_types] == [f"<text, {len(long)} chars>"]


def test_the_snapshot_holds_counts_only_no_amount_date_or_text() -> None:
    r = report_for(*MONTH, "2026-07-20,Payee Zanzibarquux,Bonus,12345.67")
    snapshot = json.dumps(profile_report.snapshot_of(r))
    for value in ("Zanzibarquux", "Bonus", "12345", "1650", "2026-07", "AUD", "Sample note"):
        assert value not in snapshot
    assert profile_report.snapshot_of(r)["kinds"] == {"concessional_contribution": 2, "fee": 1}


def test_the_test_tool_answer_holds_no_text_cell_and_money_is_exact_minor_units() -> None:
    r = report_for(*MONTH, "2026-07-20,Payee Zanzibarquux,Bonus,12345.67")
    tested = imports.TestedProfile(profile(), {}, r, ())
    out = tools.import_test_out(tested)
    text = json.dumps(out)
    assert "Zanzibarquux" not in text and "Sample note" not in text
    fee = next(k for k in out["kinds"] if k["kind"] == "fee")
    assert fee["total"] == {"minor": -3750, "currency": "AUD", "amount": "-37.50"}
    assert out["unmapped_types"] == [{"wording": "Bonus", "rows": 1}]
    assert out["not_a_balance"] == "Contributions and movements, not a balance."
    assert out["coverage"] == {"from": "2026-07-01", "to": "2026-07-31"}


@settings(deadline=None)  # pure, but it builds a file per example: no flake under load
@given(st.lists(st.integers(min_value=1, max_value=10**12), min_size=1, max_size=20))
def test_a_kinds_total_is_the_exact_sum_of_its_rows_with_no_float(minors: list[int]) -> None:
    rows = [
        f"2026-07-{1 + n % 28:02d},x,Contribution,{m // 100}.{m % 100:02d}"
        for n, m in enumerate(minors)
    ]
    r = report_for(*rows)
    [only] = r.kinds
    assert (only.rows, only.total) == (len(minors), Money(sum(minors), "AUD"))


# --- the registry: a saved profile over a shipped one ------------------------------------------


@pytest.fixture
def clean_registry():  # noqa: ANN201
    profile_registry.clear_saved()
    yield profile_registry
    profile_registry.clear_saved()


def test_an_active_saved_profile_replaces_the_shipped_one_of_its_key_until_retired(
    clean_registry: Any,
) -> None:
    shipped = SHIPPED_PROFILES[0]
    saved = load_profile({**shipped.raw, "version": shipped.version + 1})
    profile_registry.register(shipped)
    try:
        assert profile_registry.get(shipped.key) is shipped
        profile_registry.register_saved(saved)
        assert profile_registry.get(shipped.key) is saved
        assert [p.version for p in profile_registry.active() if p.key == shipped.key] == [
            saved.version
        ]
        profile_registry.unregister_saved(shipped.key)
        assert profile_registry.get(shipped.key) is shipped  # the shipped one reads again
    finally:
        profile_registry.unregister(shipped.key)


def test_a_saved_profile_with_a_new_key_is_added_and_a_failed_row_is_recorded(
    clean_registry: Any,
) -> None:
    added = profile(key="only_saved")
    profile_registry.register_saved(added)
    assert "only_saved" in [p.key for p in profile_registry.active()]  # beside any shipped ones
    profile_registry.mark_failed(7, "broken", "The saved profile could not be read (KeyError).")
    assert profile_registry.failed() == {
        7: ("broken", "The saved profile could not be read (KeyError).")
    }
    assert profile_registry.get("broken") is None  # never used
    profile_registry.clear_failed(7)
    assert profile_registry.failed() == {}


# --- the claimant choice (#160) ----------------------------------------------------------------


def _keys(profiles: Any) -> list[str]:
    return [p.key for p in profiles]


def test_a_saved_claimant_beats_a_shipped_one() -> None:
    claimants = [profile(key="shipped_a"), profile(key="own")]
    assert _keys(profile_registry.prefer_saved(claimants, {"own"})) == ["own"]


def test_two_saved_claimants_or_two_shipped_ones_are_both_kept_so_the_file_is_refused() -> None:
    both = [profile(key="a"), profile(key="b")]
    assert _keys(profile_registry.prefer_saved(both, {"a", "b"})) == ["a", "b"]
    assert _keys(profile_registry.prefer_saved(both, set())) == ["a", "b"]
    assert _keys(profile_registry.prefer_saved([*both, profile(key="c")], {"a", "b"})) == ["a", "b"]


def test_a_lone_claimant_is_kept_whether_saved_or_shipped_and_none_stays_none() -> None:
    one = [profile(key="a")]
    assert _keys(profile_registry.prefer_saved(one, {"a"})) == ["a"]
    assert _keys(profile_registry.prefer_saved(one, set())) == ["a"]
    assert profile_registry.prefer_saved([], {"a"}) == []


def test_a_shipped_example_that_also_claims_is_overridden_not_a_clash() -> None:
    others = [profile(key="shipped_a"), profile(key="own")]
    assert _keys(profile_registry.clashing(others, {"own"})) == ["own"]
    assert profile_registry.clashing(others, set()) == []
