# 0036. Import profiles and Import targets: reading a column file as data

**Status:** Proposed
**Date:** 2026-12-03
**Issue:** #8 (amends ADR-0013 sections 2 and 5b; extends ADR-0027)

## Context

Every column-file format is a code Importer today (only the investment platform's exists), so a super
fund's transactions export would need code and a release. `docs/requirements.md` promised a confirmed,
saved **Import profile**; ADR-0013 section 5b left `config` to be populated by it. Document profiles
(ADR-0024, 0026, 0027, 0034, 0035) already solve the same problem for PDFs: closed vocabulary, data not
code, proposed over MCP, activated by the owner. This ADR mirrors that, for CSV, and stays as thin as the
first case needs: **one generic Importer, one target, one shipped synthetic profile.**

Rules that stay: an Importer is a pure function from bytes to canonical records, given its `config`
(ADR-0013); matching is closed and exact (no regular expressions, no fuzzy matching, no guessing); a
profile is data and holds no values; a failed read is named, never guessed; money is exact (AGENTS.md rule 3).

## Decision

### 1. Shape

```json
{
  "key": "example_super_transactions", "version": 1,
  "title": "Example Super transactions export",
  "target": "super_transactions",
  "recognise": {"header": ["Date", "Description", "Type", "Amount"]},
  "currency": "AUD",
  "columns": {
    "date":   {"header": "Date", "formats": ["YYYY-MM-DD"]},
    "type":   {"header": "Type"},
    "amount": {"signed": {"header": "Amount"}, "symbol": "$", "negate": false},
    "description": {"header": "Description", "skip": true}
  },
  "types": {"Employer contribution": "concessional_contribution",
            "Fee": "fee", "Roll in": "roll_in"},
  "skip": {"blank": true, "undated": true, "zero_amount": true, "types": ["Rebalance"]}
}
```

- **`recognise.header`**: header wording that must all be present on the first non-blank row. Exact
  match after trimming and case-folding; extra columns are allowed. The header row is found by wording, so
  column order is irrelevant. More than one active profile recognising a file is a warning at activation, as
  for Document profiles.
- **`columns`** map the **target's fields** by header text (never by position). The first target's fields
  are `date`, `type`, `amount`; `description` is a located column whose handling **the target decides** (`keeps_description`,
  section 2). For `super_transactions` it is `false`, so `skip: true` is the only legal setting there: a
  Description carries employer and payee names Finance360 does not hold, so it never reaches a record.
- **`date.formats`**: one or more from a closed list (`YYYY-MM-DD`, `DD/MM/YYYY`, `D MMM YYYY`, `DD-MMM-YYYY`,
  `DD/MM/YY`). Month-first is not in the list. Tried in order; none parses means the row errors
  (`bad_date`).
- **`amount`** is one of: `signed` (one column), or `debit_credit` (`{"debit": {"header": ...},
  "credit": {"header": ...}}`; exactly one of the two holds a figure per row, else `both_or_neither`).
  `symbol` (optional, one of `$`, `A$`) is stripped; thousands commas are accepted; brackets mean negative.
  `negate: true` flips the printed sign (the ADR-0035 `printed_negative` idea, as a boolean). The result is
  the **signed cash effect on the Account**. More than the currency's minor-unit decimals is an error
  (`too_many_decimals`): never rounded. `currency` is required and must equal the Account's currency at
  Import (a mismatch blocks the file, as for any Importer).
- **`types`** is the closed `map`, as Document profile tables have: the file's wording (exact, trimmed,
  case-folded) to a **target kind**. A Type not in `types` and not in `skip.types` is `unmapped_type`:
  shown, blocks commit, and is never guessed (the investment platform Importer's `unrecognised` row is the
  precedent, ADR-0013).
- **`skip`**: `blank` (blank lines), `undated` (rows with an empty date cell: totals, footers),
  `zero_amount` (markers), `types` (wording of rows to ignore). A skipped row is **counted with its
  reason** (`blank`, `undated`, `zero_amount`, `skipped_type`) and produces no record. Every row ends read,
  skipped for a stated reason, or errored; nothing is silently dropped.
- **No assumed sort order.** Rows are ordered by date after reading; ties keep file order.
- No `sort`, `regex`, `if` or computed values. New freedom is a schema key plus code, never profile behaviour.
- **Real-data guard:** the same validator as Document profiles (`_digit_run`: no run of six or more digits,
  or nine once spaces and dashes are removed; no names from the vocabulary check) runs on save and on
  load. The only free wording is header text and Type wording.

### 2. Target: a registry of Import targets, one entry now

An **Import target** (CONTEXT.md) is registered once in `capabilities/imports/`, like a Fill target: key,
Stream, the **closed kinds** a profile may map to, each kind's **expected sign**, the fields a profile must
map, `balance_source` (whether Transactions from it may derive a balance) and `keeps_description`
(whether a mapped Description is stored on the Transaction).

