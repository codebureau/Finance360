# 0034. Document profile tables, and Fill targets that take rows

**Status:** Accepted
**Date:** 2026-11-28
**Amended by ADR-0035:** section 1's column gains `skip` (a located column that is not filled); section 8 reports the new reasons it adds.
**Issue:** #133 (amends ADR-0024 sections 3, 4, 5, 9; ADR-0026 section 4; ADR-0027 section 2; ADR-0030 section 3)

## Context

ADR-0024 deferred "the table construct" to be decided when designed. Two Fill targets need it now: the
Super statement lists Investment options (name, units, unit price, value) and a fund factsheet lists
weights per Dimension (label, percent). The profile schema, the matcher, the Reading, the Fill target
registry, `list_fill_targets` and `test_profile` all depend on one shape, so it is decided once here.

What exists and stays: the closed matcher (exact match on the normalised label, `same_row` and
`next_line`, no regular expressions, no behaviour); profiles are JSON validated by JSON Schema and hold
no digit run of six or more; the Reading is pure and never stored; a Fill target is plain data declared
by the capability that owns the form and registered by `main.py` (ADR-0026 section 4); the figures
that were found are filled and the rest named, never guessed (ADR-0024 section 4, amended); exact
arithmetic with tolerant, named-constant judgments and residuals shown on an explicit line (AGENTS.md
rule 3); `OPTION_TOLERANCE_MINOR` (one cent a line, `position`, ADR-0025) and `WEIGHT_TOLERANCE_PPM`
(`core.exposure`, ADR-0030) already exist.

## Decision

Everything below is deterministic: no app AI call, nothing leaves the host.

### 1. The table in a profile (the shape)

A profile gains an optional `tables` array, beside `sections` and `fields`:

```
"tables": [{ "key": "options", "required": true,
             "section": "options_section",
             "end": ["Total investment"],
             "columns": [
               {"key": "name",       "type": "text",    "header": ["Investment option"]},
               {"key": "units",      "type": "decimal", "header": ["Units"]},
               {"key": "unit_price", "type": "decimal", "header": ["Unit price", "Price per unit"]},
               {"key": "value",      "type": "money",   "header": ["Value", "Balance"]} ] }]
```

- **`key`** names a **row group** of the profile's target (section 3); at most one table per row group.
  **`section`** (an existing section key) confines the search, as it does for a field. **`end`** (label
  variants) is the first Line that starts one of them; the table is the Lines strictly between the header
  and the end. A table must have a `section` or an `end`: with neither there is no stated end, which is a
  guess. With a `section` and no `end`, it runs to the section's end.
- **Header and columns.** The header is the one Line in scope that contains **every** column's `header`
  (a variant, matched exactly on normalised tokens as a contiguous run of words, anywhere in the Line,
  not only at its start). Zero such Lines: `header_not_found`. More than one: `ambiguous`, as for a label
  today; nothing is read. A header split over two Lines is not supported (section Not decided).
- **Cell to header: column bands.** Sort the matched headers by `x0`. A column's band is bounded by the
  midpoint between the previous header's right edge and its own left edge, and by the midpoint to the next
  header; the first band runs to the left page edge, the last to the right. A body word belongs to the
  band holding its centre; a cell is the words in one band, joined by single spaces.
- **Row rule.** Each Line after the header is a row if at least one **value column** (any column that
  is not `text`) has a word in its band. Any other Line (a sub-heading, a wrapped name, a footer) is
  not a row: it is counted in `skipped_lines`, never read, and the summary says how many. A row with some
  cells empty or unparseable is a **partial row** (section 4).
- **Positions are needed.** On pasted text (`Document.positional` is false; the PDF loaders set it
  true) a table is `not found: no_positions`, as ADR-0024 section 2 says of any positional rule.
- **Validation (schema, then registration).** Unknown column `type`, a repeated column `key`, a table
  with neither `section` nor `end`, an unknown section key, a digit run of six or more in any header,
  `end` or map text, and an empty normalised label are rejected with a message naming the key, never a
  value. At registration against the target: the table key must be a row group; each column key must be
  one of the group's columns with the **same type**; every column the target marks required must be
  present; a column with a vocabulary must have a `map` (section 6).
