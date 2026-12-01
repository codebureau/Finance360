# 0035. Document profile vocabulary: a skipped column, a printed sign, the nth figure, an amount in a sentence

**Status:** Accepted
**Date:** 2026-12-01
**Issue:** #148 (amends ADR-0034 sections 1 and 8; ADR-0024 section 3)

## Context

Authoring a profile for a real super annual statement (#9 dogfood) found four layout shapes the closed
profile vocabulary cannot read: a table column the form does not take, an outflow printed negative that the
form holds positive, a total row with several figures (gross, tax, net), and an amount inside a sentence.
Each is general, not one fund's quirk. Rules that stay: the matcher is closed and exact (no fuzzy
matching, no regular expressions); a profile is data and holds no values; a failed read is named and left
to type, never guessed; `test_profile` reports found state, page, label and figures, and no text-cell
content (ADR-0034 sections 1 and 8; ADR-0027). Every addition below is a schema key or a `pair` value
with a fixed, closed meaning: new freedom is added as code plus a schema value, never as profile
behaviour.

## Decision

### 1. A skipped column: `skip: true` on a table column

```
{"key": "future_strategy", "header": ["Future strategy %"], "skip": true}
```

- A column with `skip: true` takes `key` and `header` only. `type` and `map` are not allowed on it (a
  `ProfileError`), and its `key` need not be a column of the Row group (the registry check against the
  target covers the other columns only). Its key is unique within the table, as now.
- It is **located like any column**: its header must be found on the header Line, so `header_not_found`
  and `ambiguous` apply to it as to the others. It takes part in the band edges, which is the whole point:
  the words under it fall in its band, not in a neighbour's.
- Its words are dropped. It has no cell, no reason and no entry in `test_profile`'s rows, and it never
  makes a Line a row (see the remainder below). A table needs at least one column that is not skipped.
- It may sit anywhere in the column order, not only last. Default `false`.

*Why:* the matcher's only change is "a located column that yields no cell". A column-level flag says that
directly; a separate `ignore` list would need its own header matching.

### 2. A printed sign: `printed_negative: true` on a money field

- Meaning: **the document prints this amount with a minus (or in brackets); the form holds it positive.**
  The matcher takes the printed amount, requires it to be negative or zero, and stores its absolute value.
  A zero (`0.00`, `-0.00`) is stored as zero.
- A printed **positive** amount fails the field with the new reason `not_negative`, and the field is left
  to type. Deliberate: a profile is for one layout, and a statement that prints the amount the other way has
  changed shape, so it is named, not silently accepted.
- `money` fields only. It is a `ProfileError` to combine it with `negative_ok` (which means "keep the
  sign") or to give it to a non-money field. It combines freely with `pair`, `section`, `nth`, `required`,
  `absent_means_zero`, `zero_in_sums` and `repeats` (the flip is applied to each row before the rows are
  added). Default `false`.
- Sums see the stored (positive) value, so `closing = opening + in - withdrawals` agrees. `test_profile`
  reports the stored positive amount and the field as found. The document's own wording is one
  `read_document_words` call away, as for every figure.

### 3. The nth figure: `nth` on a money field

- `nth` is an integer from 1 to 5. **Absent, today's rule holds exactly** (the first word paired to the
  label, with a lone `$`, `-` or `(` prefix word joined to the next). When present (even `1`), the paired
  words are read as **figures**: a word that parses as an amount, with a lone prefix word joined to the next
  as now. Words that are not figures are skipped, and the nth figure is taken.
- It applies to the words paired by the field's `pair`: those after the label on its Line (`same_row`), the
  Line below (`next_line`), or the window in section 4 (`in_sentence`). With `repeats`, it picks the nth
  figure on each row before the rows are added.
- Fewer than `nth` figures fails the field with the new reason `too_few_figures`. `money` only (a
  `ProfileError` otherwise). It combines with `printed_negative` and `negative_ok` (the sign rule is applied
  to the chosen figure).

*Why a number, not "last" or a column name:* total rows are positional ("gross / tax / net"), and a number
is exact with one meaning. "Last" is a layout-dependent guess.

### 4. An amount inside a sentence: `pair: "in_sentence"`

