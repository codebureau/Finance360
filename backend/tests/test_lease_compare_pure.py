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

from dataclasses import replace
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.projection import income
from finance360.capabilities.projection import lease_compare as lc
from finance360.capabilities.tax import pack_rules
from finance360.capabilities.tax.fringe import FbtRules
from finance360.capabilities.tax.prefill import LeaseFacts, StreamFacts
from finance360.capabilities.tax.rules import TaxRules
from finance360.core.money import Money
from finance360.core.rate import Rate
from finance360.rulepacks.au import PACK

ALEX = 1
FY = 2026  # FY 2025-26: the year the Rule pack holds tax figures for
BORN = date(1985, 1, 1)
RULES = pack_rules.build_rules(PACK, FY)
SG = Rate.from_percent("12")
#: Invented FBT figures: a gross-up of 1.9500 and a reporting threshold of 1,500.00.
FBT = FbtRules(19_500, Money(1_500_00, "AUD"))


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def a_lease(
    name: str = "Sample quote",
    pre_tax: int = 1_000_00,
    post_tax: int = 400_00,
    start_on: date | None = date(2025, 7, 1),
    end_on: date | None = date(2029, 6, 30),
    obligation_id: int | None = None,
    taxable_value: int | None = None,
    residual: int = 20_000_00,
) -> LeaseFacts:
    return LeaseFacts(
        name,
        "monthly",
        aud(pre_tax),
        aud(post_tax),
        start_on,
        end_on,
        None if taxable_value is None else aud(taxable_value),
        ALEX,
        obligation_id,
        aud(residual),
    )


def a_salary(
    leases: tuple[LeaseFacts, ...] = (),
    start_on: date | None = None,
    end_on: date | None = None,
    take_home: int | None = 70_000_00,
    gross: int = 90_000_00,
    sg_base: str = "after_packaging",
) -> StreamFacts:
    return StreamFacts(
        1,
        "Alex salary",
        "salary",
        aud(gross),
        ((ALEX, 10000),),
        start_on,
        end_on,
        False,
        leases,
        None if take_home is None else aud(take_home),
        sg_base,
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
    sg_rate: Rate | None = SG,
    fbt: FbtRules | None = FBT,
) -> lc.Comparison:
    return lc.compare(
        facts,
        options,
        fy,
        ALEX,
        BORN,
        rules,  # type: ignore[arg-type]
        note,
        "au/test",
        sg_rate=sg_rate,
        fbt=fbt,
        fbt_hint=pack_rules.fbt_capture_hint(fy),
    )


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


# --- super, fringe benefits, residual and cost over the term (#183) --------------------------
#
# Goldens, hand worked on FY 2025-26 (SG rate 12% as an invented input, FBT gross-up 1.9500 and a
# 1,500.00 reporting threshold), for a quote of 1,000.00 pre-tax and 400.00 post-tax a month from
# 1 April 2025 (the whole FBT year and the whole financial year), 20,000.00 residual:
#
# * Super, Salary 90,000.00: No lease 90,000.00 x 12% = 10,800.00. After packaging the quote's base
#   is 90,000.00 - 12,000.00 = 78,000.00, so 9,360.00; before packaging it stays 10,800.00. From
#   1 January 2026 (pre-tax 5,950.68): base 84,049.32 x 12% = 10,085.9184, so 10,085.92.
# * Fringe: taxable value 8,000.00 less contributions 400.00 x 12 = 4,800.00 leaves 3,200.00, above
#   the 1,500.00 threshold, x 1.9500 = 6,240.00. A taxable value of 5,500.00 leaves 700.00, at or
#   below the threshold, so nil.
# * Surcharge, Salary 110,000.00 (single thresholds 101,000.00 and 118,000.00, 1%): No lease is
#   taxed on 110,000.00: 4,288.00 + 19,500.00 + Medicare 2,200.00 + surcharge 1,100.00 = 27,088.00.
#   The quote's taxable salary is 98,000.00: 4,288.00 + 15,900.00 + 1,960.00 = 22,148.00, no tier
#   (98,000.00 is under 101,000.00). Its 6,240.00 of fringe benefits make the test income
#   104,240.00, back in tier 1: surcharge 1% x (98,000.00 + 6,240.00) = 1,042.40, tax 23,190.40.
# * Cost over the term: given up (a full year) 82,912.00 - 70,009.60 = 12,902.40 x 1,461 term days
#   (1 Apr 2025 to 31 Mar 2029) / 365 = 5,164,495.25 minor units, so 51,644.95, plus the 20,000.00
#   residual = 71,644.95.


