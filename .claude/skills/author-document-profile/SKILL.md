---
name: author-document-profile
description: Write a Finance360 Document profile for a statement in the owner's Library, over the finance360 MCP server, and propose it for the owner to review. Use when the owner asks for a profile for a new statement layout, or to fix one that no longer reads.
---

# Author a Document profile

A **Document profile** is data: the phrases that recognise one layout of a statement, the labels to
read each figure beside, the sums that must agree and, for repeated rows, a table. You draft it, test
it against the real document, and **propose** it. A **Proposed profile** is saved switched off. Only
the owner, signed in, can activate it, so nothing you do goes live.

The rules for the profile itself are in `frontend/src/guide/18-writing-a-profile.md` (the Guide page
"Writing a Document profile"). Read it before drafting. This skill is the procedure.

The tools come from the `finance360` MCP server (`docs/mcp-setup.md` sets it up). In Claude Code they
appear as `mcp__finance360__<tool>`. If they are missing, stop and tell the owner; do not look for
another way in.

## Before you read any words

Say, in your own words, before the first `read_document_words` call, and wait for a yes:

- **What will be sent:** the masked words of the pages you name, to the AI provider behind this
  client, under the owner's own account. Finance360 cannot see what happens to them next.
- **Where:** from the owner's Finance360 instance to this session, then to the provider.
- **What masking does and does not do:** runs of six or more digits that are not money become `#`
  (also when split by single spaces, dashes or slashes); names and e-mail addresses Finance360 holds
  become `*`, and so do a Member's name in a longer or shorter form and an institution's name with or
  without "Fund", "Super" or "Pty Ltd". Money, dates and financial years stay. A name Finance360 does
  not hold (an employer, an address) is **not** masked: a contributions list repeats the employer's
  name on every line, so it goes to the provider each time. File names from the listing are masked the
  same way.
- **That a long iteration uses their plan's allowance.**

Read only the pages the profile needs, one to three at a time (five at most).

## Steps

1. **The form.** `list_fill_targets`: pick the Fill target the document belongs to, with its fields and
   row groups. `get_profile_schema`: the JSON Schema the profile must satisfy. If no target fits, stop
   and tell the owner: a new form is a code change, not a profile.
2. **A worked example.** `list_profiles`: a shipped profile for the same target carries its JSON as an
   example. Copy its shape, never its wording.
3. **The document.** `list_library_documents` (use `name` to narrow): find it by file name and note its
   id and `text_status`. It must be `extracted`. If the owner has not added it to the Library, ask
   them to; you cannot.
4. **The words.** `read_document_words` for the pages you need. A word is `[text, x0, x1]`; a line has
   its `top` and `bottom`.
5. **Draft.** Write the JSON: `key`, `version`, `title`, `target`, `claim`, `fields` (each with
   `labels` and a `pair` of `same_row`, `next_line` or `in_sentence`), `sections`, `sums` and, for repeated rows,
   `tables` with their columns and `header` wording. A new key starts at `version` 1.
6. **Test.** `test_profile` with the draft and the document id. Read the outcome, each field's state
   and matched label, each check and each table's rows. Fix the labels and test again.
7. **Propose.** When `acceptable` is true, call `propose_profile`. It tests the draft again on the real
   document itself and saves it only if that read is `ok`, or `warnings` with every required field and
   row group found. Tell the owner it is saved as Proposed, **not active**, and that they review it
   beside the document under Settings, Document profiles and activate it there. Say which key and
   version.

## Rules

- **Stop after 3 failed iterations.** Count each test that does not reach `ok` or an acceptable
  `warnings`. On the third, stop and report to the owner what was found and what was not. **Never
  loosen a `required` field, drop a check or widen a label list just to make a test pass.**
- **Never write document text or values into the repo, an issue, a commit, a PR or a chat summary.**
  That means words, labels copied from a document, figures, dates and file names. Your summaries name
  keys and states ("`closing` found, `fees` not found"), nothing printed on the statement. Examples you
  write down use invented values.
- **Nothing personal in the profile:** no name, address, employer, e-mail or member name, and no run of
  six or more digits (an account, member or reference number) in any label, claim, section or `map`
  text. The profile is stored and shown in Settings.
