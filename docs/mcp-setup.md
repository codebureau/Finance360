# Connecting an MCP client (Windows)

An **Access token** lets an MCP client on your own machine, such as Claude Code, read how documents
are read (the forms a Document profile can fill, the profile format and the profiles you have), list
your Library documents, **read one document's words, masked**, try a draft profile on a document and
**propose** a profile (ADR-0027). The only thing it can write is a Proposed profile that is switched
off: nothing is activated without you, signed in. It works only on `/mcp`, never on the rest of the
app.
Reading a document sends its words to your MCP client's AI provider: see "Your documents' words"
below.
This page sets one up on a Windows machine. Nothing here is committed: no `.mcp.json`, no host name,
no token.

Placeholders used below: `<host>` is a name or IP on the instance's allowed hosts, and `<port>` is
its HTTPS port (`FINANCE360_HTTPS_PORT`, see [`deploy.md`](deploy.md)).

## 1. Trust the instance's certificate

The instance serves HTTPS with a certificate from its own local authority (ADR-0012). Your browser
already trusts it if you followed "Trust the certificate on each device" in [`deploy.md`](deploy.md);
on Windows that is installing `finance360-root.crt` into *Local Machine > Trusted Root Certification
Authorities*. A command-line client needs the same, and Node-based tools (Claude Code among them)
read their own list.

Check each route before configuring MCP. They are separate trust paths, so one working does not mean
the others do.

- **Windows' store (what `curl` and PowerShell use).** Windows' own TLS library also tries to check
  the certificate's revocation list, which a private authority does not publish, so `curl` needs
  `--ssl-no-revoke`:

  ```powershell
  curl.exe --ssl-no-revoke https://<host>:<port>/health
  ```

  Expect a JSON reply with `"status":"healthy"`. "Certificate verify failed" or "unable to get local issuer"
  means the root is not in Windows' store yet.

- **Node (Claude Code and most MCP tooling).** Node ignores Windows' store. Point it at the root file
  for your user, then open a **new** terminal:

  ```powershell
  [Environment]::SetEnvironmentVariable("NODE_EXTRA_CA_CERTS", "C:\path\to\finance360-root.crt", "User")
  ```

  Then fetch `/health` the way the client will:

  ```powershell
  node -e "fetch('https://<host>:<port>/health').then(r => r.text()).then(console.log)"
  ```

  A `fetch failed` with a `SELF_SIGNED_CERT_IN_CHAIN` or `UNABLE_TO_VERIFY_LEAF_SIGNATURE` cause means
  `NODE_EXTRA_CA_CERTS` is unset in that terminal or points at the wrong file.

Do not turn certificate checking off (`NODE_TLS_REJECT_UNAUTHORIZED=0`, `curl -k`): the token is a
bearer credential and the check is what keeps it from a stranger on the network.

## 2. Create a token

In Finance360 open **Settings > Access tokens**, then **Create Access token**. Give it a label (the machine)
and a lifetime (90 days by default, a year at most). The token is shown **once**: copy it into step 3
straight away. If you lose it, revoke it and create another.

## 3. Keep the token in an environment variable

Put the token in a user environment variable so it is in no file you could commit. The simplest way
that leaves nothing in your shell history is *Start > "Edit environment variables for your account" >
New*, with the name `FINANCE360_MCP_TOKEN`. In PowerShell 7.1 or later this does the same, with the
paste masked:

```powershell
[Environment]::SetEnvironmentVariable("FINANCE360_MCP_TOKEN", (Read-Host -MaskInput "Token"), "User")
```

Open a new terminal afterwards. A token starts `f360_`.

## 4. Check the token before configuring the client

```powershell
python scripts/mcp_check.py https://<host>:<port>/mcp
```

The script (Python 3.10 or later, nothing to install) reads `FINANCE360_MCP_TOKEN`, calls the route and
says what the reply means. It uses Windows' certificate store, so step 1's first check is the one that
matters, and it never prints the token. It exits 0 only on success.

- `200` means the token and the route work.
- `401` means the token is wrong, expired or revoked (the reply never says which).
- `421` means `<host>` is not on the instance's allowed hosts.
- A certificate error means the root certificate is not trusted yet (step 1).

## 5. Add the server to Claude Code

Add it at **user** scope, so no file in a project ever carries your host:

```powershell
claude mcp add --transport http --scope user finance360 https://<host>:<port>/mcp --header 'Authorization: Bearer ${FINANCE360_MCP_TOKEN}'
```

The single quotes matter: PowerShell must not expand `${...}` itself, or the token would be written
into Claude Code's config. Claude Code fills the placeholder in from its environment when it starts.
Run `claude mcp get finance360` and confirm it shows the placeholder, not a token. If a version of
Claude Code does not substitute it, step 4 still tells you the token works; do not paste the token
into a file that is under version control, and revoke it if you did.

The tools are `list_fill_targets`, `get_profile_schema`, `list_profiles`, `list_library_documents`,
`read_document_words`, `test_profile` and `propose_profile`. The first six only read. `propose_profile`
is the one write, and it adds a single inactive Proposed profile (see "Proposing a profile" below).
Nothing a tool does changes a record or a figure, or activates, edits or retires a profile. Each call
writes one Audit trail entry.

