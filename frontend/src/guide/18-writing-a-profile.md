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
- **A label must start its line.** Matching is by the start of a line: a phrase in the middle of a line is silently not found. If the wording you want sits mid-line, use the words that begin that line as the label (see `in_sentence` below), or, for a right-hand column, set a `band` (see "Two columns side by side").
- **`pair`** says where the figure sits: `same_row` (on the same line as the label), `next_line` (on the line below it) or `in_sentence` (an amount inside a sentence, below). Those are the only three.
- If a label is printed twice in the area searched, the field is reported as **ambiguous** and nothing is read. Narrow it with a section.
- Mark a field `required` only when the form cannot be filled without it. A missing required field makes the whole profile fail. Do not loosen `required` to make a test pass; fix the label instead.
- `negative_ok` allows a negative figure (an investment return). `absent_means_zero` reads a line the statement omits when it is nil as zero. `repeats` reads a label that appears on several rows and adds them.

### Three more keys on a money field
- **`printed_negative`: printed with a minus, held positive.** Statements often print an outflow as `-$1,402.50` or `($1,402.50)` while the form holds it as a positive amount. `"printed_negative": true` reads the printed amount and stores its size without the sign, so a sum such as closing balance = opening + in - withdrawals still adds up. If the statement prints that figure *positive*, the field is **not read** (reason "not negative") and is left for you to type: the layout has changed, so it is named rather than quietly accepted. A printed zero is zero. Do not combine it with `negative_ok`, which means "keep the sign".
- **`nth`: the 1st to 5th figure after the label.** A total row can carry several figures, such as `Fees summary $450.00 $67.50 $382.50` (fee, rebate, net). Without `nth` the first word after the label is taken. With `"nth": 2` the words after the label are read as figures, words that are not amounts (and the numbers of a date) are skipped, and the second figure is taken. If the line has fewer figures the field is not read (reason "too few figures"). The number is exact: there is no "last".
- **`pair: "in_sentence"`: an amount inside a sentence.** For a statement that says `The total non-concessional contributions received in the year were` and, wrapped onto the next line, `a total of $6,000.00. Keep this for your records.`, use the words that start the sentence as the label and `"pair": "in_sentence"`. The search covers the rest of the label's line and the whole of the next line, takes the first amount, and drops one full stop, comma or semicolon after it. Nothing further away is looked at. The numbers of a date are never taken as amounts: `30/06/2026`, `2026-06-30` and a date written out (`1 July 2025`, `30 Jun 2026`) are skipped, so `The total received from 1 July 2025 to 30 June 2026 were $12,345.67.` reads `$12,345.67` with no `nth`. Any other bare number counts as an amount, so if one comes first, say which with `nth`. Money fields only.

For example, a row `Concessional contributions $6,000.00 -$900.00 $5,100.00` (gross, tax, net), where the form holds the tax positive:

```json
{"key": "contributions_tax", "type": "money", "labels": ["Concessional contributions"], "pair": "same_row", "nth": 2, "printed_negative": true}
```

## Two columns side by side: `band`
Some layouts print two columns of label and value pairs on the same lines, such as `Total lease payment $400.00` on the left and `Residual inc GST $12,000.00` on the right. A label must start its line, so the right-hand label is not found. Give the field a **`band`**: the strip of the page to read, as fractions of the page's width, `{"from": 0.5}` for the right half or `{"to": 0.5}` for the left. Both default to the page's edge (`from` 0, `to` 1), `from` must be below `to`, and each takes at most three decimal places.
- A word is in the band when its **left edge** is at or past `from` and before `to`. Put the boundary in the gap between the columns. A wide label can sit near the gap, so choose a boundary clear of every word's left edge on that row, not the middle of a value.
- Inside the band the rules are the same, as if the other column were not on the page: the label must start the band's part of the line, `same_row` reads to the band's edge, `next_line` and `in_sentence` use the next line that has a word in the band, and `nth` counts figures in the band only. The same label printed in both columns is read from whichever band you set; two matches in one band are **ambiguous**.
- To choose the boundary, read the page with `read_document_words`: each word has its `x0` and `x1`, and each page its `width`. Divide a left edge by the width. A layout that shifts a column past your boundary reports the label as **not found**; it never reads the wrong figure.
- A field with no `band` reads as it always has. A `band` goes on a field only, not on a table, a section or a column. Pasted text has no page positions, so a field with a `band` cannot be read from it (reason "no positions"). **Test profile** shows the band beside each field that sets one.

