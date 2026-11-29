"""Which Assumptions and spending lists differ between Scenarios (a pure comparison).

Unit tests (issue #139): the comparison was only asserted through the API, by projecting every
Scenario of the synthetic household. It is a function over what each Scenario resolved to. All
keys and values are invented.
"""

from __future__ import annotations

from finance360.capabilities.projection.assumptions import Source
from finance360.capabilities.projection.service import (
    differing_assumptions,
    spending_plans_differ,
)
from finance360.capabilities.projection.spending import LAST_RETIREMENT, START, Phase
from finance360.core.money import Money


def source(key: str, value: str, scope_ref: str = "", layer: str = "household") -> Source:
    return Source(key, "household", scope_ref, value, layer)


def phase(anchor: str, offset: int, minor: int) -> Phase:
    return Phase(anchor, offset, Money(minor, "AUD"))


def test_only_an_assumption_that_is_not_the_same_in_every_scenario_differs() -> None:
    best = [source("return_rate", "7", "investments"), source("horizon_age", "95")]
    likely = [source("return_rate", "6", "investments"), source("horizon_age", "95")]
    worst = [source("return_rate", "4", "investments"), source("horizon_age", "95")]
    assert differing_assumptions([best, likely, worst]) == (("return_rate", "investments"),)


def test_the_scope_is_part_of_the_slot_and_the_first_scenarios_order_is_kept() -> None:
    first = [source("retirement_age", "60", "1"), source("retirement_age", "62", "2")]
    second = [source("retirement_age", "55", "1"), source("retirement_age", "62", "2")]
    third = [source("retirement_age", "60", "1"), source("retirement_age", "63", "2")]
    assert differing_assumptions([first, second, third]) == (
        ("retirement_age", "1"),
        ("retirement_age", "2"),
    )


def test_the_layer_that_supplied_a_value_is_not_a_difference() -> None:
    household = [source("horizon_age", "95")]
    scenario = [source("horizon_age", "95", layer="scenario")]
    assert differing_assumptions([household, scenario]) == ()


def test_a_value_missing_from_a_later_scenario_is_a_difference() -> None:
    assert differing_assumptions([[source("a", "1")], [source("b", "1")]]) == (("a", ""),)


def test_fewer_than_two_resolved_scenarios_has_nothing_to_differ_from() -> None:
    assert differing_assumptions([]) == ()
    assert differing_assumptions([[source("return_rate", "7")]]) == ()


def test_equal_spending_lists_do_not_differ_whatever_their_order() -> None:
    a = [phase(START, 0, 7_000_000), phase(LAST_RETIREMENT, 10, 5_500_000)]
    b = [phase(LAST_RETIREMENT, 10, 5_500_000), phase(START, 0, 7_000_000)]
    assert spending_plans_differ([a, b, a]) is False
    assert spending_plans_differ([a]) is False
    assert spending_plans_differ([]) is False


def test_a_different_amount_or_offset_is_a_different_plan() -> None:
    a = [phase(START, 0, 7_000_000)]
    assert spending_plans_differ([a, [phase(START, 0, 7_000_001)]]) is True
    assert spending_plans_differ([a, [phase(START, 1, 7_000_000)]]) is True
    assert spending_plans_differ([a, []]) is True
