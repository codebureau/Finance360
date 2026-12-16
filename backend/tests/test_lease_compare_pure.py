"""Comparing Lease quotes (ADR-0038, issue #182): pure logic, no database. Every figure is invented.

Goldens, worked by hand from FY 2025-26's resident rates (nil to 18,200.00; 16% to 45,000.00; 30% to
135,000.00) and the 2% Medicare levy, on whole dollars of taxable income, for a Salary of 90,000.00
(no offset or surcharge applies):

* No lease, a full year: taxable 90,000.00, tax 4,288.00 + 13,500.00 + 1,800.00 = 19,588.00,
  take-home 70,412.00.
* A quote of 1,000.00 pre-tax and 400.00 post-tax a month, a full year: pre-tax 12,000.00, taxable
  78,000.00, tax 4,288.00 + 9,900.00 + 1,560.00 = 15,748.00, post-tax 4,800.00, take-home 57,452.00.
  Given up 12,960.00; tax saved 3,840.00.
* The same quote from 1 January 2026 (181 of 365 days): 1,200,000 x 181 / 365 = 595,068.49 pre-tax
  minor units, rounded once, so 5,950.68; post-tax 238,027.40 minor units, so 2,380.27.
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.projection import lease_compare as lc
from finance360.capabilities.tax import pack_rules
from finance360.capabilities.tax.prefill import LeaseFacts, StreamFacts
from finance360.core.money import Money
from finance360.rulepacks.au import PACK

ALEX = 1
FY = 2026  # FY 2025-26: the year the Rule pack holds tax figures for
BORN = date(1985, 1, 1)
RULES = pack_rules.build_rules(PACK, FY)


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def a_lease(
    name: str = "Sample quote",
    pre_tax: int = 1_000_00,
    post_tax: int = 400_00,
    start_on: date | None = date(2025, 7, 1),
    end_on: date | None = date(2029, 6, 30),
    obligation_id: int | None = None,
) -> LeaseFacts:
    return LeaseFacts(
        name, "monthly", aud(pre_tax), aud(post_tax), start_on, end_on, None, ALEX, obligation_id
    )


def a_salary(
    leases: tuple[LeaseFacts, ...] = (),
    start_on: date | None = None,
    end_on: date | None = None,
    take_home: int | None = 70_000_00,
) -> StreamFacts:
    return StreamFacts(
        1,
        "Alex salary",
        "salary",
        aud(90_000_00),
        ((ALEX, 10000),),
        start_on,
        end_on,
        False,
        leases,
        None if take_home is None else aud(take_home),
    )


NO_LEASE = lc.Option("no_lease", "No lease", lc.NO_LEASE)


def quote(lease: LeaseFacts, key: str = "quote-1") -> lc.Option:
    return lc.Option(key, lease.name, lc.QUOTE, (lease,), lease.obligation_id)


def run(
    facts: StreamFacts,
    options: list[lc.Option],
    fy: int = FY,
    rules: object | None = RULES,
    note: str = "",
) -> lc.Comparison:
    return lc.compare(facts, options, fy, ALEX, BORN, rules, note, "au/test")  # type: ignore[arg-type]


def minor(figure: lc.Figure | None) -> int:
    assert figure is not None and figure.amount is not None
    return figure.amount.amount_minor


def amounts(option: lc.OptionResult) -> dict[str, int | None]:
    def minor(figure: lc.Figure | None) -> int | None:
        return None if figure is None or figure.amount is None else figure.amount.amount_minor

    return {
        "pay": minor(option.pay_before),
        "pre_tax": minor(option.pre_tax),
        "taxable": minor(option.taxable),
        "tax": minor(option.tax),
        "post_tax": minor(option.post_tax),
        "take_home": minor(option.take_home),
        "given_up": minor(option.given_up),
        "tax_saved": minor(option.tax_saved),
    }


# --- goldens -------------------------------------------------------------------------------


def test_golden_full_year_no_lease_and_a_quote() -> None:
    result = run(a_salary(), [NO_LEASE, quote(a_lease())])
    no_lease, q = result.options
    assert amounts(no_lease) == {
        "pay": 90_000_00,
        "pre_tax": 0,
        "taxable": 90_000_00,
        "tax": 19_588_00,
        "post_tax": 0,
        "take_home": 70_412_00,
        "given_up": None,
        "tax_saved": None,
    }
    assert amounts(q) == {
        "pay": 90_000_00,
        "pre_tax": 12_000_00,
        "taxable": 78_000_00,
        "tax": 15_748_00,
        "post_tax": 4_800_00,
        "take_home": 57_452_00,
        "given_up": 12_960_00,
        "tax_saved": 3_840_00,
    }
    assert (q.lease_days, no_lease.lease_days) == (365, 0)
    assert (result.year_days, result.salary_days, result.tax_note) == (365, 365, "")


def test_golden_part_year_lease_is_scaled_by_its_days_and_rounded_once() -> None:
    q = quote(a_lease(start_on=date(2026, 1, 1)))
    result = run(a_salary(), [NO_LEASE, q])
    option = result.options[1]
    assert option.lease_days == 181
    figures = amounts(option)
    assert figures["pre_tax"] == 5_950_68
    assert figures["post_tax"] == 2_380_27
    assert figures["pay"] == 90_000_00
    assert figures["taxable"] == 90_000_00 - 5_950_68
    # The engine taxes whole dollars: 84,049 gives 4,288.00 + 30% of 39,049 (11,714.70) and a
    # 2% Medicare levy of 1,680.98.
    assert figures["tax"] == 4_288_00 + 11_714_70 + 1_680_98
    assert figures["take_home"] == 90_000_00 - 5_950_68 - 17_683_68 - 2_380_27
    assert "181 of 365 days in force" in option.pre_tax.inputs


def test_a_salary_for_part_of_the_year_scales_the_pay_and_the_lease_days() -> None:
    facts = a_salary(start_on=date(2026, 1, 1))
    result = run(facts, [NO_LEASE, quote(a_lease())])
    assert result.salary_days == 181
    no_lease, q = result.options
    assert no_lease.pay_before.amount == aud(44_630_14)  # 90,000.00 x 181 / 365
    assert q.lease_days == 181
    assert "for 181 of 365 days" in no_lease.pay_before.inputs


# --- shape of the columns ------------------------------------------------------------------


def test_a_quote_replaces_the_current_lease_rather_than_stacking_on_it() -> None:
    current = a_lease("Current lease", pre_tax=500_00, post_tax=100_00)
    facts = a_salary((current,))
    result = run(
        facts,
        [
            NO_LEASE,
            lc.Option("current", "Keep current", lc.CURRENT, (current,)),
            quote(a_lease()),
        ],
    )
    no_lease, keep, q = result.options
    assert amounts(keep)["pre_tax"] == 6_000_00 and amounts(keep)["post_tax"] == 1_200_00
    assert amounts(q)["pre_tax"] == 12_000_00 and amounts(q)["post_tax"] == 4_800_00  # not 18,000
    assert amounts(no_lease)["pre_tax"] == 0
    assert keep.given_up is not None and keep.given_up.amount is not None
    assert keep.given_up.amount == no_lease.take_home.amount - keep.take_home.amount  # type: ignore[operator]


def test_the_common_gap_is_stated_once_against_keep_current_when_there_is_one() -> None:
    current = a_lease("Current lease", pre_tax=500_00, post_tax=100_00)
    result = run(
        a_salary((current,), take_home=60_000_00),
        [NO_LEASE, lc.Option("current", "Keep current", lc.CURRENT, (current,)), quote(a_lease())],
    )
    gap = result.common_gap
    assert gap is not None and gap.baseline_name == "Keep current"
    keep = result.options[1]
    assert gap.entered == aud(60_000_00) and gap.modelled == keep.take_home.amount
    assert gap.gap == gap.entered - gap.modelled


def test_with_no_current_lease_the_gap_is_against_no_lease() -> None:
    result = run(a_salary(take_home=70_000_00), [NO_LEASE, quote(a_lease())])
    gap = result.common_gap
    assert gap is not None and gap.baseline_name == "No lease"
    assert gap.gap == aud(70_000_00 - 70_412_00)  # entered less modelled, signed


def test_no_gap_when_no_take_home_was_entered() -> None:
    assert run(a_salary(take_home=None), [NO_LEASE, quote(a_lease())]).common_gap is None


def test_a_quote_not_yet_in_force_is_the_same_as_no_lease() -> None:
    later = quote(a_lease(start_on=date(2030, 1, 1), end_on=date(2034, 1, 1)))
    result = run(a_salary(), [NO_LEASE, later])
    option = result.options[1]
    assert option.lease_days == 0
    assert amounts(option)["pre_tax"] == 0 and amounts(option)["given_up"] == 0
    assert "not in force" in option.pre_tax.inputs or "in force in FY" in option.pre_tax.inputs


def test_a_salary_not_in_force_compares_nothing() -> None:
    ended = a_salary(end_on=date(2024, 6, 30))
    result = run(ended, [NO_LEASE, quote(a_lease())])
    assert result.salary_days == 0 and result.options == ()


def test_pre_tax_packaging_more_than_the_pay_leaves_a_nil_taxable_salary() -> None:
    big = quote(a_lease(pre_tax=9_000_00))
    option = run(a_salary(), [NO_LEASE, big]).options[1]
    assert amounts(option)["taxable"] == 0 and amounts(option)["tax"] == 0
    assert "more than the pay" in option.taxable.inputs


# --- no tax tables -------------------------------------------------------------------------


def test_without_tax_tables_the_tax_lines_and_deltas_are_omitted_but_the_rest_show() -> None:
    note = "The Rule pack (au/test) holds no tax figures for FY 2027-28."
    result = run(a_salary(), [NO_LEASE, quote(a_lease())], rules=None, note=note)
    assert result.tax_note == note
    q = result.options[1]
    figures = amounts(q)
    assert (figures["pay"], figures["pre_tax"], figures["taxable"], figures["post_tax"]) == (
        90_000_00,
        12_000_00,
        78_000_00,
        4_800_00,
    )
    assert figures["tax"] is None and figures["take_home"] is None
    assert figures["given_up"] is None and figures["tax_saved"] is None
    assert q.tax.inputs == note and q.given_up is not None and note in q.given_up.inputs
    assert result.common_gap is None


# --- the years -----------------------------------------------------------------------------

TODAY = date(2026, 12, 15)
EVER = (None, None)


def test_the_default_year_is_the_first_full_year_of_every_quote() -> None:
    a = (date(2027, 2, 1), date(2031, 1, 31))
    b = (date(2027, 2, 1), date(2030, 1, 31))
    choice = lc.year_choice(EVER, [a, b], TODAY)
    assert choice.default == 2028 and choice.note == ""
    assert choice.years == (2027, 2028, 2029, 2030, 2031)


def test_with_several_quotes_the_default_is_the_earliest_year_full_for_all() -> None:
    early = (date(2027, 7, 1), date(2031, 6, 30))
    late = (date(2028, 3, 1), date(2031, 6, 30))
    assert lc.year_choice(EVER, [early, late], TODAY).default == 2029


def test_a_salary_that_starts_part_way_moves_the_first_full_year() -> None:
    quotes = [(None, date(2031, 6, 30))]
    assert lc.year_choice((date(2026, 1, 1), None), quotes, TODAY).default == 2027


def test_a_quote_with_no_start_counts_from_the_start_of_the_salary() -> None:
    assert (
        lc.year_choice(EVER, [(None, date(2030, 6, 30)), (date(2028, 7, 1), None)], TODAY).default
        == 2029
    )


def test_with_no_quote_start_the_default_is_the_year_holding_today() -> None:
    choice = lc.year_choice(EVER, [(None, None)], TODAY)
    assert choice.default == 2027 and choice.note == ""
    assert choice.default in choice.years
    assert lc.year_choice(EVER, [], TODAY).default == 2027


def test_a_short_term_with_no_full_year_defaults_to_the_most_quote_days_and_says_so() -> None:
    short = (date(2027, 3, 1), date(2027, 12, 31))  # 122 days in FY 2027, 184 in FY 2028
    choice = lc.year_choice(EVER, [short], TODAY)
    assert choice.default == 2028 and choice.years == (2027, 2028)
    assert "most quote days" in choice.note


def test_fy_of_splits_at_the_first_of_july() -> None:
    assert (lc.fy_of(date(2027, 6, 30)), lc.fy_of(date(2027, 7, 1))) == (2027, 2028)


# --- properties ----------------------------------------------------------------------------


@given(
    pre_tax=st.integers(min_value=0, max_value=3_000_00),
    post_tax=st.integers(min_value=0, max_value=3_000_00),
    extra=st.integers(min_value=0, max_value=2_000_00),
)
def test_comparison_invariants(pre_tax: int, post_tax: int, extra: int) -> None:
    low = quote(a_lease(pre_tax=pre_tax, post_tax=post_tax), "low")
    high = quote(a_lease(pre_tax=pre_tax + extra, post_tax=post_tax), "high")
    no_lease, a, b = run(a_salary(), [NO_LEASE, low, high]).options
    assert no_lease.given_up is None and no_lease.tax_saved is None  # the baseline has no delta
    for option in (a, b):
        assert minor(option.take_home) == (
            minor(option.taxable) - minor(option.tax) - minor(option.post_tax)
        )
        assert minor(option.given_up) == minor(no_lease.take_home) - minor(option.take_home)
        assert minor(option.tax_saved) == minor(no_lease.tax) - minor(option.tax)
    # More pre-tax packaging never raises the tax, so never lowers the tax saved.
    assert minor(b.tax) <= minor(a.tax)
    assert minor(b.tax_saved) >= minor(a.tax_saved)


@pytest.mark.parametrize("fy", [2024, 2026, 2027])
def test_the_year_with_a_salary_in_force_always_has_a_baseline_column(fy: int) -> None:
    result = run(a_salary(), [NO_LEASE], fy=fy, rules=None, note="no tables")
    assert [o.key for o in result.options] == ["no_lease"]
