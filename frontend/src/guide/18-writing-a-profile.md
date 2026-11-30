# Writing a Document profile

A Document profile is a small JSON file that tells Finance360 how to read one layout of a statement. You can write one by hand, with an AI client of your choice, or with Claude Code and the repository's `author-document-profile` skill. This page is the same for all three. For what a profile is and how you review and switch one on, see [Library](/guide/library).

Write it in this order, and test after each step. Everything below uses invented wording.

## The parts of a profile
- **`key`, `version`, `title`.** The key is lower case letters, digits, `.`, `_` or `-`. A saved profile is never edited: a change is a new `version` of the same key. Proposing a key and version that are already saved is refused.
- **`target`.** The form the profile fills. Every field and table key must be one the form has, with the type the form gives it. The `list_fill_targets` tool lists the forms with their fields and rows, and the shipped profiles in Settings, Document profiles are worked examples to copy from.
- **`claim`.** Phrases the document must all contain for the profile to recognise it, such as the statement's title and a heading only that layout has. Choose phrases that name this layout, not words every statement shares.
- **`fields`.** One entry for each figure: its `key`, its `type` (`money`, `fy` for the year a period ends in, `text` or `date`), its `labels` and its `pair`.

## Labels and pairing
- A **label** is the exact wording printed next to the figure, such as `Opening balance`. Finance360 matches wording exactly (ignoring case and extra spaces) and never guesses. List every variant the layout uses in `labels`.
- **`pair`** says where the figure sits: `same_row` (on the same line as the label) or `next_line` (on the line below it). Those are the only two.
- If a label is printed twice in the area searched, the field is reported as **ambiguous** and nothing is read. Narrow it with a section.
- Mark a field `required` only when the form cannot be filled without it. A missing required field makes the whole profile fail. Do not loosen `required` to make a test pass; fix the label instead.
- `negative_ok` allows a negative figure (an investment return). `absent_means_zero` reads a line the statement omits when it is nil as zero. `repeats` reads a label that appears on several rows and adds them.

## Sections
A **section** is an area of the page, from a start phrase to an end phrase, such as `Your investment options` to `Important information`. Give a field a `section` to search only inside it, which fixes an ambiguous label. A table uses a section, or its own `end` phrases, to say where it stops: a table with neither is refused.

## Tables
A table reads repeated rows, such as a fund's investment options. Its `key` is the form's row group. Each column has a `key`, a `type` (`text`, `money`, `decimal` or `percent`) and `header` wording: the words in the table's header line. Finance360 finds one header line, then reads each line beneath it as a row, matching each cell to its column by where it sits on the page.
- A line with no figure in it (a sub-heading, a wrapped name, a footer) is not a row. It is counted and never read.
- Set `required` on a table the form needs. A required table that is not found fails the profile.
- A cell that does not read is shown with a reason. Nothing is rounded or filled in.
- Pasted text has no page positions, so a table cannot be read from it.

### `map`: wording to a fixed list
A `text` column whose form column has a fixed list of values (for example, the asset classes an investment is split across) takes a `map`: each printed wording and the list key it stands for, such as `{"text": "Australian shares", "to": "australian_shares"}`. The whole cell must match, exactly. Several wordings may map to one key. A row whose wording is not mapped is shown as unmapped and left for you to fill; it is never put under "other" for you. Mapping is available for the forms that have such a list, which includes the Exposure profile form: its form is `reference.exposure_profile`, with one table for each Dimension (`asset_class`, `region`, `sector`, `exposure_currency`), each with a `label` column that takes a `map` and a `weight` column of type `percent`, and one field, `as_at`, of type `date`. Each Dimension's weights are checked against 100% within a point, and a profile cannot loosen that.

## Checks
A **sum** says that one figure equals others: `{"total": "closing", "plus": ["opening", "contributions_in"], "minus": ["withdrawals"]}`. It catches a figure read from the wrong place. A table's rows are also checked against the form's own total, and a profile cannot loosen that. A difference is shown on its own line and does not stop the profile reading.

## What never goes in a profile
A profile is stored and shown to anyone who can open Settings, and it is sent to the AI client you use to write it.
- **No personal details:** no name, address, employer, account holder, e-mail address or member name.
- **No digit run of six or more**, in a label, a claim phrase, a section or a `map` text. That would be an account, member or reference number. A profile that holds one is refused, and so is one split into pieces by single spaces, dashes or slashes (`123/456/789`) or one that holds nine digits split by spaces or dashes. A date such as `31/12/2025` is fine.
- **It must find something.** A draft that finds no figure and reads no table row on its test document is not saved or activated, however its fields are marked.
- **No figures from the document.** A profile holds wording that is the same on every statement of that layout, never a balance or a date.

## Test, then propose
1. Add the document to the [Library](/library).
2. In Settings, Document profiles, **Paste a profile**, paste the JSON and pick the document. The result shows each figure found and where, anything not found, and whether the sums agree.
3. When it reads, **Save as proposed profile**. Review it, then **Activate profile**. Only you, signed in, can activate.

From Claude Code the same steps are the `test_profile` and `propose_profile` tools: `propose_profile` tests the profile again on the real document, saves it only if it reads, and never activates it. After three failed tries, stop and fix the labels by hand rather than weakening a `required` field.

## What it costs
Writing a profile with an AI client uses that client's own plan allowance, in the account you signed in with. Finance360 makes no AI call and adds no cost. A long back and forth uses more of your allowance, so read only the pages the profile needs. Writing the JSON by hand with this page and pasting it costs nothing.