def compared(facts: StreamFacts, lease: LeaseFacts, **kw: object) -> lc.OptionResult:
    return run(facts, [NO_LEASE, quote(lease)], **kw).options[1]  # type: ignore[arg-type]


def full_year_lease(**kw: int | None) -> LeaseFacts:
    return a_lease(start_on=date(2025, 4, 1), end_on=date(2029, 3, 31), **kw)  # type: ignore[arg-type]


def test_golden_super_on_the_sg_base_after_packaging() -> None:
    no_lease, q = run(a_salary(), [NO_LEASE, quote(a_lease())]).options
    assert minor(no_lease.employer_super) == 10_800_00
    assert minor(q.employer_super) == 9_360_00  # (90,000.00 - 12,000.00) x 12%
    assert "SG base $78,000.00" in q.employer_super.inputs
    assert "after packaging" in q.employer_super.inputs and "12%" in q.employer_super.inputs


def test_golden_super_before_packaging_ignores_the_quotes_pre_tax() -> None:
    q = compared(a_salary(sg_base="before_packaging"), a_lease())
    assert minor(q.employer_super) == 10_800_00
    assert "before packaging" in q.employer_super.inputs


def test_golden_super_for_a_part_year_is_one_rounding_of_the_part_year_base() -> None:
    q = compared(a_salary(), a_lease(start_on=date(2026, 1, 1)))
    assert minor(q.pre_tax) == 5_950_68
    assert minor(q.employer_super) == 10_085_92


def test_the_super_base_is_the_projections_packaging_in() -> None:
    """The comparison's pre-tax packaging is exactly ``income.packaging_in`` for the same lease."""
    lease = a_lease(start_on=date(2026, 1, 1))
    packaging = income.LeasePackaging(
        lease.name, lease.pre_tax, lease.frequency, lease.start_on, lease.end_on
    )
    stream = income.Stream(
        1,
        "Alex salary",
        "salary",
        ALEX,
        aud(90_000_00),
        aud(70_000_00),
        "cash",
        leases=(packaging,),
    )
    q = compared(a_salary(), lease)
    assert income.packaging_in(stream, FY) == q.pre_tax.amount


def test_without_an_sg_rate_only_the_super_line_says_so() -> None:
    q = compared(a_salary(), a_lease(), sg_rate=None)
    assert q.employer_super.amount is None
    assert "Superannuation Guarantee rate" in q.employer_super.inputs
    assert minor(q.tax) == 15_748_00 and minor(q.take_home) == 57_452_00


def test_golden_fringe_benefits_with_a_shortfall_are_grossed_up_and_warned() -> None:
    q = compared(a_salary(), full_year_lease(taxable_value=8_000_00))
    assert minor(q.fringe_benefits) == 6_240_00  # (8,000.00 - 4,800.00) x 1.9500
    assert len(q.fringe_warnings) == 1 and "3,200.00" in q.fringe_warnings[0]
    assert "grossed up by 1.9500" in q.fringe_benefits.inputs


def test_a_shortfall_at_or_below_the_threshold_reports_nothing() -> None:
    q = compared(a_salary(), full_year_lease(taxable_value=5_500_00))
    assert minor(q.fringe_benefits) == 0
    assert "not above the reporting threshold" in q.fringe_benefits.inputs
    assert len(q.fringe_warnings) == 1  # the shortfall is still stated


def test_an_exempt_quote_with_a_nil_taxable_value_has_nil_fringe_benefits() -> None:
    q = compared(a_salary(), full_year_lease(taxable_value=0))
    assert minor(q.fringe_benefits) == 0 and q.fringe_warnings == ()
    assert "nothing is left to report" in q.fringe_benefits.inputs


