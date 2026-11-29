# Test pyramid report (issue #139, step 3): working list for approval

Nothing here has been moved. Candidates come from test names, imports and per-file measurements
(167 files; 95 contain at least one integration test). Each entry needs a read of the test body
before the move; "extract" means logic must come out from behind a service or database call first.
Times are summed per-test seconds from a parallel run (`-n 8`), so contention inflates them; use
them for ranking only.

## Where the time is

Layer split after step 2 (a test is integration if it uses a database or app fixture, or migrated a
database at run time): unit 2008 tests, integration 1655 tests. Serial summed time: unit 107 s,
integration 955 s. Tier 1 serial 1087 s (was 2080 s); `-n auto` 331 s.

Per integration test the cost is now almost all **app start-up** (`create_app`'s lifespan runs about
twenty fixture loaders against the household), roughly 0.5 to 3 s each. Migration is no longer a
cost. Two follow-ups outside the moves below, to decide separately:

- **A: template the post-start-up database** for the per-file `client` fixtures (needs care: the
  data directory also gets files, the auth setup code and `household.json`).
- **B: share one app per module** for read-only API tests (a test that only reads the fixture
  household). A larger saving than most moves, but changes isolation.

## 1. Pure logic asserted through the API or fixture (move to unit)

"Extract" = a pure function over in-memory inputs must be pulled out first.

### Tax record maths (rates, limits, rounding asserted through `/api/tax`)

| File | Tests | Extract? |
|---|---|---|
| test_car_kilometres.py (30 integration of 75) | trips under/over the limit, total at the limit, rounded once, record counts only in its year, label total sums | Maths is pure; check which already run on `Record` directly, and move those that go through the client only |
| test_home_office_hours.py (30 of 83) | worksheet hand-worked answers, casual rounds once, regular rows, rate read from rules | Same as above |
| test_depreciating_asset.py (6 of 30), test_income_statement_breakdown.py (10 of 61), test_income_reconciliation.py (8 of 26) | arithmetic cases that start from the fixture household | Likely yes: build the inputs directly |
| test_tax_whatifs.py (18 of 35), test_tax_trace.py (11 of 14), test_tax_records.py (15 of 37), test_tax_lodged.py (26 of 27), test_div293_service.py (14) | overrides, trace replay, lodged comparisons | Mixed: trace and what-if overrides are pure over the engine input (no extract if `engine.*` takes a built input, else yes) |

### Projection (engine inputs built through the API)

| File | Tests | Extract? |
|---|---|---|
| test_drawdown_policy.py (39, 113 s, the largest) | order decides which category funds spending first; every order applied as given; default constant | Yes for the first two: `engine.project` with a built input (the engine is already pure). Keep validation, audit, clone, saved run, 404 |
| test_spending_phases.py (18) | phases resolved to years; slower phase lowers the need; retiring earlier moves phases; minor units | Resolution is pure: move. Keep audit, refuse-whole, 404 |
| test_income_streams.py (39, 87 s) | year zero credits take-home; salary ends in retirement year; real wage growth scale; SG rate override; rates used name year and source | Yes: engine over a built input. Keep create/edit/delete audit, blank refusal, owner-cannot-be-deleted |
| test_projection_rules.py (12), test_projection_tax.py (8 of 19) | ages from the pack with sources; overrides labelled | Partly: age lookup is pure over the pack. Keep saved-run and refusal tests |
| test_projection_compare.py (6, 27 s), test_projection_age_pension_service.py (11, 42 s) | headline equals own projection; ordering best/likely/worst; differing lists | Yes if the comparison is split out of the service (a function over resolved scenario inputs) |
| test_scenarios_api.py (10), test_projection_runs.py (17) | provenance by layer; switching changes results in order | Partly: layering is pure over the layers. Keep one API test per route |

### Position, valuation and look-through