```json
{"key": "residual", "type": "money", "labels": ["Residual inc GST"], "pair": "same_row", "band": {"from": 0.5}}
```

## Sections
A **section** is an area of the page, from a start phrase to an end phrase, such as `Your investment options` to `Important information`. Give a field a `section` to search only inside it, which fixes an ambiguous label. A table uses a section, or its own `end` phrases, to say where it stops: a table with neither is refused.

## Tables
A table reads repeated rows, such as a fund's investment options. Its `key` is the form's row group. Each column has a `key`, a `type` (`text`, `money`, `decimal`, `percent` or `signed_percent`) and `header` wording: the words in the table's header line. Finance360 finds one header line, then reads each line beneath it as a row, matching each cell to its column by where it sits on the page.
- A line is a row only when a figure sits in one of its figure columns (a column that is not `text` and is not skipped). A sub-heading, a wrapped name, a note that wraps under the table or a footer has no figure there: it is counted and never read, even if one of its words lands over a figure column.
- **Skip a column the form does not take.** A column's words belong to the nearest header on either side, so a trailing column you do not list (say `Future strategy %`) would fall into the last listed column and read as "not an amount". List it with `"skip": true` and its header: `{"key": "future_strategy", "skip": true, "header": ["Future strategy %"]}`. A skipped column takes only a `key` and `header` (no `type` or `map`), its `key` need not be one of the form's columns, and its header must be found on the header line like any other. Its words are then dropped. It can sit anywhere in the order. A table needs at least one column that is not skipped.
- **`percent` and `signed_percent`.** A `percent` cell reads `62.5` or `62.5%` (at most four decimal places, up to 100%) and refuses a negative. A `signed_percent` cell reads the same and also takes a leading minus, such as `-3.25%`, for a figure that can be a loss (a published return on the Super statement form's `options` table). It is above -100% and at most 100%, and more than four decimal places is refused, never rounded. Bracketed negatives are not read.
- Set `required` on a table the form needs. A required table that is not found fails the profile.
- A cell that does not read is shown with a reason. Nothing is rounded or filled in.
- Pasted text has no page positions, so a table cannot be read from it.

### `map`: wording to a fixed list
A `text` column whose form column has a fixed list of values (for example, the asset classes an investment is split across) takes a `map`: each printed wording and the list key it stands for, such as `{"text": "Australian shares", "to": "australian_shares"}`. The whole cell must match, exactly. Several wordings may map to one key. A row whose wording is not mapped is shown as unmapped and left for you to fill; it is never put under "other" for you. Mapping is available for the forms that have such a list, which includes the Exposure profile form: its form is `reference.exposure_profile`, with one table for each Dimension (`asset_class`, `region`, `sector`, `exposure_currency`), each with a `label` column that takes a `map` and a `weight` column of type `percent`, and one field, `as_at`, of type `date`. Each Dimension's weights are checked against 100% within a point, and a profile cannot loosen that.

## The lease form as a target
A lessor's schedule or quote is read by the form `projection.lease`, which both the novated lease form and the Lease quote form fill from, so one profile serves both and you choose which form to fill. Its fields are `frequency` (`text`), `payment`, `pre_tax_portion`, `post_tax_portion`, `running_costs`, `residual` and `taxable_value` (all `money`), and `start_on` and `end_on` (`date`, printed as `25/11/2024`, `2024-11-25` or `25 Nov 2024`). It has no tables and no period. A schedule and a quote from one lessor usually print the same figures under slightly different words, so list each wording in `labels`, such as `Lease start date` and `Proposed start date`. Mark `payment`, `pre_tax_portion`, `post_tax_portion` and `residual` as `required`, as the form needs them.
- **The pay period is read as printed.** `frequency` comes through as the lessor's word. The form maps it onto weekly, fortnightly or monthly itself: `weekly`, `fortnightly` and `monthly`, and a few plain spellings (`every fortnight`, `every 2 weeks`, `per month`). The profile's `map` is for table columns, so it is not used here. A word that is not on that list, such as `bi-weekly` (which lessors use for both every week and every two weeks), is **not guessed**: the field is left for you to choose, with a note saying what the PDF printed.
- **A check across the figures is not part of the profile.** The two portions should add up to the payment, but the lease card warns about that once the form is saved, as it does for typed figures, so the profile need not.
- **Nothing is saved by reading.** The figures fill the form for you to check and edit, each with its page. The PDF is filed in the Library and linked to the lease or quote only when you save the form.

## Where a profile goes wrong
- **Labels and section phrases must start their line.** A phrase that sits mid-line is not found, and the field is reported as not found.
- **A section with no end phrase runs to the end of the document.** If the end phrase never starts a line, the section swallows the rest, and a label that also appears further down is then found twice and reported as **ambiguous**. When many fields turn ambiguous at once, check the section's end phrase first.

## Checks
A **sum** says that one figure equals others: `{"total": "closing", "plus": ["opening", "contributions_in"], "minus": ["withdrawals"]}`. It catches a figure read from the wrong place. A table's rows are also checked against the form's own total, and a profile cannot loosen that. A difference is shown on its own line and does not stop the profile reading.

## A payslip and the Salary form
A payslip profile fills the **Salary** form on [Income streams](/income-streams): its target is `projection.salary`, it has no table and no period, and its fields are one pay period's figures.
- `frequency` (`text`): the word the payslip prints for how often it is paid. The form maps `Weekly`, `Fortnightly` and `Monthly` (and a few plain spellings of them, such as `Every two weeks`). A word it does not know is not guessed: the form says so and you choose the frequency yourself. Mark it `required`.
- `gross_pay` (`money`): the pay for the period **before packaging**, because the Salary's gross pay is before packaging. The form multiplies it by the periods in a year (52, 26 or 12) to fill **Gross pay a year**. Mark it `required`.
- `pre_tax_packaging` and `post_tax_lease` (`money`): the packaging that comes off before tax and the lease deduction that comes out of net pay. They fill nothing; the form compares them with the Salary's lease, one pay period against one pay period, and shows each as **Matches** or **Differs** with both figures. They are never written to the lease. Use `absent_means_zero` if a payslip omits the line when it is nil.
- `taxable_pay` (`money`, optional): the pay after packaging. With it a `sum` can state that `gross_pay` equals `taxable_pay` plus `pre_tax_packaging`: if a payslip's "gross" is already after packaging the sum disagrees, and the form asks you to tick that you have checked it before you save.
- `ytd_gross` and `ytd_tax_withheld` (`money`, optional): the year-to-date figures. They are shown for information behind **Show figures** and are never saved. A payslip is one pay period, so it never becomes a Tax record and never stands in for the yearly income statement. The year-to-date lines usually repeat the labels of the pay lines, so give them a `section` (and the pay lines another).

A payslip prints the employee's name and number: none of that goes in a profile, only the labels around the figures.

## What never goes in a profile
A profile is stored and shown to anyone who can open Settings, and it is sent to the AI client you use to write it.
- **No personal details:** no name, address, employer, account holder, e-mail address or member name.
- **No digit run of six or more**, in a label, a claim phrase, a section or a `map` text. That would be an account, member or reference number. A profile that holds one is refused, and so is one split into pieces by single spaces, dashes or slashes (`123/456/789`) or one that holds nine digits split by spaces or dashes. A date such as `31/12/2025` is fine.
- **It must find something.** A draft that finds no figure and reads no table row on its test document is not saved or activated, however its fields are marked.
- **No figures from the document.** A profile holds wording that is the same on every statement of that layout, never a balance or a date.

## Test, then propose
1. Add the document to the [Library](/library).
2. In Settings, Document profiles, **Paste a profile**, paste the JSON and pick the document. The result shows each figure found and where, anything not found, and whether the sums agree. It also runs the form's own checks (for a Super statement, that the outflow breakdown adds up to withdrawals), so a profile that would leave the form showing a warning shows it here first.
3. When it reads, **Save as proposed profile**. Review it, then **Activate profile**. Only you, signed in, can activate.

From Claude Code the same steps are the `test_profile` and `propose_profile` tools: `propose_profile` tests the profile again on the real document, saves it only if it reads, and never activates it. After three failed tries, stop and fix the labels by hand rather than weakening a `required` field.

## What it costs
Writing a profile with an AI client uses that client's own plan allowance, in the account you signed in with. Finance360 makes no AI call and adds no cost. A long back and forth uses more of your allowance, so read only the pages the profile needs. Writing the JSON by hand with this page and pasting it costs nothing.
