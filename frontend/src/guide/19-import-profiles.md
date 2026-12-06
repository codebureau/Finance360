# Import profiles: getting an export read

An **Import profile** is a small JSON file that tells Finance360 how to read one layout of a CSV export, such as a super fund's list of contributions and movements. It is the counterpart of a [Document profile](/guide/library), which reads a PDF. With a profile, a new layout needs no code and no release.

## What it does today
- Finance360 ships two **synthetic example profiles** (`example_super_transactions` and `example_super_activity`). They describe two invented layouts, and the sample household's `imports/` folder holds a file in each. Import either file on [Imports](/imports) for a super fund and see it staged, compared and committed.
- A file is recognised by its **header row**: the profile lists header wording, and the file must have all of it on its first non-blank row. Column order does not matter, and extra columns are ignored.
- On the first Import the claiming profile is saved on the Import source as `{"profile": "<key>"}`. Later Imports use the **active version** of that profile at the time, and each Import records the profile and version it was read with. A committed Import is never re-read: to read a file with a corrected profile, discard the staged Import and add the file again.
- **Your own profile wins over a shipped example.** If a profile you saved and switched on recognises a file that a shipped example also recognises (the same headers), yours reads it; two of your own profiles, or two shipped ones, recognising one file is still refused.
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

## Getting a new export read
You do not write the profile yourself, and no release is needed. An AI client of your choice (Claude Code, say) writes it over MCP, and you switch it on:

1. **Add the export to the [Library](/library)** (a CSV file). Finance360 files it there as it does any document.
2. **Ask your client to author an Import profile for it.** In Claude Code, the `author-import-profile` skill does the steps. It reads a few **masked rows** of the file (`read_file_rows`, at most 30 a call), drafts a profile, **tests** it on the real file (`test_import_profile`) and **proposes** it (`propose_import_profile`). `docs/mcp-setup.md` sets up the connection and the Access token it needs; see [Library](/guide/library) for what a token can and cannot do.
3. **Review and activate it under [Settings, Import profiles](/settings/import-profiles).** A proposed profile is saved **switched off**. Its page reads the file again with it, live, beside the file it was tested on: a plain sentence says what it reads (how many rows, as what, covering which dates, how many skipped), the figures per kind are one click away under **Show figures**, and the JSON and the column mapping are behind their own buttons. **Activate profile** is available only while it still reads that file cleanly. Only you, signed in, can activate or retire a profile: an Access token cannot, and nothing a client does goes live.
4. **Import the file** on [Imports](/imports) as before. A profile you activate with the key of a shipped one **replaces** it while it is active; retire it and the shipped one reads again. A profile that fails to load after an update is shown as **Failed to load**, never used, and the others carry on.

**What goes to your AI client.** Reading rows sends them to your client's AI provider, under your own account, and Finance360 cannot see what happens next. Before they leave, names Finance360 holds, e-mail addresses and runs of six or more digits are hidden. A date or an amount is shown, but a column of bare numbers six or more digits long, such as a member number, is hidden. Any other column is shown only if it has **12 or fewer different values, each 40 characters or fewer**: a Type column is, a Description column is not, so it appears as `<text, n chars>` and the employer and payee names in it never leave. Testing a profile returns counts, kinds and exact amounts, never a cell from the file; the one wording it can show is a Type the profile has not mapped, under the same rule, because it cannot be mapped unseen. A name Finance360 does not hold that sits in a column with few short values is **not** masked.

**What is checked before a profile can be saved or activated.** The file's header must be found; no row may fail (a bad date, a bad amount, too many decimal places, a wrong sign); every Type must be mapped or skipped; and at least one row must be read and one have a date. Skipped rows, rows in no date order, a file covering under a month and another profile also recognising the file are shown as warnings but do not stop it. A profile that holds a run of six or more digits in any wording is refused.

Not built yet: Finance360 itself proposing a mapping with AI, and a screen for mapping columns by hand. Until a profile is active, a layout Finance360 does not recognise is refused with a message, and nothing is imported.

## Where it fits
- [Accounts and imports](/guide/accounts-and-imports) covers the Imports screen, Coverage and replacing an earlier export.
- The year-to-date contributions a super export holds are what the [Division 293](/guide/division-293) estimate reads, once the Import is committed: after a Super statement that states them for the year, and before your Income statements. The estimate names the Import and its Coverage, and says it is the year to date, not a full year.