- **Test before you propose, every time,** and propose the exact JSON you last tested.
- **You cannot activate, edit or retire a profile.** If the owner asks you to, say that only they can,
  in the app. A refused proposal saves nothing: read the reason (it names keys, not values), fix and
  test again. A key and version already saved are refused: raise `version`. A draft that finds no
  figure and reads no table row is refused too, however its fields are marked.
- **Do not write the profile into the repository.** It lives in the owner's instance. (Shipped
  profiles are added by a developer, in a pull request, with a synthetic fixture.)

## Money field keys

Beyond `negative_ok`, `absent_means_zero` and `repeats`, a money field takes these (each is in the
schema `get_profile_schema` returns):

- `printed_negative: true`: the statement prints the amount with a minus or in brackets and the form
  holds it positive. A positive print fails the field (`not_negative`), so a changed layout is named.
  Never together with `negative_ok`.
- `nth` (1 to 5): take the nth figure after the label, for a total row with several figures. Fewer
  figures than `nth` fails the field (`too_few_figures`).
- `pair: "in_sentence"`: the amount is inside a sentence. The label is the words that start the
  sentence; the first figure in the rest of that line and the whole next line is taken, and one
  trailing `.`, `,` or `;` is dropped. A bare number such as a year also counts as a figure, so use
  `nth` to pass it.
- `band: {"from": 0.5}` (any field): read only the words whose left edge is in that strip of the page,
  as fractions of the page width (`from` default 0, `to` default 1, `from` below `to`, at most three
  decimals). For a layout with two columns of label/value pairs, where a right-hand label does not
  start its line. Choose the boundary in the gap between the columns: a word's `x0` divided by the
  page's `width` (both from `read_document_words`). Inside the band the label must start the band's
  part of the line, `same_row` stops at the band's edge, and `nth` counts the band's figures only.
  Not on a table, section or column. Pasted text fails it (`no_positions`). `test_profile` echoes the
  band on each field that sets one. A layout that moves a column past the boundary gives
  `label_not_found`, never a wrong figure.

Labels and section phrases must start their line; a section with no end phrase runs to the document's
end, and other labels then turn `ambiguous`.

## Tables

A table reads repeated rows (a fund's investment options). Its `key` is the Fill target's row group.
Each column needs a `key` from the target, a `type` (`text`, `money`, `decimal`, `percent`) and
`header` wording copied from the header line. The table needs a stated end: a `section` or `end`
phrases. A Line is a row only when a figure sits in one of its figure columns; any other (a wrapped
note, a sub-heading) is skipped, not read. A column the form does not take, such as a trailing
percentage, is listed as `{"key": ..., "skip": true, "header": [...]}`: it is located like the others
(so its header must be on the header line) but its words are dropped; it takes no `type` or `map`. The target decides what the rows must add up to;
the profile cannot loosen it. Test shows rows as counts, pages and numbers only, never a text cell's
wording: use `read_document_words` to see the wording and check the header words.

## Mapping a row's wording to labels (the Exposure profile target)

The Exposure profile target (`reference.exposure_profile`, a fund factsheet's allocation tables) is
listed by `list_fill_targets`: one row group per Dimension (`asset_class`, `region`, `sector`,
`exposure_currency`), each with a `label` column (text, with the Dimension's labels as its
vocabulary) and a `weight` column (`percent`), plus one `as_at` field of type `date`. A table's `key`
is the Dimension's key. A `text` column whose target column has a fixed vocabulary takes a `map` of
`{"text": <printed wording>, "to": <label key>}`:

- `to` must be a key in the vocabulary that `list_fill_targets` returns for that column.
- `text` is matched on the whole cell, exactly (case, spacing and punctuation ignored), never as a
  prefix or a fuzzy match. Several wordings may map to one label.
- A row you do not map is left unmapped and shown to the owner to type. Never map an unfamiliar row to
  `other`, or to a label that is merely close, to make a total add up. Map `other` only where the
  factsheet itself prints an "Other" row.
- A mapping wording is checked like a label: no run of six or more digits.

## When you finish

Report to the owner: the key and version proposed, the outcome (`ok` or `warnings`), which fields were
found and which were not, and the id to open in Settings, Document profiles. Nothing from the
document.