def test_a_quote_with_no_taxable_value_entered_is_nil_and_says_so() -> None:
    q = compared(a_salary(), full_year_lease(taxable_value=None))
    assert minor(q.fringe_benefits) == 0
    assert "No taxable value is entered" in q.fringe_benefits.inputs


def test_no_lease_has_nil_fringe_benefits_and_no_residual() -> None:
    no_lease = run(a_salary(), [NO_LEASE, quote(full_year_lease(taxable_value=8_000_00))]).options[
        0
    ]
    assert minor(no_lease.fringe_benefits) == 0
    assert no_lease.residual is None and no_lease.cost_over_term is None
    assert no_lease.term_given_up is None and no_lease.term_days is None


def test_without_the_fbt_figures_the_fringe_line_says_what_to_capture_and_counts_nothing() -> None:
    q = compared(a_salary(), full_year_lease(taxable_value=8_000_00), fbt=None)
    assert q.fringe_benefits.amount is None
    assert "Capture the FBT figures" in q.fringe_benefits.inputs
    assert q.fringe_warnings == ()
    # Only its own line: tax, take-home, super and the residual are all still worked out.
    assert q.tax.amount is not None and q.employer_super.amount is not None
    assert q.residual is not None and q.residual.amount is not None
    assert "FBT figures are not captured" in q.tax.inputs and "understated" in q.tax.inputs


def test_golden_a_surcharge_tier_dropped_on_salary_alone_is_undone_by_fringe_benefits() -> None:
    facts = a_salary(gross=110_000_00)
    lease = full_year_lease(taxable_value=8_000_00)
    no_lease, with_fringe = run(facts, [NO_LEASE, quote(lease)]).options
    without = run(facts, [NO_LEASE, quote(lease)], fbt=None).options[1]
    assert minor(no_lease.tax) == 27_088_00  # tier 1 surcharge on 110,000.00
    assert minor(without.tax) == 22_148_00  # taxable 98,000.00: under 101,000.00, no surcharge
    assert minor(with_fringe.tax) == 23_190_40  # 104,240.00 of test income: tier 1 is back
    assert minor(with_fringe.taxable) == 98_000_00  # fringe benefits are not taxable income
    assert "6,240.00 are counted in the surcharge income" in with_fringe.tax.inputs
    assert minor(with_fringe.tax_saved) == 27_088_00 - 23_190_40


def test_golden_cost_over_the_term_holds_one_full_year_across_the_term() -> None:
    facts = a_salary(gross=110_000_00)
    q = compared(facts, full_year_lease(taxable_value=8_000_00))
    assert minor(q.given_up) == 12_902_40  # 82,912.00 - 70,009.60
    assert q.term_days == 1_461  # 1 April 2025 to 31 March 2029, both counted, one leap day
    assert minor(q.term_given_up) == 51_644_95  # 12,902.40 x 1,461 / 365, rounded once
    assert minor(q.residual) == 20_000_00 and q.residual_on == date(2029, 3, 31)
    assert minor(q.cost_over_term) == 71_644_95
    assert "at FY 2025-26's figures" in q.term_given_up.inputs  # type: ignore[union-attr]
    assert "a stated figure" in q.cost_over_term.inputs  # type: ignore[union-attr]
    assert "not a modelled cash flow" in q.residual.inputs  # type: ignore[union-attr]


def test_golden_a_term_with_part_years_at_each_end_uses_the_selected_full_year() -> None:
    lease = a_lease(start_on=date(2024, 10, 1), end_on=date(2027, 3, 31), taxable_value=None)
    q = compared(a_salary(), lease)  # FY 2025-26 is the one full year in force
    assert q.lease_days == 365 and q.term_days == 912  # 365 + 365 + 182
    assert minor(q.given_up) == 12_960_00  # 70,412.00 - 57,452.00, as the first golden
    assert minor(q.term_given_up) == 32_382_25  # 12,960.00 x 912 / 365 = 32,382.2466
    assert minor(q.cost_over_term) == 32_382_25 + 20_000_00


