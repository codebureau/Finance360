# 0039. Document profile column bands: matching a label in a right-hand column

**Status:** Proposed
**Date:** 2026-12-20
**Issue:** #196 (amends ADR-0024 section 3; sits beside ADR-0034 and ADR-0035)

## Context

A field label must start its Line (`_label_end`), and a Line runs the full page width. Lease schedules and
quotes print two columns of label/value pairs side by side, so a right-hand label never starts a Line. The
workaround (anchor on a left-hand label and take the second figure with `nth`) breaks when that left row is
absent. Rules that stay: the matcher is closed and exact, no fuzzy matching, a profile holds no values, a
failed read is named and never guessed (ADR-0024, ADR-0035).

Why not infer columns from a gap: in these layouts the gap between a label and its own right-aligned value
is as wide as the gap between the two columns, so any gap threshold either splits label from value or fails
to split the columns. A heuristic here would silently read the wrong figure on some documents.

## Decision

### 1. An explicit band on a field: `band`

```
{"key": "residual_inc_gst", "type": "money", "labels": ["Residual inc GST"], "pair": "same_row",
 "band": {"from": 0.5}}
```

- `band` is optional, with `from` and `to` as fractions of the page width (`from` default `0`, `to`
  default `1`; `0 <= from < to <= 1`; at most three decimals, else a `ProfileError`). A fraction, not points,
  so one profile reads A4 and Letter alike.
- A word is in the band when its **left edge (`x0`) is at or past `from * width` and before `to * width`**.
  The author puts the boundary in the gutter between the columns, so there is no tolerance and no
  heuristic. A word straddling the edge belongs to the band its `x0` falls in.
- **Absent, nothing changes.** Matching works on the whole Line exactly as now. This is what keeps every
  shipped and owner profile reading with the identical outcome: the key is opt-in per field, there is no
  default band, and no existing profile contains it. No schema version exists beyond the profile's own
  `version`, which the owner bumps only when they edit a profile; no migration.
- `band` is allowed on every field `type` and `pair`. It is not allowed on a table, a section or a
  column (tables keep locating columns by header, ADR-0034).

### 2. Behaviour inside a band

The matcher builds a **banded view**: each Line of the document reduced to its words in the band (a Line
with none is dropped from the view). The field is then matched against that view by the unchanged rules:

- The label must start the banded Line (`_label_end` on the banded words).
- `same_row`: the words after the label to the end of the band, not of the page.
- `next_line` and `in_sentence`: the next banded Line below, so the right column's next row, with the
  existing two-Line window and page-break crossing. `nth` counts figures within those words only.
- A `section` still bounds the field by whole-Line start and end labels (sections are not banded); the
  field's banded Lines are those inside that range.
- Same label in both columns: the band chooses which. Two matches in one band are `ambiguous`, as today.
  A field without `band` still sees only the Line-start label (the left one), as today.
- A document with no positions (pasted text) fails a field that has a `band` with the existing
  `no_positions` reason, as tables do.

### 3. What `test_profile` reports

No new shape. A field that sets `band` echoes it (`from`, `to`) beside its found state, page, label and
figures, so the author sees which strip matched. `get_profile_schema` carries `band` from the schema, and
`read_document_words` already gives each word's `x0`/`x1` and each page's `width`, enough to pick the
boundary. `to_json` round-trips it.

## Consequences

- A right-hand pair reads by its own label; the profile no longer depends on an unrelated left row.
- Existing profiles are untouched by construction (absent key, same code path on the whole Line).
- The author must choose a boundary, and a layout that shifts columns past it fails with a named reason
  (`label_not_found`), never a wrong figure. Foreclosed: inferred columns, a `column: n` index, fuzzy or
  mid-line label matching, bands on tables, per-page or per-row bands.

## Alternatives rejected

- **A gap heuristic (a named gap constant).** Unsafe, as in Context: label-to-value gaps match column gaps.
- **`column: n` with gap-found columns.** Inherits the same fragility, with a number on top.
- **Both (a gap by default, a hint to override).** Changes outcomes for existing profiles; the opt-in
  guarantee is lost.
- **Points rather than fractions.** Tied to the page size.

## Not decided here / routine follow-on

For the Developer, re-diffed against #196's Outcome:

- **Matcher:** a pure helper that builds the banded view (Lines and the `whole` list, by identity so
  `_paired` still finds the next Line); `FieldSpec.band` and its validation; schema, `to_json` round-trip.
- **Tests:** unit (in-memory two-column Lines, no database): label in the right band, `same_row`, `nth`,
  `next_line`, `in_sentence`, the same label in both columns, an empty band, a word on the boundary, no
  positions, each `ProfileError`; Hypothesis not needed. Integration: none new. One synthetic fixture PDF in
  the lease schedule's two-column shape with a golden read; existing profile tests unchanged (they prove the
  opt-in guarantee).
- **Docs:** Guide `18-writing-a-profile.md` (the key, how to pick the boundary from `read_document_words`);
  the MCP authoring skill and how-to; `get_profile_schema`.
- **UI/iconography:** none.