First entry, `super_transactions`: Stream `cash`, `balance_source: false`, `keeps_description: false`.

| Kind | Expected sign | New? |
|---|---|---|
| `concessional_contribution` | positive | new |
| `non_concessional_contribution` | positive | new |
| `division_293_release` | negative | new |
| `roll_in` | positive | new |
| `roll_out` | negative | new |
| `fee` | negative | existing cash kind |

- ADR-0013 section 2's cash Stream `kind` list **gains** the five new kinds (adding a kind is an ADR matter;
  this is that decision). A row whose sign contradicts its kind errors (`sign_unexpected`), never flips.
- **Marker rows are not a kind.** A zero-amount row (rebalance, or a roll-out beside a Division 293 payment)
  is skipped, so it changes no figure and stores nothing. A non-zero row is always a real movement.
- **`balance_source: false`** means the Account's balance is never derived from these Transactions (it
  comes from the Super statement). The Importer never presents the export as a balance source; the
  service and the staged diff say "contributions and movements, not a balance".
- **A second target** (a bank account, say) is one more registered entry: its Stream, its kinds (existing
  `deposit`, `withdrawal`, `interest`, `fee`), its sign rules, its required fields. The generic Importer,
  the schema and the lifecycle do not change. It may set `keeps_description: true` (a bank statement is hard
  to use without its descriptions); how a stored Description is masked over MCP is decided with that target. A target that needs a field the vocabulary lacks (a quantity,
  a unit price) adds a column key by ADR. No target framework: a plain list of entries, as Fill targets.

### 3. Relationship to Import source

A profile is a **format**, reusable across Accounts; an Import source binds the generic **column-file
Importer** (key `column_file`) to **one Account**. Its `config` is `{"profile": "<key>"}`, validated against
the Importer's JSON Schema (ADR-0013 section 5b), and the service additionally checks the profile exists,
is active and has a target that suits the Account (a super Account takes `super_transactions`).

- **Which version:** `config` names the **key only**. An Import uses the **active version at that time**,
  so a corrected profile applies to the next Import with no edit to any Import source. Each `import` row
  records the `profile_key` and `profile_version` it was read with; a committed Import is never re-read
  (its content and records stand). To re-read a file with a newer version the owner discards the staged
  Import and adds it again (ADR-0013's file-hash rule).
- **Recognition:** the Importer's `claims` is "some active Import profile recognises the header"; the
  active profiles are passed in as an argument, like `config`, so the Importer stays pure. At the first
  Import the claiming profile is proposed for the Import source's `config`; if several claim, the owner
  picks. If the key has no active version, the Import is refused naming the key.
- Coverage and supersession are per Import source and Stream (ADR-0013 section 5b), unchanged. **Coverage
  is the earliest to the latest date of every dated row in the file, skipped rows included**, so a file
  that ends in markers still covers its period.
- The Importer's output uses the existing `CanonicalRow`; `description` stays `None` unless the target
  keeps descriptions (not `super_transactions`).

### 4. Lifecycle: reuse the Document profile one

Same states (Proposed, active, retired), same owner-only activation in Settings, same append-only,
validate-on-save-and-load and containment rules (ADR-0027 section 5), with a Session only for activation.
Reusing the table is honest here: the lifecycle columns are identical. So `document_profile` is
**generalised** with a `kind` column (`document` | `import`, default `document`), unique on
(`kind`, `key`, `version`), and the Settings list shows both. What differs is only the validator, the
registry and the test snapshot. Shipped profiles are data files beside the Importer, not rows; a saved
active profile with the same key wins (ADR-0024 section 3). `test_document_sha256` records the Library
CSV the profile was tested on. Activating re-runs the test.

### 5. Authoring over MCP

The Library already accepts `text/csv` (ADR-0026), so the owner adds the export to the Library first. Same
token, scope (`mcp:profiles`) and per-call audit as ADR-0027 section 3; nothing goes live from the
conversation. Tools, mirroring the Document profile ones:

| Tool | Does | Writes |
|---|---|---|
| `list_import_targets` | targets, fields, kinds and expected signs | nothing |
| `get_import_profile_schema` | the schema and closed vocabulary (formats, symbols) | nothing |
| `read_file_rows` | one Library CSV, at most 30 rows from a given row: masked as below | audit row |
| `test_import_profile` | draft JSON + Library document id -> the result in section 6 | audit row |
| `propose_import_profile` | draft + id -> validated, re-tested server-side, stored Proposed | one proposed row |

`list_profiles` gains a `kind` filter and shows shipped Import profiles as worked examples;
`list_library_documents` already covers the CSV (media type shown).

**Masking in `read_file_rows`:** the header row verbatim (after the vocabulary mask); every row cell
passes the document masking (names, ABN, TFN, e-mail, digit runs of six or more become `#`; money kept).
A cell in a column that is **not** a date or amount column is shown only if the column has **12 or fewer
distinct values and each is 40 characters or fewer**: a Type column qualifies, a Description column
does not. Otherwise the cell is replaced by `<text, n chars>`. So employer and payee names do not leave
the host, and the author can still see the Type wording needed for `types`. This is the same
export-to-the-owner's-own-client bargain as ADR-0027 section 4, and the Guide says so.

**`test_import_profile` returns counts, kinds and amounts only, never a text cell**, except an
unmapped Type's wording under the same low-cardinality, 40-character, masked rule (the author cannot map
what is hidden). Amounts are text decimals with their kind.