def test_a_year_that_is_not_full_for_the_quote_gives_no_cost_over_the_term() -> None:
    lease = a_lease(start_on=date(2025, 10, 1), end_on=date(2028, 3, 31))
    q = compared(a_salary(), lease)  # FY 2025-26: 273 of 365 days
    assert q.cost_over_term is not None and q.cost_over_term.amount is None
    assert "not a full year in force" in q.cost_over_term.inputs
    assert q.term_given_up is not None and q.term_given_up.amount is None
    assert q.residual is not None and q.residual.amount is not None  # the residual still shows


@pytest.mark.parametrize("missing", ["start_on", "end_on"])
def test_a_quote_with_no_start_or_end_says_the_term_is_missing(missing: str) -> None:
    lease = full_year_lease()
    q = compared(a_salary(), lease.__class__(**{**lease.__dict__, missing: None}))
    assert q.term_days is None
    assert q.cost_over_term is not None and q.cost_over_term.amount is None
    assert "start and end dates" in q.cost_over_term.inputs


def test_without_tax_tables_the_cost_over_the_term_is_missing_but_the_residual_shows() -> None:
    q = compared(a_salary(), full_year_lease(), rules=None, note="No tax tables for FY 2027-28.")
    assert q.cost_over_term is not None and q.cost_over_term.amount is None
    assert "No tax tables" in q.cost_over_term.inputs
    assert minor(q.residual) == 20_000_00
    assert minor(q.employer_super) == 9_360_00  # super needs only the SG rate


def test_the_exclusions_are_listed_and_no_longer_name_the_surcharge() -> None:
    result = run(a_salary(), [NO_LEASE, quote(a_lease())])
    text = " ".join(result.exclusions)
    for fragment in ("resale", "time value", "Division 293", "EV exemption", "no car"):
        assert fragment in text.replace("No lease also means no car", "no car")
    assert "surcharge effects" not in text
    assert "surcharge" not in " ".join(o.tax.inputs for o in result.options).replace(
        "Medicare levy and surcharge", ""
    ).replace("surcharge income", "").replace("surcharge may", "")


@given(
    pre_tax=st.integers(min_value=0, max_value=2_000_00),
    post_tax=st.integers(min_value=0, max_value=2_000_00),
    taxable=st.one_of(st.none(), st.integers(min_value=0, max_value=30_000_00)),
    residual=st.integers(min_value=0, max_value=60_000_00),
)
def test_cost_over_the_term_is_the_term_figure_plus_the_residual_once(
    pre_tax: int, post_tax: int, taxable: int | None, residual: int
) -> None:
    lease = full_year_lease(
        pre_tax=pre_tax, post_tax=post_tax, taxable_value=taxable, residual=residual
    )
    q = compared(a_salary(), lease)
    assert minor(q.cost_over_term) == minor(q.term_given_up) + residual
    assert minor(q.residual) == residual
    assert minor(q.fringe_benefits) >= 0


# --- year by year (#184) -------------------------------------------------------------------
#
# A quote of 1,000.00 pre-tax and 400.00 post-tax a month from 1 February 2026 to 31 January 2028 on
# a Salary of 90,000.00 (the same hand-worked tables as above): 150 days of FY 2025-26 (1 Feb to
# 30 Jun), all of FY 2026-27 and 215 days of FY 2027-28 (1 Jul to 31 Jan, a 366-day leap year).
#
# * FY 2025-26 (365 days): pre-tax 1,200,000 x 150 / 365 = 493,150.68 -> 4,931.51; post-tax
#   197,260.27 -> 1,972.60; taxable 85,068.49 (taxed on 85,068): 4,288.00 + 30% of 40,068
#   (12,020.40) + 2% Medicare (1,701.36) = 18,009.76; take-home 85,068.49 - 18,009.76 - 1,972.60
#   = 65,086.13; given up 70,412.00 - 65,086.13 = 5,325.87.
# * FY 2026-27 (a full year): 12,960.00, the full-year golden above.
# * FY 2027-28 (366 days): pre-tax 1,200,000 x 215 / 366 = 704,918.03 -> 7,049.18; post-tax
#   281,967.21 -> 2,819.67; taxable 82,950.82 (taxed on 82,950): 4,288.00 + 30% of 37,950
#   (11,385.00) + 1,659.00 = 17,332.00; take-home 82,950.82 - 17,332.00 - 2,819.67 = 62,799.15;
#   given up 70,412.00 - 62,799.15 = 7,612.85.