- A third value in `PAIRS`, beside `same_row` and `next_line`. The label still **starts its Line**
  (matching is by line start, unchanged).
- The window is **the words after the label on its Line, then the whole of the next Line** (the next Line
  in the document, as `next_line` has it, so a page break is crossed). The first figure in the window is
  taken, or the nth with `nth`; words that are not figures are skipped.
- A figure at the end of a sentence loses **one trailing `.`, `,` or `;`** before it is parsed (so
  `$1,234.56.` reads as `$1,234.56`). Nothing else is stripped; a bracketed negative `(1,234.56)` is
  untouched.
- No figure in the window fails the field with the existing `no_value`. The window is bounded at two Lines
  on purpose: a longer search is how a wrong figure gets picked.
- `money` only (`fy`, `date` and `text` keep `same_row` and `next_line`). It combines with `section`,
  `required`, `negative_ok`, `printed_negative`, `nth`, `absent_means_zero`, `zero_in_sums` and `repeats`
  as `same_row` does. An author who needs a figure other than the first in a sentence says so with `nth`;
  the matcher never judges which figure "means" the amount.

### 5. What `test_profile` reports

No new response shape (ADR-0034 section 8). A failure is the field's `reason`: `not_negative` or
`too_few_figures` (both new), or `no_value`, `not_an_amount`, `header_not_found`, `ambiguous` (existing).
A skipped column appears nowhere in the rows. `get_profile_schema` carries `skip`, `printed_negative`,
`nth` and `in_sentence` from the schema, so a proposing client needs no second source.

## Consequences

- Four layout shapes read without code per fund. Every addition is closed and opt-in, and the defaults
  reproduce today's behaviour, so every existing profile loads and reads unchanged.
- Foreclosed: matching a label mid-line; a search window beyond the next Line; choosing the "right" figure
  by meaning, magnitude or fuzzy text; a sign flip that accepts either sign (an `either` mode would hide a
  layout change); a skipped column whose header is not found.
- `printed_negative` fails loudly on a positive print. That costs one profile edit if a fund changes its
  layout, and prevents a wrong-signed total.
- Two reason codes join the Reading's vocabulary (`not_negative`, `too_few_figures`), so the reason wording
  in the client gains two entries.

## Alternatives rejected

- **A `sign` enum (`as_printed`, `flip`, `either`).** Two states are needed; a boolean beside `negative_ok`
  is the existing style.
- **The nth figure as a pair value (`same_row_2`).** Multiplies the closed set; `nth` composes with every
  pair.
- **A `capture` pattern for the sentence.** Regular expressions are excluded (ADR-0024 section 3).
- **A per-column `fill: false` that keeps its `type`.** A skipped column has no type to check; forbidding
  `type` makes the meaningless state unrepresentable.

## Not decided here / routine follow-on

Exact class and constant names, reason-code wording shown to the owner, and Guide copy. For the Developer,
re-diffed against #148's Outcome:

- **Gap 2 (the `_row_of` bug):** a Line is a row only if a **figure** is present in a non-skipped,
  non-`text` column (its words parse as that column's type), not merely a word, as the Guide already says.
  A wrapped note under the table is then a skipped Line.
- **Gap 6 (Guide):** state that a label and a section phrase must **start** their Line, and that a missing
  section end runs the section to the document's end, which makes other labels `ambiguous`.
- **Fixture:** extend the synthetic super statement (its PDF and the shipped
  `super_statement_sample_profile.json`) with each shape: an extra trailing column in the options table
  (`skip`), a wrapped note under it, negative printed outflow totals (`printed_negative`), a
  gross/tax/net total row (`nth`), and an amount in a sentence wrapped to the next line with a trailing full
  stop (`in_sentence`). Invented wording and values only.
- **Docs:** the Guide page `18-writing-a-profile.md` and the MCP authoring skill and how-to gain the four
  keys; `to_json` round-trips them (`load_profile(to_json(p)) == p`).
- **Tests:** unit tests (in-memory Documents, no database) for each key and each `ProfileError`
  combination; Hypothesis for the sign flip (the stored amount is exactly the absolute value of the printed
  amount); one golden read of the extended fixture. Sign is invariant work: break `printed_negative` once
  to prove a test fails.