- **Caps.** At most 100 rows per table and 12 columns, so a hostile document cannot hold the reader
  (the existing 20 page and time limits also apply).

### 2. New value types, and the period question

- **`decimal`** (a scaled decimal, for units and unit prices): digits with optional thousands separators
  and an optional leading `$`, exact `Decimal`, never a float. Non-negative. More decimal places than the
  **target column's `scale`** (units 6, prices `PRICE_SCALE`, both owned by `position`/`core`) is
  `too_precise`: not found, **never rounded**.
- **`percent`** (for weights): `62.5`, `62.5%` or `62.5 %`, parsed to an exact integer count of parts
  per million (`core.rate`/`core.weight` conventions), at most four decimal places (more is
  `too_precise`), `0` to `100` inclusive (`negative` and `out_of_range` otherwise). A printed `0%` is
  read, as a found cell of zero, but a Weight must be above zero, so the Exposure fill leaves it out.
- **`date`** (a field type, for the Exposure as-at date): the last date in the cell in one of the three
  forms `parse_fy` already takes (`30/06/2026` day first, `2026-06-30`, `30 June 2026`), as an exact
  calendar date; an impossible date or a month with no day (`June 2026`) is `not_a_date`, left to type.
  `parse_fy` and `parse_date` share one grammar.
- **`fy` already covers "year ended 30 June".** `parse_fy` finds the last full date anywhere in the
  value text, so `Year ended 30 June 2026`, `1 July 2025 to 30 June 2026` and `2025-26` all give 2026.
  A bare `2026` or `30 June` with no year is not read (ambiguous: left to type). No change; #106 adds
  tests that pin those wordings. A profile whose label leaves the date in the value text
  (`label: "Year ended"`) reads it.
- Column types are `text`, `money`, `decimal`, `percent`. A `text` cell is whitespace-normalised and
  capped at `TEXT_MAX` (`too_long` otherwise).

### 3. A Fill target declares row groups

`FillTarget` gains `row_groups: tuple[RowGroup, ...]` (default empty), plain data like the fields:

```
RowGroup(key, title, columns: tuple[TargetColumn, ...], checks: tuple[RowCheck, ...])
TargetColumn(key, type, required, scale=None, vocabulary=None)   # vocabulary: ((key, name), ...)
RowCheck(kind, column, tolerance, unit, per_row=False, field=None, value=None)
```

- **Super statement** (`position.super_statement`): one group `options`, columns `name` (text,
  required), `units` and `unit_price` (decimal, optional, scales 6 and `PRICE_SCALE`), `value`
  (money, required); one check (section 5).
- **Exposure profile** (`reference.exposure_profile`): **one row group per Dimension** (`asset_class`,
  `region`, `sector`, `exposure_currency`, built from `core.exposure_vocab.DIMENSIONS`, so a seeded
  Dimension is a group with no further code); columns `label` (text, required, with the Dimension's
  vocabulary) and `weight` (percent, required); one check each. A Dimension the profile has no table
  for stays blank (ADR-0030: omitted is Not classified).
- **`list_fill_targets`** (and the Document profiles page) output gains, per target, `row_groups`:
  `[{key, title, columns: [{key, type, required, scale?, vocabulary?: [{key, name}]}], checks:
  [{kind, column, field?|value?, tolerance, unit, per_row}]}]`. The vocabulary and tolerances are shown
  so an MCP client can author a mapping and understand a check; they are public seed data and constants,
  not household data.
- `register_target` rejects an unknown column type, a repeated column or group key, a vocabulary on a
  non-text column, a `decimal` column with no `scale`, and a check naming a missing column or field.

### 4. How a Reading carries rows

`Reading` gains `tables: tuple[TableRead, ...]`:

```
TableRead(key, status: "read" | "not_found", reason, required, rows: tuple[RowRead, ...],
          skipped_lines: int, crosses_page: bool)
RowRead(index, page, cells: tuple[Cell, ...])
Cell(key, found, text, value, reason, box)    # text: as printed; value: Money | Decimal | ppm int | str
```

- **Per cell found or not found**, with the page (the row's) and `box` (the cell's words' extent, a
  float geometry, allowed as in ADR-0024 section 2; for highlighting later, ADR-0026 section 5). A cell
  that does not parse, is too precise, is unmapped or is empty is `found: false` with a reason code.
- **A row is partial** when any cell is not found. A partial row is returned, its found cells **are
  filled** and its missing cells named, by the same rule ADR-0024 section 4 applies to a figure. It is
  never completed from another cell.
- **A table is not found** (`status: not_found`, no rows) with a reason: `section_not_found`,
  `header_not_found`, `ambiguous` (header matched twice), `no_positions` (pasted text), `no_rows`
  (header found, no row beneath), `too_many_rows`. A required table not found is `needs_repair`, as for a
  required field. The other tables and fields are still read and filled.
- **A table crossing a page break is out of scope for one pass; it is reported, not guessed.** Rows are
  read on the **header's page** only. If the table's end (its `end` Line or section end) is not on that
  page, `crosses_page` is true: the rows on the header's page are returned, rows on later pages are not
  read, and the row check is **skipped** ("could not check: the table continues on the next page"), never
  failed. The rule is deliberately conservative (a table ending exactly at the page foot is reported as
  crossing). Reading across pages needs repeated headers, subtotals and page furniture to be told apart,
  which is a guess without a real sample; the maintainer's real-statement run (#9) decides whether it is
  built, as `below` was left to the real sample in ADR-0024 section 3.
- **Outcome.** `ok` only if every table is read, no row is partial or unmapped, no page crossing and
  every check agrees. Otherwise `warnings`, or `needs_repair` when a required table or cell is missing.
  `skipped_lines` and unmapped rows are named in the **Reading summary** ("left to type").

### 5. Row checks and tolerance

- **The target owns the check, the profile does not.** A check is declared on the row group with its
  tolerance as a number **taken from the domain's named constant at declaration**: `position` passes
  `OPTION_TOLERANCE_MINOR` (`per_row=True`, `unit: "minor"`), `reference` passes
  `WEIGHT_TOLERANCE_PPM` (`unit: "ppm"`). The matcher and checks code holds no tolerance literal, and a
  profile (which an AI or a conversation may write) cannot loosen one. Two kinds:
  - `sum_to_field`: the column's exact sum equals a found field of the Reading within
    `tolerance x rows` (`per_row`) or `tolerance`. Super: `value` against `closing`, one cent a line
    (ADR-0025 section 3).
  - `sum_to_value`: the column's exact sum equals a constant (100% = 1 000 000 ppm) within `tolerance`.
    Exposure: each Dimension's `weight` against 100%, within `WEIGHT_TOLERANCE_PPM` (ADR-0030).
- **Result.** `Check` gains `residual` and `tolerance` (integers in the column's unit: minor units or
  ppm, signed: sum minus target). `agree` when `|residual| <= tolerance`, else `disagree`. **The residual
  is always reported when nonzero and is never added to a row or taken out of one**: it is the explicit
  line ("Difference from closing: $0.02, allowed $0.04"). Nothing is normalised. For Exposure the
  residual within tolerance resolves as today at read time (a shortfall is Not classified, an excess is
  trimmed by `effective_weights`); the fill does neither.
- **`skipped`, never failed or zero**, when any needed cell of any row is not found, the table is not
  found, `crosses_page` is true, or the field compared against is not found.
- **A row check sums every row read, mapped or not** (section 6): it judges whether the printed table
  adds up. An unmapped row's weight is then missing from the form's own total bar, which shows it as a
  shortfall, so both are visible.
- **A disagreement does not block** (ADR-0024 section 4): the rows are filled as printed and the
  owner ticks, **except** where the target's own write path already refuses (an Exposure Dimension
  total beyond `WEIGHT_TOLERANCE_PPM` is rejected by `record_profile`, ADR-0030 section 3, and stays so:
  the owner types the missing rows or leaves the Dimension out; there is no tick that overrides it).