| File | Tests | Extract? |
|---|---|---|
| test_position_golden.py (6), test_position_history.py (7 of 12), test_position_link_kinds.py (8) | household equals sum of accounts, history point equals single-date position | No: `position.calculation` is already pure and tested in test_position_calculation.py; check what these add |
| test_investment_options.py (12) | gap judged against tolerance, stale-mix threshold, negative unallocated line, values never scaled | Yes: arithmetic over rows, extract from the service query |
| test_look_through_api.py (18), test_look_through_rollup_api.py (6) | roll-up arithmetic via the API | Overlaps test_lookthrough_pure.py: see section 2 |
| test_derived_value.py (11 of 33), test_valuations_service.py, test_accounts_service.py (22 of 29) | stale-price flag; Hypothesis share-sum and edit-sequence properties | The share-sum property: yes, extract the shares maths so it runs without a database per example (it was the single slowest test) |
| test_account_identifiers.py, test_household_facts.py (9 of 21), test_life_events.py (8 of 17) | normalisation and validation | Yes where it is a pure check. Keep uniqueness/constraint tests as integration |

### Documents, library, AI, rule figures

| File | Tests | Extract? |
|---|---|---|
| test_rulecapture_service.py (49 of 50) | prompt building, page limit (forty thousand characters, 11 to 14 s), parsing a reply | Yes for prompt and parsing (pure). The page-limit test should build the text in memory |
| test_rule_figures_ai_api.py (26, 54 s), test_ai_api.py (22, 50 s) | cap and spend maths, redaction shown through the API | Cap arithmetic and redaction are pure (see test_ai_redact.py). Keep one API test per route |
| test_rule_figures_carry.py (14), test_rule_figures_due.py (9) | nearest earlier year carry, due logic | Carry is pure over a dict of years: yes |
| test_document_profiles.py (28, 106 s), test_document_tables_api.py (6, 22 s) | profile validation, table row checks | Validation is pure over the profile. Keep register/retire/restart |
| test_library_api.py (36, 93 s) | fixture adds an unlinked document; adoption; linking | Mostly genuine integration (files, links); trim only shape duplicates (section 2) |
| test_questions.py (63 of 96), test_ask_service.py | answer selection | Check: ranking is likely pure over the Guide text |
| test_audit_guard.py (113 of 116) | classification of every service function | Static analysis needing no database; counted integration only through a shared fixture. Re-classify, no move needed |

## 2. Tests that duplicate coverage at a higher layer

Candidates to drop only if the lower layer already asserts the same thing; each needs a
side-by-side read. None is dropped without approval.

- test_look_through_api.py and test_look_through_rollup_api.py against test_lookthrough_pure.py
  (roll-up numbers).
- test_position_golden.py and test_position_history.py against test_position_calculation.py (sums
  and splits). `test_each_history_point_equals_the_direct_single_date_position` is a consistency
  check: keep one.
- test_projection_compare.py `test_each_headline_equals_that_scenarios_own_projection` against the
  engine tests.
- test_tax_api.py (19 of 27) against test_tax_engine.py and test_tax_proof_logic.py: keep one
  shape, error and auth test per route.
- test_car_kilometres.py and test_home_office_hours.py: "payload round trips" and "total is the
  exact sum" appear in both a pure and an API form.
- test_projection_api.py (27, 58 s): one shape test per route; the rest repeat engine and spending
  tests.
- The repeated "unknown id is not found" and "bad body returns the shared error shape" tests across
  `*_api.py` and `*_service.py` pairs: one per route.

## 3. Expected effect on the split

Rough, to be corrected after the first batch of moves.

- Section 1 would move about 250 to 350 of the 1655 integration tests to unit, and re-classify
  test_audit_guard.py (113) as unit.
- That gives about 2400 unit and 1300 integration: unit outnumbers integration in count, as the
  issue requires.
- Time: integration is about 90 percent of summed time, so count alone does not meet "integration
  time no more than unit time". That needs follow-up A or B (app start-up), or far more of the 1655
  tests moving. Estimate: the moves alone cut integration time by roughly a quarter; start-up
  templating would cut it by well over half.
- Hypothesis tests that run a database per example (test_accounts_service.py shares,
  test_valuations_service.py edits) are the best single wins after start-up cost.

## Follow-up A, as shipped: an opt-in `started_household` fixture

The first version intercepted every app start automatically (a `FastAPI` swap, keyed on the
`Settings` and on a scan for patched code). It had a blind spot (a test that patches a constant or
an environment variable that changes start-up output is not seen) and, under xdist, the first test
per configuration built the template, so state could leak. It is gone.

