# 0040. Super returns: own return, option-mix return and plan return

**Status:** Accepted
**Date:** 2026-12-22
**Issue:** #199 (epic #10, milestone Super returns; unblocks #200 and #201)

## Context

#10 asks whether the plan's return for super is realistic. The household already records, per Account and
financial year, the fund's balance roll and Investment options (ADR-0025). ADR-0030 section 10 gave the
projection a per-asset-class return (`asset_class_return`, resolved by the pure `blended_rate`) and mapped
each Investment option to an Instrument with an Exposure profile. What is missing is a returns result
that sets three figures side by side for one Account and year, and the decisions behind them: names,
where the fund's published option returns live, which single plan figure to show, the exact method, and the
edge cases. `Rate` (`core/rate.py`) holds an exact ratio as integer parts per million; `round_div` is
the one rounding (half to even). Nothing here needs a float.

## Decision

### 1. Vocabulary (added to `CONTEXT.md` with this ADR)

- **Own return**: an Account's return for a financial year by the simple method, from its Super statement.
- **Option-mix return**: the return the Account would have had if each Investment option it held earned
  its **Published return**, weighted by year-end value. A reference, not a target. "Benchmark" is not
  used (it is in Target allocation's _Avoid_ list and implies a market index).
- **Published return**: the fund's stated 1-year return for one Investment option and financial year, as
  printed on the Super statement.
- **Plan return**: the return the Projection assumes for the Account's current mix (section 4).

### 2. Where Published returns live: on the Super statement's option rows

`super_statement_option` gains one nullable column, `published_return_ppm` (integer, a `Rate`'s ppm; `NULL`
is "not stated", not zero; CHECK above -1,000,000 and at most 1,000,000). The owner enters it on the
statement form beside each option line; the same `position.super_statement` Fill target gains an optional
`published_return` column on its `options` row group, so a Document profile reads it from the fund's PDF
(the statement already prints it beside the option). A correction supersedes the statement and its option
lines as before (ADR-0025 section 4); nothing else changes.

Why not reference data per option and financial year: Option names are free text per fund (ADR-0025 s5),
so a shared table needs its own name matching and a second entry screen, for a household with a handful of
Accounts where each year's statement already prints the number. The statement keeps the figure with the
evidence it came from (Document link, ADR-0024), keeps the Fill target and profiles one form, and needs
no new service or screen. A shared per-option table can come later without breaking this (it would fill
these rows).

**A column type gap.** The `percent` Document profile column kind refuses a negative figure
(`documents/amounts.py`); a published return can be negative. Add a `signed_percent` column kind (parses as
`percent`, allows a leading minus, same 4-place limit, same range as `Rate`), declared by the target's
column. `percent` is unchanged.

**A missing return is "incomplete".** If any option with a non-zero value has no Published return, the
option-mix return is not calculated; the card says "Incomplete: enter the published return for
{option names}" and lists which. Never a guess, never the mean of the others, never the plan return.
A statement with no option lines says "No option mix on this statement". Existing statements have
`NULL` in the new column, so they show incomplete until entered.

### 3. Method and arithmetic (pure, in `capabilities/position/super_returns.py`)

All integer, on minor units; the result is a `Rate` (ppm); rounding happens once, by `round_div`;
display rounding to 2 decimal places of a percent is the UI's.

- **Own return** = `investment_returns / (opening + (contributions_in - withdrawals) / 2)`. Implemented as
  `round_div(investment_returns_minor * 2 * 1_000_000, 2 * opening_minor + contributions_in_minor - withdrawals_minor)`.
  The four inputs (opening, contributions in, withdrawals, investment returns) are listed with the
  statement they came from. Withdrawals are the statement's, which include contributions tax and fees
  taken out of the account, so own return can sit below a fund's headline figure (stated in the Guide).
- **Option-mix return** = `round_div(sum(value_minor_i * published_ppm_i), sum(value_minor_i))` over the
  statement's option lines, where `value_minor_i` is the stated year-end value (never units x price).
  An option line with zero value needs no Published return and is ignored.
- **Gap** = own return minus option-mix return, in ppm.

**Edge cases: the card says what it cannot do, never a number.**

| Case | Own return | Option-mix return |
|---|---|---|
| Opening balance is nil (a first or part year) | "Not calculated: no opening balance" | n/a |
| Denominator `2*opening + in - out` is zero or negative | "Not calculated: the money out was larger than the base" | n/a |
| Result at or beyond +/-100% (outside `Rate`) | "Not meaningful" | n/a |
| Sum of option values zero or negative | n/a | "Not calculated: no option value" |
| No option lines | n/a | "No option mix on this statement" |
| Any valued option lacks a Published return | n/a | "Incomplete", with the options named |
| A statement is not recorded for the year | the year has no row | no row |

A Super statement is always one whole financial year (ADR-0025), so there is no other partial year; a
fund joined part-way through shows as opening nil. Simple-method assumptions are stated on screen: money
in and out is assumed spread evenly, so a large lump sum or an option switch moves the answer. The
reference return weights by **year-end** value, a stated simplification.

### 4. The plan return: one figure per Account, from the Likely Scenario

- **One figure per Account**, not per year: it is the return the Projection would use for this Account's
  money **today**, shown as the same dot (and a horizontal reference line) in every year. Assumptions are
  not versioned by date, so what the plan "assumed" in a past year is not recoverable, and the card says it
  is the current plan's figure.
- **Derived with the engine's own function.** Take the Account's `account_look_through` by asset class on its
  latest Super statement date, group it as `projection._year_mix` does (asset classes; No profile, Not
  classified, Unallocated and Not analysed as fallback money), and pass it to `returns.blended_rate` with the
  `asset_class_return` values and the superannuation Category `return_rate`. No new maths; the card cannot
  disagree with the projection about the same mix.
- **Scenario: Likely** (the seeded Scenario with key `likely`, which states no overrides, so it is the
  Household default), resolved with `scenarios.resolve_for`. Best and Worst are not shown (no Scenario
  picker in this milestone). If `return_basis` is `category`, the plan return is the Category `return_rate`
  and says so. If there is no Likely Scenario, the plan return says so and shows nothing.
- **Provenance shown** behind the disclosure, from `ClassUsed`/fallback as a saved run lists them: the
  Scenario and layer, each asset class with its weight and return, the fallback money with the reason and
  the Category rate it took, and the profile's `as_at`.
- **Home.** Because it needs Look-through and the projection's Assumptions, the assembly lives in
  `capabilities/projection/` (the layer above `lookthrough` and `position`); the pure calculations in
  section 3 live in `position`, which cannot import upward.

### 5. Tolerance and the gap message

- `RETURN_GAP_TOLERANCE = Rate(10_000)` (1 percentage point), a named constant in
  `position/super_returns.py`. The gap message appears only when both figures exist and
  `abs(gap) > RETURN_GAP_TOLERANCE` (strictly greater). It sits beside the figures and judges nothing
  further: it never changes an Assumption (AGENTS.md rule 3, tolerant judgments).
- The message names the usual causes: a large lump sum in or out, an option switch part-way through the
  year, fees and tax taken out of the account, and contributions that were not spread evenly through the
  year; and that the fund's published return is net of its own fees and tax and the simple method is not
  date-weighted. Wording is the Developer's; the causes list is one constant so tests can assert it.
- Within tolerance: no message. One figure missing: no gap and no message (the card already says why).

### 6. API and presentation

- One read endpoint over the Account, `GET /api/accounts/{id}/super-returns`: per financial year (newest
  first), `own_return` (ppm or a reason code), its four inputs and statement id, `option_mix_return` (ppm
  or a reason code, with each option's value, Published return and weight), `gap` and `gap_flagged`, plus
  once per Account the `plan_return` with its source. Reason codes are enumerated strings, not prose. The
  UI maps them to words. A non-super Account is refused. Nothing is stored; the view is calculated on
  request.
- **Understanding first.** A card on the super Account page: a plain-language headline (for the latest year:
  "Your super earned about X%, the plan assumes Y%") over a dot chart on one percentage axis, one row per
  financial year with an Own, an Option-mix and a Plan dot in fixed colours (the chart kit, ADR-0031). Each
  figure's working sits behind a disclosure. **No new iconography or design-language addition.** The three
  dots must not be distinguished by colour alone (shape or label too).

## Consequences

- One column and one returns calculation answer #10; the plan figure reuses the engine's function, so it
  cannot drift from the projection.
- An existing statement shows "incomplete" for the option-mix return until its Published returns are typed or
  read, which is the honest state.
- The plan return is today's, not history's. A change of Scenario defaults moves the dot in every year.
- Forecloses: a shared per-option returns table (for now); averaging, imputing or defaulting a missing
  Published return; per-year plan figures.

## Not decided here / routine follow-on

Not built: money-weighted or time-weighted returns; periods other than a financial year; fetching
published returns from fund websites; comparing funds; changing an Assumption from the result; a Scenario
picker; a stored result or audit entry (it is a live view); a new sidebar entry.

For the Developer:

- **#200:** the pure `own_return` function in `position/super_returns.py` with unit golden tests (a typical
  year with its four inputs, a negative return, opening nil, a zero and a negative denominator, a result
  beyond +/-100%); the projection-side assembly of the plan return (an integration test only for the
  query: the Account's mix and the Likely resolve; the blend itself is unit-tested already); one API test
  for shape, a non-super Account and auth; regenerate the API client; the card, headline and own and plan
  dots with their disclosure, light and dark at 390px and desktop; the synthetic household gains at least
  two financial years of Super statements for a super Account (invented roll values, option lines and
  Published returns); the Guide's super page explains the method and why it differs from the fund's own
  figure.
- **#201:** the migration (add the nullable `published_return_ppm` with its CHECK to
  `super_statement_option`; confirm the immutability triggers still hold and `alembic check` is clean), the
  model, the option-line API input and the form field, the `published_return` column on the Fill target
  with the `signed_percent` kind and a test that a profile reads a negative return; the pure option-mix
  return and gap with unit golden tests (within and beyond tolerance, a missing return gives incomplete,
  zero-value option ignored, no options); the third dot and the gap message; fixture statements carrying
  Published returns, one year within tolerance and one beyond it so both messages show; the Guide.
- **Test layers:** unit for every calculation above; one API test; integration only where a query needs it,
  with `integration` share of tier 1 time not rising (AGENTS.md pyramid rule).
- The chart's per-year row order, the exact headline wording and the plan-return provenance layout are the
  Developer's, within `docs/ui-conventions.md`.
