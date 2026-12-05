# Import profiles: getting an export read

An **Import profile** is a small JSON file that tells Finance360 how to read one layout of a CSV export, such as a super fund's list of contributions and movements. It is the counterpart of a [Document profile](/guide/library), which reads a PDF. With a profile, a new layout needs no code and no release.

## What it does today
- Finance360 ships two **synthetic example profiles** (`example_super_transactions` and `example_super_activity`). They describe two invented layouts, and the sample household's `imports/` folder holds a file in each. Import either file on [Imports](/imports) for a super fund and see it staged, compared and committed.
- A file is recognised by its **header row**: the profile lists header wording, and the file must have all of it on its first non-blank row. Column order does not matter, and extra columns are ignored.
- On the first Import the claiming profile is saved on the Import source as `{"profile": "<key>"}`. Later Imports use the **active version** of that profile at the time, and each Import records the profile and version it was read with. A committed Import is never re-read: to read a file with a corrected profile, discard the staged Import and add the file again.
- An Import is staged, compared with what you already hold and committed like any other (see [Accounts and imports](/guide/accounts-and-imports)). Its Coverage is the earliest to the latest date of **every dated row in the file**, including rows the profile skips, so a later export replaces the rows it covers and no others.

## What the first Import target holds
The first **Import target** is **Super transactions**, for a super fund Account. Each row becomes a cash Transaction of one of these kinds, with the sign it must have:

| Kind | Sign |
|---|---|
| Concessional contribution | in (positive) |
| Non-concessional contribution | in (positive) |
| Division 293 release | out (negative) |
| Roll in | in (positive) |
| Roll out | out (negative) |
| Fee | out (negative) |

- **It is contributions and movements, not a balance.** A super Account's balance still comes from its statement; these Transactions never change it. The staged page says so.
- **A wrong sign is an error, never flipped.** A contribution printed as a negative amount stops the file with the row number and the reason.
- **Description is never kept.** An employer or payee name is not something Finance360 holds, so the profile may only skip that column.
- **A changed layout follows on.** The first file you import for an Account ties that Account to the profile that read it. If your fund later changes its export and exactly one other profile for the same kind of file reads the new layout, Finance360 reads it with that profile, switches the Account to it, and says so on the staged page.
- **Marker rows change no figure.** A zero-amount row (such as a roll-out beside a Division 293 payment) and a row of a Type the profile ignores (the examples ignore `Rebalance`) are skipped: they store nothing, and the staged page counts them as skipped.
- **Nothing is guessed.** A Type the profile does not map is listed as a type to map and blocks commit until the profile names it. A date in a format the profile does not list, an amount with more decimal places than the currency or too large to hold, or a row with a figure in both of the debit and credit columns stops the file, with the row number and the reason but never the cell's text.

## The parts of a profile
Everything below uses invented wording.

```json
{
  "key": "example_super_transactions", "version": 1,
  "title": "Example super transactions export",
  "target": "super_transactions",
  "recognise": {"header": ["Date", "Description", "Type", "Amount"]},
  "currency": "AUD",
  "columns": {
    "date": {"header": "Date", "formats": ["YYYY-MM-DD"]},
    "type": {"header": "Type"},
    "amount": {"signed": {"header": "Amount"}},
    "description": {"header": "Description", "skip": true}
  },
  "types": {"Employer contribution": "concessional_contribution", "Fee": "fee"},
  "skip": {"blank": true, "undated": true, "zero_amount": true, "types": ["Rebalance"]}
}
```
- **`recognise.header`**: header wording matched exactly after trimming and ignoring case. It must list every header the profile reads, so a recognised file can always be read.
- **`columns`** find each field by its **header text**, never by position. `date.formats` is one or more of `YYYY-MM-DD`, `DD/MM/YYYY`, `D MMM YYYY`, `DD-MMM-YYYY`, `DD/MM/YY`, tried in order. Dates are always day first: a month-first date is not read.
- **`amount`** is `signed` (one column) or `debit_credit` (a `debit` and a `credit` column, exactly one holding a figure on each row). `symbol` (`$` or `A$`) is removed; thousands commas are accepted; brackets mean negative. `negate: true` flips the printed sign of a signed column. The result is the signed cash effect on the Account. More decimal places than the currency has is an error, never rounded.
- **`types`** maps the file's Type wording (exact, ignoring case and surrounding spaces) to one of the target's kinds. **`skip`** says which rows to ignore and count: blank rows, rows with no date, zero-amount rows, and rows of the Types you list.
- **A profile holds no values.** A run of six or more digits in any header or Type wording is refused, so a number that identifies you cannot be saved inside a profile.

## How an export gets read
Today a profile is a file in the application (`backend/finance360/plugins/importers/column_file/profiles/`), checked when the app starts. Writing and switching on a profile from the app is **coming later**: the plan is the same as for Document profiles. An AI client of your choice (over MCP) reads a few masked rows of your export, drafts and tests a profile and proposes it, and you review and switch it on in Settings. Nothing goes live from a conversation. Until then, a layout Finance360 does not recognise is refused with a message, and nothing is imported.

## Where it fits
- [Accounts and imports](/guide/accounts-and-imports) covers the Imports screen, Coverage and replacing an earlier export.
- The year-to-date contributions a super export holds are what a later change will use for the [Division 293](/guide/division-293) estimate; that change is **coming later**, and today the estimate still reads the Super statement and your Income statements.
