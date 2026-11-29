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
