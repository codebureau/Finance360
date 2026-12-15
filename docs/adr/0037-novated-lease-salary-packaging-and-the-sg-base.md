# 0037. Novated lease, salary packaging and the super guarantee base

**Status:** Accepted
**Date:** 2026-12-09
**Issue:** #170 (epic #169; amends ADR-0019 section 9 and ADR-0017 sections 2 and 4)
**Amended by:** ADR-0038 (section 1: a Lease comparison is a third read-only reader of a quote)

## Context

A novated lease is the household's first obligation that is not a loan. It cuts pay twice: a **pre-tax**
portion comes out of gross before tax, and a **post-tax** portion comes out of net pay. Today only the
post-tax cost exists, as a hand-entered figure on the income statement (ADR-0019 section 9), so the Tax
estimate's salary prefill overstates taxable salary whenever a stream's gross is before packaging. The vehicle
belongs to the lessor while leased, and a residual falls due at the end. Salary packaging may also change the
projection's employer super base. The follow-on quote workspace (#174) must reuse the same shape.

## Decision

### 1. Lease shape: an Obligation with one registered kind

- An **Obligation** is a stated commitment that is not a loan. It is a row with a `kind_key` from a code
  registry (like `type_key` on Income stream, ADR-0017). **Only `novated_lease` is registered.** Common columns:
  `id`, `name`, `notes`, `member_id` (the owning Member; sole only, as Income streams in M3), `status`
  (`existing` | `quote`), `start_on`, `end_on`. Every change is audited (entity type `obligation`); rows are
  edited in place.
- Lease terms live in a 1:1 child table `obligation_lease` (another kind adds its own child table, with no
  change here). Money is integer minor units plus currency (ADR-0009):

  | Column | Meaning |
  |---|---|
  | `income_stream_id` | the Salary the lease is packaged from (required) |
  | `frequency` | `weekly` \| `fortnightly` \| `monthly` (the pay period the lease is deducted in) |
  | `payment` | the lease payment per period |
  | `pre_tax_portion`, `post_tax_portion` | the two parts of `payment` per period |
  | `running_costs` (nullable) | per period, **included in** `payment` (informational, so it is never added twice) |
  | `residual` | due at `end_on` |
  | `taxable_value` (nullable) | annual taxable value of the car fringe benefit, entered (section 4) |

  Business-use percentage is not modelled.
- Checks: `pre_tax_portion + post_tax_portion` should equal `payment`. A difference beyond the named
  constant `LEASE_SPLIT_TOLERANCE` (a few minor units of rounding; the Developer sets the value, with the
  reason in a comment) **warns**; it never rejects and never adjusts a figure. The residual is not part of
  `payment`.
- **A Lease quote is the same row with `status = 'quote'`.** That is the whole marker. A quote is excluded
  from every household figure (Position commitments, reconciliation, prefill, projection) and only a Tax
  what-if, a Scenario overlay or a Lease comparison (a read-only reader that writes nothing; amended by
  ADR-0038) may select it. Accepting a quote is a `status` change to `existing`,
  audited. Comparing quotes, the baseline link and quote intake are #174's. **Alternative rejected:** a separate
  quote table (duplicates the shape and forces a copy on acceptance).
