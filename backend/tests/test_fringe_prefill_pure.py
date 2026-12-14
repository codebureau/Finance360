"""The reportable fringe benefits as a lease-derived prefill line (ADR-0037 sections 3 and 4,
issue #14): pure logic, no database. Every figure and rate is invented.

The method itself is in ``test_fringe_pure.py``; these prove the line the Tax estimate gets: counted
and source-marked, ``not_captured`` (nil, with what to capture) when the Rule pack lacks the FBT
figures, absent when no lease is in force in the FBT year, and Records win per Member and year.
"""

from __future__ import annotations

from datetime import date

from finance360.capabilities.tax import fringe, prefill
from finance360.capabilities.tax.prefill import LeaseFacts, StreamFacts
from finance360.core.money import Money

ALEX, JORDAN = 1, 2
FY = 2026
RULES = fringe.FbtRules(19_500, Money(1_500_00, "AUD"))
HINT = "Capture the FBT figures on Rule figures (FY 2025-26)."


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def a_lease(
    name: str = "Sample lease",
    taxable: int | None = 9_000_00,
    start_on: date | None = date(2024, 11, 25),
    member_id: int | None = ALEX,
) -> LeaseFacts:
    return LeaseFacts(
        name,
        "fortnightly",
        aud(192_31),
        aud(230_77),
        start_on,
        date(2028, 11, 24),
        None if taxable is None else aud(taxable),
        member_id,
    )


def a_stream(*leases: LeaseFacts, stream_id: int = 1, owner: int = ALEX) -> StreamFacts:
    return StreamFacts(
        stream_id, "Sample salary", "salary", aud(120_000_00), ((owner, 10_000),), None, None,
        False, leases, None,
    )  # fmt: skip


def lines(
    streams: list[StreamFacts], rules: fringe.FbtRules | None = RULES, fy: int = FY
) -> tuple[prefill.PrefillLine, ...]:
    return prefill.forecast_fringe(streams, fy, {ALEX, JORDAN}, rules, HINT)


def test_a_lease_gives_a_counted_lease_derived_line_with_its_working() -> None:
    (line,) = lines([a_stream(a_lease())])
    assert (line.member_id, line.label) == (ALEX, "reportable_fringe_benefits")
    assert line.status == prefill.COUNTED and line.source == prefill.SOURCE_LEASE
    assert line.amount == aud(5_849_96)
    assert "Sample lease" in line.text and "$9,000.00" in line.text and "$6,000.02" in line.text
    assert "1.9500" in line.text and "2025-04-01 to 2026-03-31" in line.text


def test_without_the_fbt_figures_the_line_is_nil_not_captured_and_says_what_to_capture() -> None:
    (line,) = lines([a_stream(a_lease())], rules=None)
    assert line.status == prefill.NOT_CAPTURED and line.amount == aud(0)
    assert line.source == prefill.SOURCE_LEASE
    assert HINT in line.text and "not captured" in line.text
    assert (
        prefill.totals([line]) == {}
    )  # nothing is counted: no guessed figure reaches the estimate


def test_a_lease_not_in_force_in_the_fbt_year_gives_no_line() -> None:
    late = a_stream(a_lease(start_on=date(2026, 4, 1)))  # starts after 31 March 2026
    assert lines([late]) == ()
    assert lines([late], rules=None) == ()  # not even a prompt to capture figures it would not use
    assert len(lines([late], fy=2027)) == 1


def test_an_absent_taxable_value_gives_a_counted_nil_that_says_why() -> None:
    (line,) = lines([a_stream(a_lease(taxable=None))])
    assert line.status == prefill.COUNTED and line.amount == aud(0)
    assert "No taxable value is entered" in line.text


def test_a_lease_belongs_to_its_own_member_not_the_salary_owner() -> None:
    (line,) = lines([a_stream(a_lease(member_id=JORDAN), owner=ALEX)])
    assert line.member_id == JORDAN


def test_a_member_outside_the_estimate_gets_no_line() -> None:
    assert prefill.forecast_fringe([a_stream(a_lease())], FY, {JORDAN}, RULES, HINT) == ()


def test_one_line_per_member_adds_the_leases_before_the_threshold() -> None:
    two = a_stream(a_lease("First", taxable=6_500_00), a_lease("Second", taxable=6_700_00))
    (line,) = lines([two])  # shortfalls 499.98 + 699.98 = 1,199.98: under the 1,500.00 threshold
    assert line.amount == aud(0) and line.stream_name == "First, Second"


def test_records_win_per_member_and_year_for_the_fringe_line_too() -> None:
    counted = lines([a_stream(a_lease())])
    kept = prefill.decide(counted, [], [ALEX])  # Alex has an income statement for the year
    (line,) = kept
    assert line.status == prefill.RECORDS_WIN and line.amount == aud(0)
    assert "income statement is recorded" in line.text and "$5,849.96" in line.text
    assert prefill.totals(kept) == {}
    # the same line stands when it is another Member who has the statement
    assert prefill.decide(counted, [], [JORDAN]) == counted


def test_a_register_record_of_the_label_also_wins() -> None:
    counted = lines([a_stream(a_lease())])
    (line,) = prefill.decide(counted, [(ALEX, "reportable_fringe_benefits")])
    assert line.status == prefill.RECORDS_WIN


# --- the Rule pack's FBT figures ---------------------------------------------------------------


def a_pack(**held: object):  # noqa: ANN202
    from dataclasses import replace

    from tax_support import invented_pack

    from finance360.rulepacks.au.tax_specs import SPECS

    base = invented_pack(FY)
    return replace(
        base,
        params=(*base.params, *(s.to_param() for s in SPECS if s.key in held)),
        years={**base.years, FY: {**base.years[FY], **held}},  # type: ignore[arg-type]
    )


def test_the_rules_are_read_for_exactly_the_year_and_only_when_both_are_held() -> None:
    from finance360.capabilities.tax import pack_rules

    both = a_pack(**{"tax.fbt.gross_up_rate": 19_500, "tax.fbt.reporting_threshold": aud(1_500_00)})
    assert pack_rules.fbt_rules(both, FY) == RULES
    assert pack_rules.fbt_rules(both, FY + 1) is None  # nothing is carried from another year
    assert pack_rules.fbt_rules(a_pack(**{"tax.fbt.gross_up_rate": 19_500}), FY) is None
    assert pack_rules.fbt_rules(a_pack(), FY) is None  # nothing is shipped
    assert pack_rules.fbt_rules(None, FY) is None


def test_the_capture_hint_names_the_year() -> None:
    from finance360.capabilities.tax import pack_rules

    assert pack_rules.fbt_capture_hint(2026) == HINT


def test_a_record_wins_over_a_line_that_was_not_worked_out_so_no_prompt_is_left() -> None:
    (line,) = prefill.decide(lines([a_stream(a_lease())], rules=None), [], [ALEX])
    assert line.status == prefill.RECORDS_WIN and line.amount == aud(0)
