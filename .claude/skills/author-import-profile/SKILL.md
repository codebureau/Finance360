---
name: author-import-profile
description: Write a Finance360 Import profile for a CSV export in the owner's Library, over the finance360 MCP server, and propose it for the owner to review. Use when the owner asks for a profile for a new export layout (a super fund's transactions, say), or to fix one that no longer reads.
---

# Author an Import profile

An **Import profile** is data: the header wording that recognises one layout of a CSV export, the
columns to read each field from, the date formats and amount shape, and what each Type means. You draft
it, test it against the real file, and **propose** it. A **Proposed profile** is saved switched off. Only
the owner, signed in, can activate it, so nothing you do goes live.

The rules for the profile itself are in `frontend/src/guide/19-import-profiles.md` (the Guide page "Import
profiles: getting an export read"). Read it before drafting. This skill is the procedure.

The tools come from the `finance360` MCP server (`docs/mcp-setup.md` sets it up). In Claude Code they
appear as `mcp__finance360__<tool>`. If they are missing, stop and tell the owner; do not look for
another way in.

## Before you read any rows

Say, in your own words, before the first `read_file_rows` call, and wait for a yes:

- **What will be sent:** up to 30 masked rows of the file a call, to the AI provider behind this client,
  under the owner's own account. Finance360 cannot see what happens to them next.
- **Where:** from the owner's Finance360 instance to this session, then to the provider.
- **What masking does and does not do:** names and e-mail addresses Finance360 holds become `*`, and runs
  of six or more digits that are not money become `#` (also across two cells or a line break). A **date or
  amount column** is shown, with only a bare run of six or more digits hidden. Any **other column** is shown only if it has 12 or fewer distinct
  values of 40 characters or fewer (a Type column); otherwise each cell is `<text, n chars>` (a Description
  column). A name Finance360 does not hold that sits in a column with few short values is **not** masked.
- **That a long iteration uses their plan's allowance.**

Read only the rows the profile needs: the first call usually shows the header and the Types.

## Steps

1. **The target.** `list_import_targets`: pick the Import target the file belongs to, with its closed
   kinds and the sign each expects. `get_import_profile_schema`: the JSON Schema the profile must satisfy,
   with the date formats and amount symbols. If no target fits, stop and tell the owner: a new target is a
   code change, not a profile.
2. **A worked example.** `list_profiles` with `kind: "import"`: a shipped profile carries its JSON as an
   example. Copy its shape, never its wording.
3. **The file.** `list_library_documents` (use `name` to narrow): find it by file name and note its id; its
   `media_type` must be `text/csv`. If the owner has not added it to the Library, ask them to; you cannot.
4. **The rows.** `read_file_rows` from the header (default) and onward as needed. `columns` says how each
   column was treated. Rows are numbered as the Importer numbers them: the header is a record.
5. **Draft.** Write the JSON: `key`, `version` (a new key starts at 1), `title`, `target`, `recognise.header`
   (every header the profile reads), `currency`, `columns` (`date` with its `formats`, `type`, `amount` as
   `signed` or `debit_credit`, with `symbol` and `negate` only where the file needs them, and
   `description` with `"skip": true` where the target does not keep it), `types` (the file's Type wording
   to a target kind) and `skip` (`blank`, `undated`, `zero_amount`, and Types to ignore).
6. **Test.** `test_import_profile` with the draft and the document id. Read `blocking`, `counts`, `kinds`
   (rows and exact totals), `unmapped_types` and `coverage`. Fix and test again.
7. **Propose.** When `acceptable` is true, call `propose_import_profile`. It tests the draft again on the
   real file and saves it only if that passes. Tell the owner it is saved as Proposed, **not active**, and
   that they review it beside its file under Settings, Import profiles and activate it there. Say which
   key and version.

## Rules

- **Stop after 3 failed iterations.** Count each test that is not `acceptable`. On the third, stop and
  report to the owner what was found and what was not. **Never loosen a rule, widen the header wording,
  map a Type to a kind that is merely close, or skip a Type you have not understood just to make a test
  pass.** An unmapped Type is the owner's to explain.
- **A wrong sign is an error, never fixed by flipping.** If the amounts print with the opposite sign to the
  target's expectation for every row, `negate` says so; if only some rows differ, the Type is wrong.
- **Never write anything from the file into the repo, an issue, a commit, a PR or a chat summary.** That
  means cells, header wording copied from the file, Type wording, amounts, dates and file names. Your
  summaries name keys and counts ("12 rows read, 3 skipped, 1 unmapped Type"), nothing printed in the
  file. Examples you write down use invented values.
- **Nothing personal in the profile:** no name, employer, e-mail or member number, and no run of six or
  more digits in any header or Type wording. The profile is stored and shown in Settings.
- **Test before you propose, every time,** and propose the exact JSON you last tested.
- **You cannot activate, edit or retire a profile.** If the owner asks you to, say that only they can, in
  the app. A refused proposal saves nothing: read the reason (it names counts and keys, not cells), fix and
  test again. A key and version already saved are refused: raise `version`.
- **Do not write the profile into the repository.** It lives in the owner's instance. (Shipped profiles are
  added by a developer, in a pull request, with a synthetic fixture.)

## Reading the amounts

- `amount.signed` reads one column; `amount.debit_credit` reads a `debit` and a `credit` column, exactly one
  holding a figure on each row. The result is the signed cash effect on the Account.
- `symbol` (`$` or `A$`) is removed; thousands commas are accepted; brackets mean negative. More decimal
  places than the currency has is an error, never rounded.
- Dates are day first. List every format the file uses, in the order to try them; a month-first date is not
  read.

## When you finish

Report to the owner: the key and version proposed, how many rows were read, skipped and unmapped, the
Coverage, and the id to open in Settings, Import profiles. Nothing from the file.