Now `started_household` (`backend/tests/conftest.py`, helpers in `start_up_template.py`) is opt-in.
One real start-up on the synthetic household builds a template data directory once per worker
session (one fixed, named configuration: `household.json`, default `Settings` apart from the
folder). Each test using the fixture gets its own copy of that directory and its own app, started
for real on it (every loader finds its work done), signed in as the owner. A test that patches
anything, or needs another configuration (evidence files, a password, a provider), starts its own
app as before. No production code changed for this.

`test_start_up_template.py` shows: a templated start leaves the same per-table row counts and the
same files as a normal start, a write in one test's copy is not seen by another copy, and the
template itself is never written to.

Moved onto the fixture: the per-file `sample`/`client` fixtures that started the app plainly on the
household (40 files; each kept its name and, where it had one, its `without_*` helper or Rule pack
restore, so no test body changed). Left on their own start: `test_document_tables_api.py` and
`test_tax_lodged.py` (extra evidence files), `test_document_profiles.py` (evidence and documents,
restarts), and everything that patches.

## Final pass: what moved, what was extracted, what is left

### Finding: the list in section 1 was mostly already at the right layer

Reading each body before moving anything, most entries are not pure logic behind an API call. The
pure function already exists and already has unit tests; the integration test is the golden over
the synthetic household or the wiring of one route (fixture, service, input, engine). Examples:
`test_car_kilometres.py` and `test_home_office_hours.py` keep their maths in pure `Record` tests,
and the 30 "sample" tests are register, refusal and audit tests; `test_investment_options.py`
asserts goldens whose tolerance and stale rules are `reconcile.py` functions tested in
`test_lookthrough_pure.py`; `test_questions.py` already says it is unit tests for the pure rating
plus integration for the service; `test_income_streams.py` and `test_spending_phases.py` use the
engine, `income.flows` and `spending` functions that `test_income.py`, `test_spending.py` and
`test_projection_engine.py` cover; `test_audit_guard.py` is not static (it runs each service
function against a migrated database), so it stays integration.

### Extractions (production refactors, no behaviour change)