- **A sum's subtracted parts (small closed addition, needed by the Super statement).** `sums` gain an
  optional `minus` list: `total = sum(plus) - sum(minus)`, tolerance zero, same `zero_in_sums` and
  skip-if-missing rules. The balance roll (`closing = opening + in + returns - withdrawals`) and the
  outflow breakdown (a rebate subtracts) cannot be written without it, and #135 requires both as profile
  checks that agree with `position.super_statements.evaluate_checks`.

### 6. Mapping a row's text to a closed vocabulary

- **Where it lives: in the profile, as data.** A column whose target column has a `vocabulary` takes a
  `map`: `[{"text": "Australian equities", "to": "australian_shares"}, ...]`. `text` is factsheet wording
  (checked like a label: no digit run of six or more); `to` is an Exposure label key. At registration each
  `to` must be in the Dimension's vocabulary, and one `text` cannot map twice. Matching is the **whole
  cell, normalised** (case, whitespace, punctuation), exact, never fuzzy and never a prefix.
- Several wordings may map to one label (`Australian listed property` and `Unlisted property` both to
  `property`); their weights are **added exactly** (ppm), each source row kept as a `Part` as `repeats`
  does, so the owner sees the sum and its parts.
- **A row with no mapping is `unmapped`**: its weight cell is read and shown, its label cell is not
  found with reason `unmapped_label`, and it is **not filled**, listed under "left to type" with its
  printed text. It is never folded into `other` or Not classified. A factsheet's own "Other" row is
  mapped to `other` by an explicit `map` entry like any other, which is the manager's residual (ADR-0030).
- The mapping is reviewed by the owner with the rest of the profile on activation (ADR-0027 section
  5); a vocabulary change (a new seeded label) is a mapping edit, a new profile version.

### 7. The Exposure profile target

- **Per Instrument.** The form is on the Instrument page, so the Instrument is the page's, not read
  from the document; the profile's `claim` phrases say which factsheet layout it is, not which fund.
