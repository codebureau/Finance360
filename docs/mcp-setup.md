# Connecting an MCP client (Windows)

An **Access token** lets an MCP client on your own machine, such as Claude Code, read how documents
are read: the forms a Document profile can fill, the profile format and the profiles you have
(ADR-0027). It cannot change anything, and it works only on `/mcp`, never on the rest of the app.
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
curl.exe --ssl-no-revoke -s -o NUL -w "%{http_code}`n" -X POST https://<host>:<port>/mcp `
  -H "Authorization: Bearer $env:FINANCE360_MCP_TOKEN" `
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" `
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

`200` means the token and the route work. `401` means the token is wrong, expired or revoked (the
reply never says which). `421` means `<host>` is not on the instance's allowed hosts.

## 5. Add the server to Claude Code

Add it at **user** scope, so no file in a project ever carries your host:

```powershell
claude mcp add --transport http --scope user finance360 https://<host>:<port>/mcp `
  --header 'Authorization: Bearer ${FINANCE360_MCP_TOKEN}'
```

The single quotes matter: PowerShell must not expand `${...}` itself, or the token would be written
into Claude Code's config. Claude Code fills the placeholder in from its environment when it starts.
Run `claude mcp get finance360` and confirm it shows the placeholder, not a token. If a version of
Claude Code does not substitute it, step 4 still tells you the token works; do not paste the token
into a file that is under version control, and revoke it if you did.

The tools are `list_fill_targets`, `get_profile_schema` and `list_profiles`. All three only read.

**Do not add a `.mcp.json` to the Finance360 repository.** It would carry the host and make every
agent in the repository try to connect.

## 6. When you are finished with a token

Revoke it under **Settings > Access tokens** (the row's menu). Its next call is refused. A token also
stops by itself when it expires. With no active token nothing can connect. Resetting a lost password on the host
(`python -m finance360.auth reset`) also revokes every Access token, so create new ones afterwards.

Each tool call is recorded in the Audit trail under Sign-ins (which token, which tool, how many
results), never any content.

## Later tools and your documents' words

Today's tools read how documents are read, not your documents. Tools that read a Library document's
words are planned. When they arrive, reading a document through your MCP client sends its words to
that client's AI provider (Anthropic, for Claude Code), under your own account. Finance360 masks
account and member numbers first but cannot catch every name or address, and it cannot see what the
client does with the words next.