In Claude Code the repository's `author-document-profile` skill
(`.claude/skills/author-document-profile/SKILL.md`) drives the tools in order. Any other client, or
you by hand, can follow [the Guide's "Writing a Document profile"](../frontend/src/guide/18-writing-a-profile.md),
which is also in the app at `/guide/writing-a-profile`. Writing a profile with an AI client uses that
client's own plan allowance; Finance360 makes no AI call.

**Do not add a `.mcp.json` to the Finance360 repository.** It would carry the host and make every
agent in the repository try to connect.

## 6. When you are finished with a token

Revoke it under **Settings > Access tokens** (the row's menu). Its next call is refused. A token also
stops by itself when it expires. With no active token nothing can connect. Resetting a lost password on the host
(`python -m finance360.auth reset`) also revokes every Access token, so create new ones afterwards.

Each tool call is recorded in the Audit trail under Sign-ins (which token, which tool, the document
id and page numbers, how many words or results, and whether it worked), never any content.

## Your documents' words

Four tools work on a Library document:

- `list_library_documents` lists documents (id, file name, type, size, date added, whether its text
  could be read, and the key of the profile that recognises it). It returns no text and no record
  links. `name` keeps only documents whose file name contains it.
- `read_document_words` returns the words of **one** document, with their positions, **at most 5
  pages a call**, and only where the document has text. It refuses more than 5 pages, a document
  with no text and an id that is not in the Library.
- `test_profile` takes a draft profile (the JSON) and a document id and returns how the profile
  reads that document: the outcome, each figure found or not (page, the label that matched, the
  value), each check (the profile's sums, the row checks and the Fill target's own checks, the ones the form shows, such as a Super statement's outflow breakdown against withdrawals) and each table's rows (counts, pages and numeric cells only, never a text
  cell's wording), and any other profile that also claims the document. It reads the real document
  on the server, so masking never changes the result, and it stores nothing. A profile that is not
  valid is refused with what is wrong.
- `propose_profile`: see below.

**Reading a document through your MCP client sends its words to that client's AI provider
(Anthropic, for Claude Code), under your own account.** Finance360 cannot see what the client does
with them next. It masks the words first, and the Audit trail records which document and pages were
read:

- a run of six or more digits that is not money becomes `#`s of the same length (account, member and
  reference numbers, an ABN, a TFN, a BSB with its account number). Digits split by single spaces,
  dashes or slashes are one run (`123/456/789` becomes `###/###/###`); `.` and `,` are money and do
  not join digits into a run;
- names Finance360 holds (the Household, Members, Accounts, institutions and the identifiers on
  them) and e-mail addresses become `*`s of the same length;
- money (`$1,234.56`, `1,234`, `12.50`), dates (`2026-11-06`, and `31/12/2025`, `31/12/25` and
  `1/2/2026`, which are kept by their shape: a one or two digit day and month, then a two or four
  digit year) and financial years (`2026-27`) are kept, because the profile needs them.

Masking also hides a Member's name in a longer or shorter form (a held "Sam Citizen" hides "Samuel
Citizen": each part of 3 or more characters, and a longer given name when the rest of the name
follows it, so "Annual" is never hidden for a held "Ann"), an institution's name with or without
"Fund", "Super", "Superannuation", "Pty", "Ltd" or "Limited" (never those words alone, and a one-word
name like "Example" of "Example Super" only with one of them after it), and a digit run split across
a line break. `list_library_documents` masks file
names the same way (its `name` filter still matches the stored name, on the server).

Masking cannot catch a name Finance360 does not hold, such as an employer or an address. **A
contributions list repeats the employer's name on every line, and it is not masked**, so it reaches
the provider once for each line. Read only the pages the profile needs, and do not read a document
you would not send to that provider.

## Proposing a profile

`propose_profile` takes the draft profile (the JSON object) and a Library document id. Finance360:

1. checks the draft against its form (every field and table key, the types, the row groups and any
   `map`, including the Exposure profile form's: one table for each Dimension, each label mapped
   onto that Dimension's Exposure labels, `list_fill_targets` giving the vocabulary);
2. **tests it again on the real document itself**, as `test_profile` does. What the client's own
   test said does not count;
3. saves it only if that read is `ok`, or `warnings` with every required field and row group found
   **and at least one figure found or table row read** (a draft that reads nothing proves nothing).
   Anything else is refused with the reason (the outcome and the keys, never wording from the
   document), and nothing is stored;
4. stores a **Proposed profile**: switched off, `source` MCP, with which Access token proposed it
   and a test snapshot (each field's state and each check's result, **never a value or any text from
   the document**).

A key and version that are already saved are refused (raise `version`); a new version of a key that
is active or shipped is saved beside it as a Proposed profile and replaces nothing. The Audit trail
shows one `propose_profile` call, and the Audit trail shows the new profile as made by the agent, as
that token.

**Nothing is activated.** Open **Settings > Document profiles**, review the profile beside its
document (it is read again live) and **Activate profile**. Only your signed-in session can: a token
gets a 401 on the activate route, and no tool activates, edits or retires a profile. The per-token
rate limit applies to `propose_profile` as to every call.