- **Documents are data, not code.** The lease form is registered once as a **Fill target** (ADR-0026) with
  these fields, so a lease schedule or quote Document profile (#173) is data and needs no code.

### 2. Packaging link: the lease carries it; the Salary stays gross before packaging

- The Salary's `gross_annual` is redefined, by clarification of ADR-0017 section 2, as **total pay before
  packaging** (still excluding employer super). Pre-tax packaging is derived from the leases linked to the
  stream, never stored on it. **Alternative rejected:** a `packaged_annual` column on the stream (two
  places to keep equal, and nowhere for term, residual or a quote to live).
- **Annual packaging for a financial year** = for each existing lease on the stream, `pre_tax_portion x
  periods_per_year(frequency)` (52, 26, 12), scaled by the days the lease is in force within the
  financial year and the stream's own dates over the days in the year, rounded once with
  `core.money.scale`. A part-year lease needs no special case.
- **Tax estimate salary prefill = stream gross for the year less that packaging**, source-marked
  *lease-derived* with its inputs (traceable figures). The **post-tax lease cost label** prefills from
  `post_tax_portion` the same way. An override beats a lease-derived value (ADR-0019 section 10).
- Take-home stays the entered `take_home_annual` (ADR-0017). The modelled take-home is compared with it in
  the reconciliation (#171); a difference is Unreconciled, never hidden.

### 3. Amendment to ADR-0019 section 9 (Income reconciliation)

- **Total pay before packaging** = gross payments + pre-tax packaging. The **total package** is that plus
  employer super, 100%.
- The "novated lease costs" slice becomes two: **pre-tax packaging** and **post-tax lease**. Slices are now
  tax withheld, super, pre-tax packaging, post-tax lease, other deductions, take-home. Unreconciled is
  still package minus the slices, signed and always shown.
- The `income_statement` Record gains a **pre-tax packaging** figure (a `memo` label). Gross payments on an
  income statement are after packaging, which is why it is added back.
- **No-double-count rule (decided here, as ADR-0019 section 10 deferred it): Records win.** Where an
  `income_statement` Record exists for that Member and financial year, the lease-derived prefill is not used
  for that Member and year. It is still listed, with the reason ("a Record exists"). Otherwise the
  lease-derived value is used. The unit of choice is Member and year, not label by label, so a Record's gross
  and a lease's packaging are never mixed. An override beats both.

### 4. Employee contribution method for reportable fringe benefits (for #14)

- The method is: **reportable fringe benefits = (taxable value - employee contribution) x gross-up rate**,
  floored at nil, for one FBT year, then added to the Tax estimate and shown beside the reconciliation
  (ADR-0019 section 9). A fully covering contribution gives nil.
- **Inputs from the lease:** `taxable_value` (annual, **entered**, from the employer's or lessor's figures) and the
  post-tax portion, which is the **employee contribution**: `post_tax_portion x periods in force in the FBT
  year`. The taxable value is scaled by days in force in the FBT year.
- **From the Rule pack** (a new `tax.fbt` group, keys named by #14, captured through guided capture and never
  fetched-and-trusted; fixtures use invented rates): the gross-up rate used for reporting, and the reporting
  threshold below which a benefit is not reported. The FBT year's dates (1 April to 31 March) are structural,
  not a Rule figure. The rule's source (the ATO's fringe benefits guidance and the Fringe Benefits Tax
  Assessment Act 1986) is a pointer: the Developer cites the document, page and retrieval date beside each
  captured figure, as ADR-0018 requires.
- **FBT year to financial year:** the reportable amount on a financial year's income statement is the FBT
  year **ending in that financial year** (the FBT year ended 31 March, whose April to June tail falls in the
  next). So an estimate for the financial year ending 30 June Y uses the FBT year 1 April (Y-1) to 31 March
  Y. A lease starting after 31 March Y contributes nothing to that year.
- **Shortfall** (contribution below taxable value) is the positive result: shown as a stated figure with a
  warning, never silently adjusted. A prediction is an overridable, source-marked value, replacing hand
  entry; a Record's figure wins by section 3.
- **Deferred, named:** the **EV exemption** and the **statutory formula and operating cost methods** that
  derive taxable value. Until they exist, an exempt vehicle is stated by entering a nil taxable value, and
  the household states the taxable value otherwise. This keeps the engine free of vehicle-specific rules
  (patterns over hard-coding) and adds a calculated taxable value later as a registered method, with no
  migration.

### 5. SG base: a per-Salary setting; amendment to ADR-0017 section 4

- Salary gains `sg_base`: `after_packaging` | `before_packaging`. **The default is the legal minimum for
  the packaging in play: `after_packaging`** (for packaging other than super, the base depends on the
  employment terms, so a household whose employer pays on full pay sets `before_packaging`).
- **Salary sacrificed to super cannot reduce the SG base, whatever the setting.** The engine always adds it
  back; the setting governs only non-super packaging (a lease). Salary-sacrifice super contributions are not
  an input yet (#169 not in milestone), so this is stated and tested when they arrive. The source of the
  rule (the Superannuation Guarantee (Administration) Act 1992 provisions on ordinary time earnings and
  salary sacrifice) is a pointer; the Developer confirms the default by guided capture and cites it beside
  the code. **It is not a Rule pack figure:** it is a rule of shape, not a number.
- The projection's contribution (ADR-0017 section 4) becomes
  `base x sg_rate x (1 - contributions_tax_rate)`, where `base` is the year's gross, less (when
  `after_packaging`) that year's packaging from section 2, per Salary. Rounding and rate sources are
  unchanged. Packaging runs only while the lease is in force, so the base rises on its own at `end_on`;
  **take-home does not** (a named follow-on). The Projection screen states the base used.
- `INPUT_VERSION` and `ENGINE_VERSION` bump under ADR-0015 when the input gains the per-year base.

### 6. Position

- A leased vehicle is **not an Account** while leased: the lessor owns it, and an Account is something
  with a balance the household holds.
- The residual is a **stated commitment shown beside the Position**, with its date (`end_on`), not netted
  into net worth and not a liability line. Existing leases only; quotes are excluded.
- The residual in the projection (a cash outflow at lease end, or a refinance or buy-out) is a named
  follow-on: it needs the obligations design's line-debit mechanism (ADR-0028) and a decision on how the
  household settles it.

### 7. Scope split with #26

This ADR decides the Obligation concept, but registers only `novated_lease`. #26 keeps insurance, provisions,
reversionary streams, per-stream indexation, dated loan terms and redraw, and any other Obligation kind.

## Consequences

- Prefill, reconciliation, fringe benefits and the projection all read one source, the lease, so they cannot
  disagree; a quote reuses the row and cannot leak into household figures because `status` gates every read.
- The household pays for one extra check (split versus payment) and an entered taxable value until a
  calculated method exists.
- Forecloses: packaging stored on the Salary; a vehicle Account for a leased car; netting the residual into
  net worth; a quote table.
- `INPUT_VERSION` and `ENGINE_VERSION` bump; saved runs still reproduce by ADR-0015.

## Not decided here / routine follow-on

- **#32:** migration (`obligation`, `obligation_lease`, `income_stream.sg_base`, registry, audit); service and API
  (create, edit, delete, quotes excluded by default); lease card and one-period pay-flow chart (ADR-0031
  chart kit); the commitment beside the Position; tolerance warnings; Fill target registration; fixture Member
  with one invented lease; Guide (`04-what-to-provide.md`, `05-tax.md`); regenerate the API client.
- **#171:** prefill netting, the reconciliation slices, `income_statement` pre-tax packaging figure, Records-win
  listing, override and source marks, goldens (part-year), Guide, fixture income statement.
- **#14:** `tax.fbt` Rule pack keys and their guided capture, the prediction and shortfall warning, FBT-year
  mapping golden tests, the stat tile and Guide.
- **#172:** the per-year base in `ProjectionInput`, version bumps, the `sg_base` control, the Projection
  screen's "SG base" line, goldens and the property test. #172's title says "before packaging"; with the
  default decided here it is "the base the Salary's setting names".
- Not built: quote workspace and comparison (#174), a lease or payslip Document profile (#173), the residual
  and lease end in the projection, take-home rising at lease end, salary-sacrifice super contributions, bank
  deposit matching, the EV exemption and taxable-value methods.
- **UI and iconography:** a lease card and a pay-flow chart use the existing chart kit and design language; no new
  iconography is decided here.
