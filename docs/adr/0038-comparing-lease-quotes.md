# 0038. Comparing Lease quotes: a live view over saved quotes

**Status:** Accepted
**Date:** 2026-12-15
**Issue:** #180 (epic #174; amends ADR-0037 section 1)
**Amended:** 2026-12-16 (#183): each option's reportable fringe benefits are fed into the Medicare levy
surcharge income of the tax figure, so the Medicare levy surcharge is no longer an on-screen exclusion
(sections 4 and 5, marked below).

## Context

ADR-0037 gave a Lease quote its shape (a Lease with `status = 'quote'`) and said only a Tax what-if or
Scenario overlay may select one, leaving how quotes are compared to #174. The comparison must run each
quote through the household's real Salary, Tax estimate, super and reportable fringe benefits, using the
maths that already exists, and must not let a quote reach a household figure.

## Decision

### 1. The unit: one Salary, columns replaced not stacked

A **Lease comparison** is a view on one Salary for one financial year. Its columns are **No lease**, **Keep
current** (only when an existing Lease is packaged from the Salary) and one column per Lease quote on the
Salary. **A quote replaces the current Lease**: in a quote's column the Salary's lease set is that quote
alone, not the quote beside the current Lease. In No lease it is empty; in Keep current it is the existing
Leases, as the household figures see them. A current Lease that ends part-way through the year is therefore
not carried into a quote's column; the year selector (section 3) and the overlap warning (section 8) are
the answer, not a special case.

### 2. Mechanism: pure functions over a substituted lease set

- A pure module, `capabilities/projection/lease_compare.py`, takes the Salary's `StreamFacts`
  (`tax.prefill`), a list of options (each a name and a tuple of `LeaseFacts`), the financial year and the
  Rule figures it needs, and returns one result per option. Per option it builds
  `dataclasses.replace(facts, leases=<the option's set>)` and then **reuses, without new tax maths**:
  `prefill.year_pay` (gross, pre-tax and post-tax for the year), the engine on the taxable salary alone
  (`reconcile.model_pay`, as `_modelled_pay` does), `prefill.forecast_fringe` (reportable fringe benefits)
  and `income.packaging_in` / `income.base_amount` (the SG base). It adds no I/O.
- `year_pay` returns `None` when no lease is in force, which is the No lease case. A small, behaviour-keeping
  change in `tax.prefill` gives a variant that returns the Salary's pay with nil packaging; `year_pay`
  stays as it is for its callers.
- A thin service function (in `projection.service`, the one place in the Capability that may use Tax,
  `tax_income.py`'s own rule) reads the Salary, its existing Leases, its quotes, the Rule pack and, for the
  default year, the clock, and calls the pure module. To read them it uses public functions of
  `tax.service` (the stream and lease-facts readers `_stream_facts` and `_lease_facts` become public, and
  `_lease_facts` gains a `status` argument). **Only the comparison's own read selects `quote`;** every
  existing reader keeps `status = 'existing'`.
- **Home and import-linter.** Projection sits above Tax in the Capability layers and already imports Tax's
  pure modules (`tax_income.py`), so `lease_compare.py` in `projection/` keeps the contract intact with no
  change to the layers contract. It must **not** be added to the projection's pure-module list (that list
  forbids Tax). A new `forbidden` contract adds it as a pure module: no `core.db`, `core.models`,
  `core.audit`, `projection.service`, `tax.service`, `tax.saved`, `position`, `household`, `reference`,
  `imports` or `auth`. Nothing is weakened; one contract is added. The alternative of a new Capability
  was rejected: it would need a layer slot and own no data.
- **Amendment to ADR-0037 section 1.** "Only a Tax what-if or Scenario overlay may select it" becomes:
  a Tax what-if, a Scenario overlay or a **Lease comparison** may read a quote. The comparison is a read-only
  reader: it writes no what-if, no Record and no row, and no household figure reads its output.

### 3. Year basis

- #182 compares **one selected financial year**. The default is the **first full year in force**: the
  earliest financial year in which every quote's lease is in force for every day and the Salary is too;
  with several quotes, the earliest year that is full for all. A quote with no `start_on` counts as in force
  from the start of the Salary; if no quote has a start, the default is the financial year containing
  today. If no year is full for every quote (a short term), the default is the year with the most quote days
  and the screen says so.
- **A part-year is shown, not annualised.** Each option states its days in force of the year's days, as the
  existing prefill does (the Salary's gross scaled by its days, each lease's portions scaled by its own days,
  rounded once). The selector lists the financial years from the earliest start to the latest end.
- #184's per-year view **calls the same per-year function** for each financial year across the longest term
  and marks part-years. A year whose Rule figures are missing is a **gap with the reason**, never carried
  forward or extrapolated (the comparison uses the exact year's figures, `pack_rules.build_rules`, not the
  projection's carried-forward rules).

### 4. Figures and definitions (one year, per option)

- **Pay before packaging:** the Salary's gross for its days in force (`year_pay`). Same in every column.
- **Pre-tax packaging** and **post-tax lease:** the option's leases, as ADR-0037 section 2.
- **Taxable salary:** pay before packaging less pre-tax packaging, never below nil.
- **Tax:** the engine's total tax (income tax, Medicare levy, surcharge) on the taxable salary alone: no
  deductions, offsets, HELP or other income, as the reconciliation's model. **Amended 2026-12-16 (#183):** the option's reportable
  fringe benefits (below) are added to the Medicare levy surcharge income (the engine's
  `reportable_fringe_benefits` line), never to taxable income, so a quote that drops a surcharge tier on
  salary alone can move back up. Where the FBT figures are not captured the tax line says so (the surcharge
  may be understated) and counts nothing for them.
- **Modelled take-home:** taxable salary less tax less post-tax lease.
- **Take-home given up** (the headline): No lease's modelled take-home less the option's, a signed figure
  and a delta, never a level. The gap between the Salary's entered take-home and the modelled figure is
  common to every column, so it is shown **once** (against Keep current when there is one, otherwise No
  lease), not per column. **Tax saved** is No lease's tax less the option's, a delta too.
- **Super:** employer Superannuation Guarantee for the year: SG base times the Rule pack's SG rate, before
  the fund's contributions tax. The base is the Salary's gross for its days less the option's pre-tax
  packaging when the Salary's `sg_base` is `after_packaging` (ADR-0037 section 5), via `income.packaging_in`
  and `income.base_amount` with no growth (built as `income.super_contribution` with no growth and no
  contributions tax). Shown beside the Salary's base setting.
- **Reportable fringe benefits:** `forecast_fringe` on the option's leases: the employee contribution method
  (ADR-0037 section 4), FBT year ending in the financial year. A quote with an entered nil taxable value gives
  nil. A shortfall is shown as the lease method shows it. **Amended 2026-12-16 (#183):** it is
  shown, and also counted in the tax figure's surcharge income only.
- **Residual and its date:** the lease's `residual` at its `end_on`, a stated figure. No lease has none.
- **Cost over the term** (a Quote's total, #183): **take-home given up over the term plus the residual.**
  Take-home given up is the selected year's figure, held for the whole term: `given up (a full year) x term
  days / days in that year`, so the selected year must be a full year in force. Pay is not indexed and tax
  tables are not projected, so holding one year's figures is the stated basis, labelled "at {year}'s figures".
  Both the term (`start_on` and `end_on`) must be entered; otherwise the line says what is missing.
- **What cost over the term excludes** (stated on screen): the vehicle's resale value or any buy-out or
  refinance of the residual; interest or the time value of money (undiscounted, nominal); super (a
  separate line, not a cost); Division 293 and HELP (out of this milestone, decided 2026-12-15); other effects of
  reportable fringe benefits (the Medicare levy surcharge is no longer excluded: amended 2026-12-16, #183); the EV exemption and taxable-value
  methods (a nil or entered taxable value stands in); and that **No lease also means no car**, so the
  figure compares quotes with each other more reliably than with No lease.
- **The residual is a stated cost at its end date; how it is settled is not modelled.** It is labelled a stated
  figure, not a cash flow.

### 5. Missing Rule figures: say so, never guess

Each line depends on its own figures: tax and take-home on the year's tax tables; super on the SG rate;
reportable fringe benefits on the `tax.fbt` figures (as the prefill's `not_captured` line). Where a figure is
absent the line says what is missing ("Capture the FBT figures") and counts nothing. With no tax tables for
the year the headline, take-home and tax lines and every delta are omitted ("compares nothing"); pre-tax
packaging, post-tax lease, taxable salary, super (when the rate exists) and the residual do not need them
and are still shown. No figure is carried forward or defaulted.

### 6. A live view, not a saved record

The comparison is calculated on request from the saved quotes, the Salary and the Rule pack. **The saved
things are the quotes.** There is no comparison table, no audit entry and no migration; a saved comparison
record is outside this milestone, and with a stored result a Rule pack change or a quote edit would leave a
stale answer. Every figure carries its inputs and source (entered, lease-derived or Rule figure) for the
"Show figures" view (traceable figures).

### 7. Where it lives in the UI

A child screen of the Salary, reached from its "Lease quotes" section; **no sidebar entry**. The Salary page
and the Guide (`05-tax.md`, `08-projection.md`, `04-what-to-provide.md`) carry the link. It leads with a
headline in plain words and a grouped bar of take-home given up per option; the table is behind Show figures
(understanding first). A stacked bar splits each quote's cost over the term into take-home given up and
residual. These use the existing chart kit (ADR-0031): **no new iconography or design-language addition**.

### 8. Acceptance (#185)

Accepting a quote changes its `status` from `quote` to `existing`, **only**, through the obligations service,
audited as entity type `obligation`. It **never ends or edits the current Lease**: the household does that on
the Lease itself. Acceptance **warns, and refuses nothing**, when the quote's span overlaps an existing Lease
on the same Salary (a missing date is an open end) and when the quote has no `start_on` (it would count for
the Salary's whole life), with a link to the Lease to edit. After acceptance, the household readers see it
(prefill, reconciliation, fringe, Position commitment and projection SG base) from its dates.

## Consequences

- One mechanism feeds the household figures and the comparison, so a quote's numbers match what acceptance
  later produces for a full year. A test proves a quote changes no household figure and the comparison
  writes nothing.
- The cost over the term is simple and always available when one year has figures; it is not a forecast. The
  year-by-year view (#184) shows what actually differs by year, and its total need not equal it.
- Forecloses: a saved comparison record; a quote beside the current Lease in one column; per-quote Division 293
  and HELP in this milestone; a tax figure for a year without Rule figures.

## Not decided here / routine follow-on

Each Developer pass builds the following beyond the decisions above.

- **#181** (not changed by this ADR): create, edit, delete and list quotes (their own list; the existing list
  stays existing-only), the quote name, the Salary section and cards, the leakage test, the fixture's two
  quotes with `status`, Guide `04-what-to-provide.md`, regenerated API client. The comparison reads quotes
  through its own service reader, not the list API; the quote form already carries every field the
  comparison reads. A small optional note on the quote card when `start_on` or `end_on` is missing (the
  comparison needs both for the term).
- **#182:** the pure module and its goldens (a part-year and a full year), the No lease variant of `year_pay`,
  making the `tax.service` readers public with a `status` argument, the new import-linter contract, the
  service function and one endpoint (Salary and year; errors; a year without tax tables), the year
  selector and its default, the screen (headline, grouped bar, Show figures), the common-gap statement, the
  fixture check that the two quotes differ, Guide `05-tax.md` "Comparing lease quotes", a test that the
  comparison writes nothing, light and dark at 390px and desktop. One brief relaxation of #182's wording:
  with no tax tables the unaffected lines still show (section 5).
- **#183:** super, reportable fringe benefits, residual and date, cost over the term and its exclusions list,
  the stat tiles and stacked bar, "Capture the FBT figures" state, goldens for super and fringe with a
  shortfall and a nil case, fixture taxable value and captured FBT figures, Guide `05-tax.md` and
  `08-projection.md`. It needs the term in days and a full-year basis (section 4).
- **#184:** the toggle, a per-year line chart, part-year marks, gaps with reasons, a golden over a term with a
  part-year at each end, the per-year table behind Show figures, Guide `05-tax.md`. It calls #182's
  per-year function; no new maths.
- **#185:** the status-change service function, the confirmation showing what will change, the overlap and
  no-start warnings with a link to the Lease, an integration test that after acceptance the prefill
  includes it and the residual shows beside the Position, Guide `04-what-to-provide.md`.
- **Not built:** quote Document profile, projection or Scenario overlay, Division 293 and HELP per quote,
  residual settlement, EV exemption, saving a comparison, indexation of pay.
