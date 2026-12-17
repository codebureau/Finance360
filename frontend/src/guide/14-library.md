# Library

The Library is where Finance360 keeps your documents: statements, receipts and notices, as PDF, PNG, JPEG, text or CSV files of up to 10 MB each. Open it from **Library** in the sidebar, at [Library](/library).

## Adding documents
Choose **Add documents** and pick one or several files. You can also add one from the record it supports (see below). The file is stored with your data and covered by Backups, and a PDF or text file has its words read so you can search for them. An image or a scan has no words to read.

Adding the same file twice never stores it twice. Finance360 tells you it was already in the Library, and uses the one it has.

## Finding a document
Search looks for words in a document's name and in its text. Filter by **Type**, and by **Linked to**: a kind of record, or **Unlinked** for documents not yet linked to anything. The filters and the page are in the address, so you can bookmark a view. The Unlinked filter is a good "to file" list.

## Links, in both directions
A document can support several records, and a record can have several documents.
- From a record (a [Tax record](/tax/records), an Account or a Super statement; see [Accounts and imports](/guide/accounts-and-imports)), the **Documents** section lists its documents. **Add** files a new one and links it; **Link existing** picks one already in the Library.
- A novated lease or a Lease quote is linked to the PDF it was read from when you save the form (see [What to provide, when](/guide/what-to-provide)). The Library shows the link by the lease's name and opens the Salary's page, where the lease card is; a quote keeps its link when you accept it.
- From the Library, choose a document to see the document itself (a PDF, image or text file, shown by your browser's own viewer) and **every record it is linked to**, with a link through to each.

**Unlink** removes only the link. The document stays in the Library, and linking it again brings it back.

## Removing things
- Removing a record never removes its documents. They stay in the Library, unlinked, because a document may be the only copy of a statement.
- **Delete** removes a document and its file for good. It is allowed only when nothing is linked to it, and it is recorded in the [Audit trail](/audit). Restore from a Backup if you delete one by mistake.

## Document profiles
A Document profile describes one layout of a statement: the phrases that identify it, the labels to look for, and the sums that must agree. Finance360 reads a document with a profile by exact wording, never by guessing, so the same document always reads the same way. The income statement form uses one to fill itself from the ATO PDF.

Open them from **Document profiles** in [Settings](/settings), or go straight to [Document profiles](/settings/document-profiles). The list shows every profile with the form it fills, how many fields and checks it has, where it came from and its status:
- **Shipped** profiles come with Finance360. You can read them but not change them; they change in a release.
- **Proposed** profiles are saved in your instance but switched off. A proposed profile reads nothing until you activate it.
- **Active** profiles are saved and on. An active profile with the same key as a shipped one replaces it; one with a different key is added.
- **Retired** profiles are off for good. To change a profile, save a new version.
- **Failed to load** marks an active profile that could not be switched on when Finance360 started (for example, its form no longer exists). It reads nothing, nothing else is affected, and the reason is shown. Retire it and paste a corrected version.

**Paste a profile** takes the profile as JSON and a document from the Library to try it on. The document is shown beside the result: what the profile found and where, what it did not find, and whether the sums agree. Testing stores nothing. If the profile reads the document, **Save as proposed profile** keeps the profile and a note of what it found (never a figure from the document). A profile cannot contain a run of six or more digits, so an account number or a name cannot be saved inside one.

To write a profile by hand or with any client, see [Writing a Document profile](/guide/writing-a-profile). Claude Code users can also use the repository's `author-document-profile` skill, which follows the same rules.

Open a proposed profile to review it: the profile is run over its test document again, live, beside the document. **Activate profile** works only if it still reads that document, and only from your signed-in session. If another profile also claims the same document, you are told; the first by key reads it. **Retire profile** (in the menu) switches an active profile off at once, and the shipped profile with the same key, if there is one, reads again.

### Tables: one row per line
Some statements list repeated rows, such as a super fund's Investment options with their units, unit price and value. A profile can describe a **table**: the words in its header line, which form's rows it fills, and the line that ends it (or the section it sits in). Finance360 finds the one header line, then reads each line beneath it as a row, matching every cell to its column by where it sits on the page.

How a table shows when you test or review a profile:
- A headline comes first, such as "Investment options: 4 rows read". **Show rows** opens the rows, each cell as the document prints it and as it was read, with its page.
- A line under the header with no figure in it (a sub-heading, a wrapped name or a footer) is not a row. It is counted ("1 other line skipped") and never read.
- A cell that does not read (not a number, empty, or with more decimal places than the form takes) is shown as printed with the reason. Nothing is rounded, completed from the cell beside it or guessed, and the cells that did read are kept.
- The form decides what its rows must add up to, and a profile cannot loosen it. For Investment options the values must add up to the closing balance, a cent allowed on each line. A difference is shown on its own line ("Difference 0.05, allowed 0.04"); it is never added to a row or taken out of one, and it does not stop the profile reading.
- A table is read from its header's page only. If it continues on the next page, that is reported and its check is not run.
- Pasted text has no page positions, so a table is reported as not found for that reason. The rest of the profile is still read.

A profile can also say that a sum has a part taken away, such as a closing balance that is the opening balance plus contributions and returns, less withdrawals. A profile for a Super statement fills the form: see [Accounts and imports](/guide/accounts-and-imports). The Investment option rows become the form's option rows, and the PDF it was read from is filed here, linked to the statement, when you save.

A profile for a fund factsheet fills an Instrument's exposure profile in the same way: a table for each Dimension (asset class, region and so on), each row's wording **mapped** to one of the Exposure labels by the profile. The PDF is filed here, linked to the saved profile, when you save. A profile must find at least one figure or one table row on its test document to be saved or activated: one that finds nothing proves nothing.

## Access tokens: letting an MCP client read how documents are read
An **Access token** lets an MCP client on your own machine, such as Claude Code, connect to Finance360 and read how documents are read: the forms a profile can fill (with their fields and rows), the format a profile must follow, and the profiles you already have. It can also list your Library documents, read one document's words (masked) or a CSV file's rows (masked, and a column of free text such as a Description shown only as its length), try a draft profile on a document, and **propose** a profile, a [Document profile](/settings/document-profiles) for a PDF or an [Import profile](/guide/import-profiles) for a CSV. It is for writing a new profile in a conversation. The one thing it can write is a Proposed profile that is switched off, and nothing is switched on without you: it cannot activate, change or retire a profile, it cannot see your accounts or figures, and it works only on the MCP connection, never on the rest of Finance360.

Open them from **Access tokens** in [Settings](/settings), or go straight to [Access tokens](/settings/access-tokens).
- **Create Access token** asks what it is for (such as the machine) and how long it lasts: 90 days unless you choose otherwise, and a year at most. The token is shown **once**, when you create it. Finance360 keeps only a fingerprint, so a lost token cannot be shown again; revoke it and create another. Put it in an environment variable on the machine that uses it, never in a file you commit. The steps for a Windows machine, including trusting Finance360's certificate, are in `docs/mcp-setup.md`.
- The list shows each token's label, its start (to tell tokens apart), when it expires, when it was last used and whether it is **Active**, **Expired** or **Revoked**.
- **Revoke Access token** (in the row's menu) switches a token off at once: its next call is refused, and it cannot be switched on again. An expired token stops working by itself. With no active token, nothing can connect.
- Creating a token, revoking one and every tool call are recorded in the [Audit trail](/audit) under Sign-ins: which token, which tool and how many results, never any content. A token can only be made or revoked while you are signed in. Resetting a lost password on the host (`python -m finance360.auth reset`) revokes every Access token as well as signing out every session; the reset tells you how many, and the Audit trail has one entry for each.

Four more tools work on a Library document:
- **List documents** shows each document's id, file name, type, size, date added, whether its text could be read, and the profile that recognises it. It shows no text and no record links.
- **Read a document's words** returns one document's words with their positions, at most five pages at a time, and only where the document has text. It refuses more than five pages, a document with no text, and a document that is not in the Library.
- **Test a profile** tries a draft profile on a document and shows what it would read: each figure found or not, each check, and the rows of a table (counts, pages and numbers only, never the wording of a text cell), and any other profile that also recognises the document. It reads the real document inside Finance360, stores nothing, and refuses a profile that is not valid.
- **Propose a profile** sends a draft profile and a document. Finance360 checks it against the form and **tests it again on the real document itself**, whatever the client's own test said. It saves the profile only if it reads the document: everything required found, though a check may disagree. Refused, it says which key failed and saves nothing. A saved one is a **Proposed** profile, shown in the list as proposed over MCP, with a note of what it found (never a figure from the document) and which Access token proposed it. A key and version that are already saved are refused: raise the version. It is switched off until you review it beside the document and **Activate profile**; only your signed-in session can, never a token.

**Reading a document's words through your MCP client sends them to that client's AI provider** (for example Anthropic for Claude Code), under your own account, and Finance360 cannot see what the client does with them. Before they leave, Finance360 hides every run of six or more digits that is not money (account, member and reference numbers, an ABN, a TFN) with `#`, and the names it holds (your Household, Members, Accounts and institutions) and e-mail addresses with `*`. Digits split by single spaces, dashes or slashes (such as `123/456/789`) count as one run. Money, dates (such as 31/12/2025) and financial years are kept, because the profile needs them. It cannot catch a name it does not hold, such as an employer or an address, so read only the pages you need. The Audit trail records which document and pages were read and when, never the words.

## If a file goes missing or changes
Finance360 checks that each stored file is still there and unchanged. If one is not, the Library and Tax records screens warn you and the file is not served. Add the same file again, or restore it from a Backup. A changed file is never overwritten.

## Coming later
- Starting a new record from a document in the Library.