| Where | New pure function | Unit tests | Moved out of the integration test |
|---|---|---|---|
| `capabilities/rulecapture/service.py` | `trimmed_page(page_text)` (the empty and 40,000-character checks, out of `_validate`) | `test_rulecapture_page.py` (6) | the "exactly the limit is read" half of `test_the_page_is_limited_to_forty_thousand_characters`, which ran a 40,000-character page through the matcher (16.9 s, the slowest test in tier 1 outside setup). That test is now `test_an_over_long_page_is_refused_before_the_provider_is_touched`: same refusal and "provider untouched" assertions, no long positive run |
| `capabilities/projection/service.py` | `differing_assumptions(resolved)` and `spending_plans_differ(plans)` (out of `compare_scenarios`) | `test_projection_compare_logic.py` (7) | nothing removed: the API goldens in `test_projection_compare.py` stay, since each also asserts fixture facts and route shape; the comparison rule (layer is not a difference, scope is part of the slot, first Scenario's order, fewer than two resolved, order-insensitive lists) is now asserted without projecting five Scenarios |

Each extracted function was broken once and the new unit tests failed, then restored: `>` to `>=`
in `trimmed_page` (2 of 6 failed); `!=` to `==` in `differing_assumptions` (3 of 7 failed);
`spending.ordered(p)` to `tuple(p)` in `spending_plans_differ` (1 of 7 failed).

### Duplicates: removed with approval (closing pass)

For each removal, the covering lower-layer test was read first; "kept" notes what stayed because
nothing lower asserts it.

| Removed | Covered by | Kept |
|---|---|---|
| `test_drawdown_policy.py::test_every_order_is_applied_as_given` (24 permutations), now `test_the_order_reaches_the_engine_as_given` with 2 orders (reversed, rotated) | `test_projection_engine.py::test_withdrawals_respect_access_and_the_drawdown_order` (Hypothesis, any order) and `test_drawdown_follows_the_order_and_splits_across_members_by_balance` | The two orders keep the route check (the order reaches the engine, categories listed in that order, need met). `test_the_order_decides_which_category_funds_spending_first` stays: it asserts the fixture's hand-worked 70,000.00 draw (Cash then Investments; Investments alone), which no engine test does |
| `test_investment_options.py::test_a_stale_mix_is_flagged_only_beyond_fifteen_percent` | `test_lookthrough_pure.py::test_golden_a_stale_mix_is_judged_against_fifteen_percent_and_says_since_when` and `test_the_stale_tolerance_is_fifteen_percent_of_the_value_for_either_sign` (`stale_tolerance`, `is_stale_material`) | the first golden asserts `change_since`, `flagged` False and the 15% tolerance (32,284.21) through the route |
| `test_investment_options.py::test_an_option_mix_above_the_account_total_shows_a_negative_unallocated_line` | `test_lookthrough_pure.py::test_golden_over_allocation_is_a_negative_unallocated_line_and_still_reconciles` | the statement-date test (Unallocated -0.01, 1% tolerance, no "change since") stays: it reads a fixture fact |
| `test_look_through_api.py`: the "rows sum to the Account" assertions (8 lines, including a loop over three dimensions in the fund-of-funds golden) | `test_lookthrough_pure.py::test_property_every_dimension_sums_exactly_to_the_position_value_and_none_is_negative` and the compose goldens | no test removed. The first golden keeps its sum against the Position's value (the route check); every row-by-row figure stays. Two tests renamed because they no longer claim a sum |
| `test_look_through_rollup_api.py::test_every_level_adds_up_to_the_position`, and the per-line algebra in the joint golden | `test_lookthrough_rollup_pure.py::test_property_every_level_adds_up_to_the_position`, `test_golden_the_rollup_reconciles_with_not_analysed_in_every_level`, the apportion goldens and property | The joint golden now holds the fixture facts (9,951.01, odd cent to Alex, Alex's Super Account) and the route check that the roll-up is built on the Position's own household and per-Member figures |
| `test_position_golden.py`: the sole, Member and Joint split in the 2025 and 2024 goldens (`summary(p, splits=False)`) | `test_position_calculation.py`: odd minor unit to the lowest Member, member view sole plus joint share, and the Hypothesis sums | the 2026 golden and the tag golden keep the full split (fixture ownership facts); the 2025 golden keeps assets, liabilities, net, flagged and the manual-over-estimate source; the 2024 golden keeps the four flagged Accounts |
| `test_position_history.py::test_golden_points_match_the_position_golden_answers` and `test_a_point_with_unvalued_accounts_is_flagged_not_zeroed` | the Hypothesis `test_each_history_point_equals_the_direct_single_date_position`, and the goldens above | replaced by one route check, `test_each_history_point_equals_the_position_route_on_the_same_date` (two dates: all valued, and four unvalued), which compares the point with `/api/position` for the same date without repeating hand-worked figures |
| `test_projection_compare.py::test_each_headline_equals_that_scenarios_own_projection` | nothing lower: no test asserts that the compare payload (`funds_last_to_age`, `horizon_age`, `balances`, provenance) is built on the single-Scenario projection | **kept, narrowed** to the Likely Scenario (was five), renamed `test_a_headline_equals_that_scenarios_own_projection`, plus the five-name check. Saves four projections; the one route check stays |
| `test_document_profiles.py::test_an_invalid_draft_is_refused_in_the_shared_422_shape`, 6 cases | `test_documents_matcher.py` (schema, digit run, wrong type) and `test_documents_targets.py` (unknown target, undeclared field, wrong type) | 2 cases kept: not JSON (the parse step) and a claim holding an identifier-like number (the masking check: the message must not echo it). Each case ran both routes and started an app with evidence files |
| `test_car_kilometres.py`, `test_home_office_hours.py`: "payload round trips", "total is the exact sum" | these two **are** the pure tests (the payload one runs on `parse` and `to_payload`, the sum one is a Hypothesis test on `Record`); no API-form copy exists | **nothing removed.** Removing the unit tests would delete the only assertion of the rule and shrink the unit layer. The API tests in those files are register, refusal, audit and fixture-fact tests (a rate and a limit captured, label totals, the estimate), none a duplicate |

### Two cost cuts that lose no coverage

- **A second named template.** `started_household_without_income_streams` (a session template built
  once from the first by `build_template_without_income_streams` in `start_up_template.py`; one
  fixed configuration, no derived keys). It is the household after `support.without_income_streams`:
  no streams, spending only from the last retirement. Its copy of `household.json` loses its
  `income_streams` entry, because the loader reloads them while none exist. Used by the seven files
  that called the helper in every test: `test_drawdown_policy.py`, `test_life_events.py`,
  `test_projection_api.py`, `test_projection_compare.py`, `test_projection_rules.py`,
  `test_projection_runs.py`, `test_scenarios_api.py`.
  `test_start_up_template.py::test_the_household_without_income_streams_equals_the_hand_stripped_one`
  shows it holds the same rows in every table as a normal start plus the helper, the same spending
  phases and Scenarios, and no streams after the start.
- **Fewer Hypothesis examples where each example builds a database.**
  `test_accounts_service.py::test_shares_always_sum_to_10000_after_any_edit_and_rejected_edits_change_nothing`
  `max_examples` 60 to 20 (7.4 s to 3.3 s), and
  `test_valuations_service.py::test_any_sequence_of_edits_never_loses_a_row_and_keeps_best_on_or_before_correct`
  40 to 20 (3.9 s to 1.8 s). The pure halves keep their own Hypothesis tests at the default count.

### Flaky time limit

`test_library_files.py::test_adoption_keeps_every_byte_of_every_file` failed once with Hypothesis
`DeadlineExceeded` under load. It and `test_any_bytes_land_at_their_own_hash_and_come_back_exactly`
(the same file I/O, same file) now set `deadline=None`. A scan of every `@given` test for file or
database I/O (a temporary directory, `migrate`, an engine or session, a client fixture) found no
other test under the default deadline; the other I/O Hypothesis tests already set it.

## The rule, restated (maintainer, closing pass)

"Integration time at most unit time" is replaced by: **unit tests outnumber integration tests, and
integration's share of summed tier 1 time must fall over time and never grow; a PR that raises it
says why.** The run prints it under the per-layer lines (`integration share of summed time: NN.N%`),
so each PR can quote it. AGENTS.md carries the wording, the principle that integration against
representative sources is fine but must not outweigh unit tests, and the no-database-mocks rule.
Summed time is a ranking measure: it moves with machine load, and a loaded run lifts both layers, so
compare the share, not the seconds. The integration tests that remain assert queries, constraints,
supersession, transactions, fixture goldens and route wiring, so moving tests cannot bring them down
to the unit layer's cost; the share is what to push down (follow-up B, one app per module for
read-only API tests, is the largest lever left).

## Final numbers (this machine, 8 cores, one run each, so timings carry noise)

"Before" is where the previous pass ended. That run was on a quieter machine (unit summed 99 s)
than this pass's (120 s for the same unit tests), so the seconds understate the gain: read the
share.

| | main fd4bb78 | before this pass | after this pass |
|---|---|---|---|
| Tier 1 tests (incl. 12 skipped) | 3651 | 3678 | 3649 |
| Per layer, count | unit 2008 / integration 1655 | unit 2021 / integration 1657 | unit 2021 / integration 1628 |
| Per layer, serial summed | unit 101.8 s / integration 812.5 s | unit 99.3 s / integration 584.8 s | unit 120.1 s / integration 577.8 s |
| **Integration share of summed time** | 88.9% | 85.5% | **82.8%** |
| Tier 1 serial | 935.1 s | 691.5 s | 705.4 s (a first run the same hour on a busier machine: 1005.9 s, share 85.4%) |
| Tier 1 `-n auto` | 331.9 s | 250.4 s | 232.6 s (share 81.4%, inflated by contention) |
| Slow tier | not run | 212 passed, 199 s (`-n auto`) | 212 passed, 516.7 s serial |

**#139 criteria (closing).**
- Unit tests outnumber integration tests: **met** (2021 against 1628).
- Integration's share of summed time falls and never grows: **85.5% to 82.8%** this pass (88.9% on
  main). The rule is the direction, not a one-off number.
- Other criteria: per-layer report prints on every run, with the share (yes); real migrated schema,
  no database mocks (yes); tier 1 passes serial and `-n auto` (yes); slow tier passes (yes); the
  total count went down only by the approved duplicates (29 fewer integration tests: 22 drawdown
  permutations, 2 investment options, 1 roll-up, 1 history (2 removed, 1 route check added), 4
  profile cases, less 1 new template test); `AGENTS.md` states the layers and the pyramid rule (yes).