- **Fields:** `as_at` (type `date`, from the document or typed; not found leaves it blank, never today).
  Weights come from the row groups. `age_from` stays unset (a glide path is #6; not a read).
  Fund-of-funds references are not read.
- **`source`: `document`.** `SOURCES` becomes `(manual, ai, document)` (a Provider key still joins later).
  `document` means "the weights were read from a Library document by a Document profile and confirmed
  by the owner", whoever or whatever authored the profile (a conversation over MCP is not `ai`: the
  app's figures were read deterministically). The form sends it only when a Reading filled the form and
  the document is attached; otherwise `manual`. A Provider never supersedes a `document` profile, as for
  `manual`. The `provenance_note` (required) is generated: the profile key and version and the document
  type, with no file name or figure.
- **Write path:** the existing `record_profile`, with percent strings from the ppm read. Blank
  Dimensions are omitted; a Dimension may be read while another is left to type.
- **Link kind: `exposure_profile`** (the saved profile record, whose lineage follows supersession), so
  the factsheet is traceable to the dated profile it supports; not `instrument` (a factsheet is evidence
  for one as-at profile, not for the Instrument for ever).
- **Presentation:** the Reading summary leads and the form's existing total bar is the visual
  (Understanding first): each Dimension's total against 100%, from the form's own state, not the
  Reading.

### 8. How `test_profile` reports rows (ADR-0027)

Nothing beyond what ADR-0027 section 2 already allows (outcome, per-field found state with page and the
profile's matched label, figures as text amounts, each check). Per table: `key`, `status`, `reason`,
`rows`, `skipped_lines`, `crosses_page`. Per row: `index`, `page` and per cell `key`, `found`, `reason`,
and the **value as a text amount only for `money`, `decimal` and `percent` cells**. **No text-cell
content**: a `text` cell reports found or not, and a mapped column reports the vocabulary label key
chosen or `unmapped_label`, never the document's wording. The client already has the words from
`read_document_words` (masked), and nothing new leaves the host. Row checks report `status`, `residual`
and `tolerance`. Row count per call is bounded by the section 1 cap. `get_profile_schema` carries the new
types and the `tables` schema, and `list_fill_targets` the row groups (section 3). The app's own
paste-and-test screen shows the rows in full, as it shows figures.

### 9. The Super statement fill is a pre-fill, not an Import

Confirmed. ADR-0024 section 5 listed "a super-fund statement" under Imports; ADR-0025 and ADR-0026
(section 4, slice 6) since made it a per-Account, per-year record the owner saves from a form, with its
own checks, tick-to-save, supersession and Valuation write. So the fill is: read (`POST
/api/documents/read`, stores nothing) -> the form fills -> the owner saves through the existing Super
statement service function (statement, options and Valuation in one transaction, ticked checks stored) ->
the PDF is added to the Library and linked as `super_statement` (ADR-0026 section 4). No Importer, Import
source, Coverage or staged diff is involved: the form is already the confirm step.

### 10. Housekeeping, vocabulary and UI

- ADR-0024, ADR-0026 and ADR-0027 move from Proposed to Accepted (maintainer, 2026-11-28; ADR-0027
  slice (a) is built). Each gets a one-line pointer to this ADR where it is amended.
- **CONTEXT.md:** new terms **Table** and **Row group**; **Document profile**, **Reading**, **Fill
  target** and **Exposure profile** (source `document`) updated.
- **UI:** no new iconography or design-language additions. Rows follow "Understanding first": the
  Reading summary (a headline such as how many figures and rows were read and what is left to type) leads,
  the rows sit one disclosure away, and the Exposure form's existing total bar is the visual.

## Consequences

- One table shape serves both targets and any later one (a payslip's lines, an overseas pension's
  holdings) with a JSON profile and a row group: no code per provider.
- A new provider's super statement or factsheet is authored over MCP with a closed vocabulary, a stated
  mapping and checks it cannot loosen.
- A table that breaks across a page, wraps its names over two Lines or has a two-Line header is
  reported and left to type until a real document needs more: a deliberate cost.
- The Reading grows (rows, residuals) and `Check` gains two fields; the API response and generated client
  change in #106.
- `SOURCES` gains `document`; ADR-0030's source list and CONTEXT.md follow.
- Forecloses: a tolerance in a profile; mapping guessed or folded into Not classified or `other`; rows
  normalised to hit a total; a row group in the matcher that knows a vendor; reading a Super statement
  through the Import path.

## Alternatives rejected

1. **Shape.** *Fixed x-ranges in the profile:* geometry is a layout value, brittle, and profiles hold
   no values. *Header-span overlap:* a right-aligned figure wider than its header falls outside it.
   *A regular expression per row:* barred by ADR-0024. Header words plus midpoint bands are closed and
   label-driven.
2. **Types.** *`money` for units and prices:* wrong scale and a currency. *A float percent:* barred
   (rule 3). *Widening `fy` to read a bare year:* ambiguous (a period end versus a date).
3. **Rows on a target.** *A flat field list with numbered keys* (`option_1_name`): no row count, no
   list for the form. *One Exposure group with a Dimension column:* a factsheet prints no Dimension in
   each row, so a constant column would be a new construct, and a per-Dimension total needs a group.
4. **Reading.** *Dropping a partial row:* hides what was read and why. *Filling a missing cell with
   zero or a neighbour:* a guess. *Reading across pages in one pass:* page furniture and repeated headers
   are a guess without a real sample. *Dropping the table when one cell fails:* loses figures the owner
   could use.
5. **Checks.** *Tolerance in the profile:* an AI or conversation could widen it. *A constant duplicated
   in the matcher:* drifts from the domain. *Folding the residual into the largest row:* silent
   normalising.
6. **Mapping.** *Fuzzy or prefix matching:* a guess. *A code table of factsheet wording:* a code change
   per manager. *Unmapped rows folded into `other` or Not classified:* looks complete and is not.
7. **Source.** *`manual`:* hides that a document was read. *`factsheet`:* too narrow, the next document
   fill would need another value. *`ai`:* the figures were read deterministically.
8. **MCP.** *Returning text cells to help authoring:* document content beyond the masked
   `read_document_words`, outside ADR-0027.
9. **Import path for the statement:** a second diff screen over a form that is already the confirmation,
   with no Coverage to give it meaning (ADR-0024 section 5's own reasoning).

## Not decided here / routine follow-on

Exact JSON field and class names beyond those above, the schema file, reason-code wording, the row and
column caps' exact values, band-edge arithmetic details, copy for the Reading summary, the layout of the
rows disclosure, where each Link kind is declared (reference or `main.py`, as layering allows), and the
Guide text.

**Not decided (waiting on a real document or a later issue):** a table across a page break; a header
or a name wrapped over two Lines; merged cells; reading fund-of-funds references; a glide path (#6);
choosing the Instrument from the document; a profile editor; tax documents (#56); OCR.

### Developer remainder, re-diffed against each issue's Outcome

**#106 (the construct; nothing fills a form).** Schema, validator and matcher for `tables`, `decimal`,
`percent`, `date` and `minus` (sections 1, 2, 5); `Document.positional`; `RowGroup`, `TargetColumn`,
`RowCheck` in the registry with registration validation and `map` validation (3, 6); the row check code
taking its tolerance from the target; `Reading.tables`, `Check.residual`; the API response and generated
client; paste-and-test and Proposed review show a count headline with rows one disclosure away; the
Guide page for Document profiles; the `fy` wording tests. **Adjustment:** because the review-slot
profile needs a target with rows in the running app, #106 also **declares and registers the
`position.super_statement` target** (fields from the form, the `options` group, the check passing
`OPTION_TOLERANCE_MINOR`) with its keys-pinned-to-the-form test, which moves that bullet from #135.
Fixture: `scripts/` generates one synthetic statement-shaped PDF (invented fund, one page, header, four
Investment options with units, prices and values summing to a closing balance within a cent a line, a
total line), committed; a synthetic profile saved in `fixtures/sample_household/`. Tests: in-memory
Documents for each outcome (no table, unmatched and ambiguous header, unparseable and too-precise
cells, partial row, skipped Lines, `crosses_page`, `no_positions`, `too_many_rows`), a golden PDF row
list, Hypothesis round-trips for money, decimal and percent, and the row-sum check broken once to prove
a test fails (invariant work).

**#135 (Super statement fill).** The form's pre-fill with the shared layout, page numbers, ticks and the
Reading summary; the profile's roll, outflow and contributions fields, sums with `minus` and
`zero_in_sums`; a test that the Reading's checks agree with `evaluate_checks` for the same figures;
`OptionLineInput` built from the rows; the PDF added to the Library and linked as `super_statement` on
save; fixture PDF extended with roll, rebate, fees inside the investment and contributions received,
and a **second PDF in which one sum differs** for the tick flow; the profile extended; Guide pages; the
Notice passenger (#131). Not in it now: the target declaration and the keys test (moved to #106).

**#136 (Exposure fill).** The `reference.exposure_profile` target built from
`core.exposure_vocab.DIMENSIONS` with the `WEIGHT_TOLERANCE_PPM` checks and `as_at` (`date`); `document`
added to `SOURCES`, the Provider-precedence rule and the audit text; the `exposure_profile` Link kind; the
Instrument page form accepting the pre-fill, listing unmapped rows and Dimensions not read, and the
existing total bar; save through `record_profile`; Guide pages. Fixture: a synthetic factsheet PDF
(invented fund; an asset class table totalling 99.8%, a region table totalling 100.2%, one asset class row
with wording the profile does not map, no sector table, and a printed as-at date), a synthetic profile
with a `map`, an Instrument with no profile for that date. Tests also cover a Dimension beyond
tolerance (filled as printed, difference shown, save refused by `record_profile` with no tick). `needs-design`
comes off #90.