### 6. Checks: what a test reports and what blocks a propose

A test returns: `header_found` (and which required header is missing); counts of rows `read`, `skipped` by
reason and `errored` by reason (`bad_date`, `bad_amount`, `too_many_decimals`, `both_or_neither`,
`sign_unexpected`, `currency_mismatch`); rows and total per kind (exact `{minor, ccy}`); `unmapped_types`;
and the **Coverage** (first and last date, counts of dated rows).

- **Blocks propose:** header not found; any errored row; any `unmapped_type`; zero rows read; no dated row
  (no Coverage); a schema, target or real-data-guard failure.
- **Warnings (do not block):** skipped rows (with counts), rows out of date order, a Coverage under one
  month (an export that looks too short), a second profile also recognising the file.
- **Tolerance:** none is needed and none is added. Amounts are exact minor units from the cell, never
  rounded. The export holds no total for a check to agree with, so there is no residual line. Judgments (the
  warnings above) are tolerant; the figures are not touched.

## Consequences

- A new column-file layout becomes a conversation plus one review click, with no code and no release,
  and a second invented layout (other names and order, another date format, debit and credit columns or a
  symbol) reads through its own profile.
- Foreclosed: a `super_transactions` profile storing or showing a Description; deriving a balance from these Transactions;
  guessing an unmapped Type or a wrong sign; month-first dates; position-based columns; regular
  expressions; conditional or computed profile behaviour; pinning an Import source to a profile version;
  re-reading a committed Import; marker rows as records.
- One generalised table: Document-profile code that lists or loads profiles must filter by `kind`.
- ADR-0013's canonical cash kinds grow by five; the derived-balance code must ignore Streams whose target
  has `balance_source: false` (the super Account's Behaviour does not derive from them anyway).
- Not an in-app AI call: authoring is an owner-initiated MCP export, audited (ADR-0027).
- UI: Settings -> Profiles gains a kind column and the same Proposed review. No new iconography or
  design-language additions.

## Alternatives rejected

- **A sibling `import_profile` table.** Duplicates every lifecycle column and the Settings code for no
  gain; revisit only if the two diverge.
- **A `marker` kind.** Stores rows that change no figure and invites a balance reading; skipping with a counted
  reason is clearer.
- **`config` holding the whole mapping (no profile).** Every Account would repeat the format and a fix would
  need an edit per Import source.
- **Pinning a version in `config`.** Makes a corrected profile need a manual repoint; each Import's recorded
  version already gives provenance.

## Not decided here / routine follow-on

Exact class, constant and error-wording names; the list of header and Type wording limits beyond those
stated; the Import status screen's copy. For #8's slices, re-diffed against its Outcome:

- **Slice 2 (generic Importer):** schema and loader for Import profiles; the `column_file` Importer and the
  `super_transactions` target entry; the `kind` column migration and the `profile_key`/`profile_version`
  columns on `import`; the five new cash kinds; Coverage as above; staged Import, diff, confirm via the
  existing service; shipped synthetic profile and synthetic export; a second invented layout and profile
  (different names, order, date format, debit/credit or symbol) with a test that no code changes;
  extend `fixtures/sample_household/`; `test_importer_real_samples.py` gains the vendor folder; Guide
  page. Tests: unit (in-memory bytes, no database) for the reader, each error reason and the sign rule,
  Hypothesis for exact amounts (parse then format round-trips; no float); integration for the migration,
  Coverage and supersession. Money and sign are invariant work: break each rule once to prove a test fails.
- **Slice 3 (MCP and Settings):** the five tools, the masking rule above, audit rows, the skill
  `author-import-profile` and how-to, Settings list/review/activate for `kind=import`, failed-to-load
  display, `docs/mcp-setup.md` update.
- **Slice 4 (Division 293):** the prediction reads current `concessional_contribution` and
  `division_293_release` Transactions for the financial year to date, shows the Import and its Coverage as
  the source (traceable figures), and says when no Import covers the year.
- **Docs:** CONTEXT.md is updated in this PR; the ADR README index row; `docs/requirements.md` "Importers"
  gets no change.