def rules_for(fy: int) -> TaxRules:
    """The same invented tables labelled for another year (the tax engine checks the label)."""
    return replace(RULES, financial_year=fy)


TABLES = {2026: RULES, 2027: rules_for(2027), 2028: rules_for(2028)}
SPAN_START, SPAN_END = date(2026, 2, 1), date(2028, 1, 31)
TERM_GOLDEN = {2026: 5_325_87, 2027: 12_960_00, 2028: 7_612_85}


def term_quote() -> lc.Option:
    return quote(a_lease(start_on=SPAN_START, end_on=SPAN_END))


def series_for(
    tables: dict[int, TaxRules], options: list[lc.Option] | None = None, years=(2026, 2027, 2028)
) -> tuple[lc.YearRow, ...]:
    facts = a_salary()
    opts = options or [NO_LEASE, term_quote()]
    return lc.year_series(
        years,
        lambda fy: run(
            facts,
            opts,
            fy,
            rules=tables.get(fy),
            note="" if fy in tables else f"No tax tables for FY {fy}.",
        ),
    )


def test_golden_year_by_year_over_a_term_with_a_part_year_at_each_end() -> None:
    rows = series_for(TABLES)
    assert [r.financial_year for r in rows] == [2026, 2027, 2028]
    for row in rows:
        (point,) = row.points  # the quote; No lease is the baseline
        assert point.given_up == aud(TERM_GOLDEN[row.financial_year])
        assert point.gap_reason == ""
    assert [r.points[0].lease_days for r in rows] == [150, 365, 215]
    assert [r.points[0].part_year for r in rows] == [True, False, True]


def test_each_year_equals_the_single_year_comparison() -> None:
    tables = TABLES
    facts = a_salary()
    for row in series_for(tables):
        single = run(
            facts, [NO_LEASE, term_quote()], row.financial_year, rules=TABLES[row.financial_year]
        )
        assert row.points[0].given_up == single.options[1].given_up.amount  # type: ignore[union-attr]
        assert row.points[0].lease_days == single.options[1].lease_days


def test_a_year_without_tax_tables_is_a_gap_with_its_reason_not_filled() -> None:
    rows = series_for({2026: RULES, 2027: rules_for(2027)})  # none for 2028
    last = rows[2].points[0]
    assert last.given_up is None
    assert "2028" in last.gap_reason and last.part_year is True
    assert rows[1].points[0].given_up == aud(12_960_00)  # the year before is untouched


def test_a_lease_not_in_force_is_a_gap_and_a_salary_not_in_force_has_no_points() -> None:
    current = a_lease("Current", start_on=date(2025, 7, 1), end_on=date(2026, 6, 30))
    keep = lc.Option("current", "Keep current", lc.CURRENT, (current,))
    rows = series_for(
        {2026: RULES, 2027: rules_for(2027)}, [NO_LEASE, keep, term_quote()], years=(2026, 2027)
    )
    assert [p.given_up is None for p in rows[0].points] == [False, False]
    assert rows[1].points[0].given_up is None and "not in force" in rows[1].points[0].gap_reason
    assert rows[1].points[1].given_up is not None
    ended = lc.year_series(
        (2026,),
        lambda fy: lc.compare(
            a_salary(end_on=date(2025, 6, 30)), [NO_LEASE], fy, ALEX, BORN, RULES, "", "au/test"
        ),
    )
    assert ended[0].points == ()


def test_the_years_run_from_the_earliest_start_to_the_latest_end() -> None:
    choice = lc.year_choice((None, None), [(SPAN_START, SPAN_END)], date(2026, 12, 17))
    assert choice.years == (2026, 2027, 2028)
