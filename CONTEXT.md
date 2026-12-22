# Finance360

Finance360 is a personal household wealth-planning platform: total financial position, look-through
analytics and retirement projection, in an Australian context.

This file is Finance360's **controlled vocabulary**: the canonical name and meaning for each concept
in the domain. It records names; it does not make decisions. Where a term's meaning was settled by
an ADR, the entry reflects that ADR, and `docs/adr/` remains the place the reasoning lives.

**Partial by design.** Terms are added as they are actually resolved, not invented up front. An
absent term means "not yet settled," not "has no name."

## Language

### People & ownership

**Household**:
The single top-level unit Finance360 models: the people whose combined financial position is being
planned. One deployment, one Household.
_Avoid_: Family, Tenant, Organisation, Portfolio

**Household fact**:
A stated fact about the Household that a rule needs and the app cannot derive, such as whether the
Members are a pension couple and whether the Household owns its home and which Property Account it is. Stored on the Household and
audited, with a visible default when not entered. It is not an Assumption: a Scenario cannot vary it,
and it does not change during a projection (ADR-0029).
_Avoid_: Setting, Profile, Assumption

**Household time zone**:
The Household's IANA time zone (default `Australia/Melbourne`). "Today" for date validation and
default as-at dates is the local date in this zone, never the server's UTC date.
_Avoid_: Locale, Server time

**Member**:
A person within the Household. Every Account and Income stream is owned by one Member or held
jointly. Member-level facts (age, preservation age, pension eligibility) drive projection.
_Avoid_: User, Person, Client, Owner (on its own)

> **Note:** a Member is not a login. One login exists for now; whether Members ever get their own
> logins is undecided.

### Access

**Login**:
The credential that lets someone into the app: a password and optional TOTP. One exists for now. It
is not a Member and not tied to one (ADR-0010).
_Avoid_: User, Account (an Account is a financial holding), Member (as a synonym)

**Role**:
What a Login may do: **owner** (read and write) or **viewer** (read-only, designed but not yet
built). The owner role is about access, not Ownership of Accounts (ADR-0010).
_Avoid_: Permission, Privilege

**Session**:
A signed-in browser's server-side record, started by a successful login and ended by logout or
expiry. A *trusted device* Session is the long-lived kind (ADR-0010).
_Avoid_: Token (a Session is looked up server-side, not self-contained; the other kind is an Access token)

**Access token**:
A bearer credential the owner creates in Settings for a tool on another machine (Claude Code over MCP). It
is shown once, stored hashed, scoped, expiring and revocable, and works on the MCP endpoint only; it can
never create tokens or activate a profile (ADR-0027). Not a Session and not a Login.
_Avoid_: API key, Password, Token (on its own)

### Classification

**Class**:
The top-level accounting nature of an item: **Asset** or **Liability**, and later possibly
**Income** or **Expense**. Follows chart-of-accounts usage.
_Avoid_: Type, Kind

**Category**:
A roll-up classification grouping Accounts of a similar financial nature, such as Investments,
Superannuation, Property, Cash or Loans. It is also the axis along which the product is explored in
depth. A classification, not a container.
_Avoid_: Area, Domain, Bucket, Asset class (see below)

**Account type**:
A kind of Account with shared behaviour and rules, such as an investment platform account, a super fund
account, an offset account or a home loan.
_Avoid_: Product, Template

**Behaviour**:
A code-implemented pattern of how an Account type's value and rules work: *simple balance*,
*holdings-based*, *amortising loan*, *offset-linked*, *super*. Account types reference one. Adding an
Account type is configuration; adding a Behaviour is code.
_Avoid_: Strategy, Handler, Plug-in (on its own)

**Tag**:
A free-form, user-defined label on an Account, usable as an extra roll-up dimension (e.g.
"emergency fund").
_Avoid_: Category (a Tag is ad hoc; a Category is the standard roll-up), Label

### Things held

**Account**:
One real instance of something with a balance that sits on the household balance sheet. It has its
own lifetime (opened and, possibly, closed), an owner (a Member or joint), a Category, an Account
type and a currency (AUD unless overridden).
_Avoid_: Asset (on its own), Item, Position

> **Note:** an Account is closed, never deleted. A closed Account counts in a Position only for
> dates when it was open (ADR-0009).

**Ownership**:
How an Account is held: **sole** (one Member at 100%) or **joint** (two or more Members with shares
summing to 100%, defaulting to an even split). Joint is a mode of the Account, not a Member.
_Avoid_: Split (an Ownership share is a stored fact; a split is what Position derives from it)

**Holding**:
A quantity of one instrument held within an Account, e.g. units of an ETF in an investment platform account.
_Also_: Position (within an Account)
_Avoid_: Investment, Asset, Lot

**Income stream**:
An entitlement to, or flow of, future payments that has no balance on the balance sheet but drives
projection. A sibling of Account, not a kind of it. It is **stored** (an amount the household states:
salary, later business income or a defined-benefit pension) or **calculated** (an entitlement derived
from the Rule pack, Member facts and the Position: the Age Pension, later a foreign State Pension),
and a calculated one is never a row. Each stored stream has a type, and each type has a tax-relevant
kind: employment, business, investment or government (ADR-0017).
_Avoid_: Account, Pension account, Benefit

**Obligation**:
A stated commitment that is not a loan, owned by a Member, with a kind from a code registry. Only the
novated lease is registered (ADR-0037). It is not an Account, and a Position shows it beside, never netted in.
_Avoid_: Liability, Debt, Loan

**Lease**:
An existing novated lease: an Obligation with a payment per pay period split into a pre-tax and a post-tax
portion, a residual, a term and a link to the Salary it is packaged from (ADR-0037). The vehicle belongs to
the lessor, so it is not an Account.
_Avoid_: Car loan, Vehicle account

**Lease quote**:
A Lease with status `quote`: hypothetical, excluded from every household figure until it is accepted. Only a
Tax what-if, a Scenario overlay or a Lease comparison may read it (ADR-0037, ADR-0038).
_Avoid_: Draft lease, Scenario

**Lease comparison**:
A live, read-only view on one Salary that works the Salary's pay for a financial year with No lease, the
current Lease (Keep current) and each Lease quote in turn, a quote replacing the current Lease, and sets the
results side by side. It is calculated on demand from the saved quotes and writes nothing (ADR-0038).
_Avoid_: Quote workspace (the screen's place, not the thing), Lease scenario, Lease what-if (a Tax what-if is a
different record), Lease calculator

**Cost over the term**:
In a Lease comparison, the take-home given up against No lease across a quote's term, plus its residual. A
stated comparison figure, not a cash flow and not a forecast of the household's wealth (ADR-0038).
_Avoid_: Total cost of ownership, Lease cost

**Packaging**:
Pay the Member directs to a benefit before or after tax. The **pre-tax portion** comes out of gross pay
before tax, so it lowers taxable salary; the **post-tax portion** comes out of net pay (ADR-0037).
_Avoid_: Deduction, Sacrifice (on its own)

**Employee contribution method**:
How reportable fringe benefits are predicted from a Lease: taxable value less the post-tax portion paid in
the FBT year, grossed up by the Rule pack's rate. The FBT year ending in a financial year is the one reported
for it (ADR-0037).
_Avoid_: Statutory formula, Operating cost method (deferred, not this)

### Valuation & import

**Valuation**:
A dated value of an Account, tagged with its source (manual, statement, derived or estimate) and its
provenance. An Account's history is its series of Valuations.
A Valuation is recorded as the figure shown on its source: a Liability Account's Valuation is the
amount owed, as a positive number. Its Class (via its Category) gives the sign in a Position.
A correction **supersedes** the earlier Valuation, which stays retrievable; Valuations are never
overwritten or deleted.
_Avoid_: Balance (on its own), Snapshot, Price

**Super statement**:
A super fund's annual statement for one Account and one financial year, recorded by the owner: the balance
roll, and optionally the outflow breakdown, contributions received and each Investment option's units,
price and value at 30 June. It records a Valuation at 30 June and is corrected by superseding (ADR-0025).
_Avoid_: Annual statement (on its own), Statement (a Valuation source or a PDF), Annual report

**Investment option**:
One option a super fund holds the Account's money in, with its units, unit price and value on a date, as
stated on a Super statement. The option mix is the set of them. For look-through, an option name is
mapped per Account to an Instrument, which holds its Exposure profile (ADR-0030).
_Avoid_: Fund (that is the provider), Portfolio, Holding (that is an Instrument in an Account)

**Own return**:
A super Account's return for one financial year by the simple method: investment returns divided by
(opening balance plus half the net money in and out), all from its Super statement. Shown with its four
inputs (ADR-0040).
_Avoid_: Actual return, Performance, Fund return (that is the fund's own headline figure)

**Published return**:
The fund's stated 1-year return for one Investment option and financial year, as printed on the Super
statement and kept on its option line. Not stated is not zero (ADR-0040).
_Avoid_: Option return (on its own), Benchmark

**Option-mix return**:
The reference return for an Account's year: each Investment option's Published return weighted by its
value at year end. Incomplete when any valued option has no Published return, never guessed (ADR-0040).
_Avoid_: Benchmark, Fund return, Expected return

**Plan return**:
The return the Projection assumes for a super Account's current mix, from the Likely Scenario's
asset-class Return Assumptions (or the Category return when the basis is Category). One figure per
Account, not per year (ADR-0040).
_Avoid_: Benchmark, Expected return, Forecast

**Import**:
One ingestion of a source document through an Importer. It is staged, diffed, then committed, and
may later be superseded.
_Avoid_: Upload, Sync, Load

**Coverage**:
The source × Account × date range an Import is authoritative for. A later overlapping Import from the
same source supersedes the earlier one within the overlap.
_Avoid_: Period, Range (on its own)

**Stream**:
One kind of record feed within a source for an Account, e.g. an investment platform's *trade* stream and
*cash* stream, each delivered as its own file. Coverage and supersession apply per Stream.
_Avoid_: Feed, File (a file delivers a Stream; it is not one)

**Importer**:
A deterministic plug-in that interprets one source format.
_Avoid_: Parser (an Importer may contain one), Connector

**Import source**:
The binding of an Importer to one Account, with the configuration that Importer needs (for example a
column mapping). Created at the first Import and reused. Coverage and supersession apply per Import
source and Stream.
_Avoid_: Feed, Connection, Connector, Integration

**Account identifier**:
A reference that names an Account outside Finance360: a BSB and account number, a member or policy
number, a provider's account id. Optional, sensitive, kept only in the instance database and shown
masked unless the owner reveals it. An Importer's file reference resolves to an Account through it.
_Avoid_: Account number (on its own), Credential

**Import profile**:
A saved description of one layout of a column file (CSV): how its header is recognised, which column
holds which field, the date formats, how the amount is printed, a closed mapping of its Type wording to the
target's kinds, and which rows to skip. Reading with it is deterministic and needs no code. It names one
Import target, may be shipped or saved in the instance once the owner activates it, and is proposed by
Claude Code over MCP or confirmed by the owner, never read by a model (ADR-0036, ADR-0027). The counterpart of a
Document profile for column files.
_Avoid_: Template, Mapping (on its own)

**Document profile**:
A saved description of one layout of a PDF or pasted-text document: the labels to look for, the
sections they sit in, how a value pairs with its label, the tables of repeated rows it reads, any
mapping of a row's wording to a closed vocabulary, and the sums that must agree. Reading with it
is deterministic. The counterpart of an Import profile for documents rather than column files; it may
be shipped in a release or saved in the instance once the owner activates it. Claude Code (over MCP) or an
optional in-app model may propose or repair one, never read a document itself (ADR-0024, ADR-0027).
_Avoid_: Template, Parser, Mapping (on its own)

**Column band**:
A vertical strip of a page, given on a Document profile field as a fraction of the page width, in which a
label is matched and its value read, so a label in the right-hand column of a two-column layout can be found.
The field sees only the words whose left edge falls in the band; without a band it sees the whole Line, as
always. Fields only, not tables (ADR-0039).
_Avoid_: Column (a table's column is found by its header), Zone, Region

**Proposed profile**:
A Document profile or an Import profile saved in the instance but not yet switched on: inactive, with the
result of its test against one Library document (a PDF, or a CSV for an Import profile). The owner reviews it
in Settings, beside that document, and activates or retires it. Nothing a conversation proposes is live until then (ADR-0027).
_Avoid_: Draft (a draft is the unsaved JSON being tried), Pending

**Reading**:
What a Document profile finds in one document: the figures it found with where on the page, the figures
it did not find, the rows of each table (each cell found or not), and the result of each check. Nothing is stored from a Reading until the owner
confirms; confirming a Tax record's form or an Import's diff is that step. A Reading is not a record.
_Avoid_: Extraction, Scan, Result

**Reading summary**:
What leads a form that a Reading has filled: a headline in plain words (how many figures and rows were read, and how many are left to type), what is left to type by name, and the exact figures one step behind it. It is on screen only; a Reading is never stored (ADR-0034).
_Avoid_: Import summary, Report

**Table**:
The construct in a Document profile that finds a header line in a document and reads one row per line
beneath it, each cell paired to its column by position, into one Row group of the Fill target. A row it
cannot read in full is reported and left to type, never guessed (ADR-0034). A column the form does not
take is marked `skip`: located and read past, never filled (ADR-0035).
_Avoid_: Grid, Repeating section

**Row group**:
The repeated rows a Fill target accepts, with typed columns and the check on their total: a Super
statement's Investment options, or one Exposure Dimension's weights. The target's domain owns the
tolerance (ADR-0034).
_Avoid_: List, Line items

**FX rate**:
A dated rate for one ordered currency pair, with source and provenance: units of the second currency
per one unit of the first. Corrections supersede, as for Valuations.
_Avoid_: Exchange rate, Conversion rate

**Audit trail**:
The append-only record of every change to household data: what changed, when, and from which source
(the owner, an Import, confirmed agent output).
_Avoid_: History (an Account's history is its Valuations), Log (the AI gateway keeps its own log)

### Instruments & look-through

**Instrument**:
Something that can be held in units and priced, e.g. an ASX-listed ETF. Holdings are quantities of
Instruments.
_Avoid_: Security, Product, Ticker (a ticker identifies an Instrument)

**Price**:
The end-of-day value of one unit of an Instrument on a date, in the Instrument's currency, with source
and provenance. Corrections supersede, as for Valuations.
_Avoid_: Quote, Rate (that is an FX rate), Valuation (that is of an Account)

**Provider**:
A plug-in that maps an outside source of reference data (Prices, FX rates) into canonical records,
for example `yfinance` for Prices and `rba` for FX rates. It returns candidates; only the reference
service writes them, recording the Provider as the source and its symbol or published figure as
provenance. A `manual` entry always wins a same-date tie. Not an Importer (that reads a file you
add), and not a financial institution.
_Avoid_: Feed, Connector, Integration, Source (on its own: a source names a Provider or `manual`)

**Fetch run**:
One attempt by a Provider to fetch a dataset (Prices or FX rates): when it ran, what started it
(the daily job, a start-up catch-up or Fetch now), its outcome and each Instrument's or currency's
result. A failed or partial run is shown, never hidden; it never blocks the app.
_Avoid_: Sync, Refresh, Job (the daily job is what schedules a Fetch run)

**Transaction**:
One dated record in an Account's trade or cash Stream (a buy, sell, distribution, fee, deposit and so
on). Holdings and an Account's cash balance are derived from current Transactions, never stored.
_Avoid_: Trade (that is one kind of Transaction), Entry, Movement

**Opening position**:
The Holdings and cash an Account already had before its first imported Transaction, recorded as
explicit dated Transactions of kind `opening_balance`. The Importer detects a missing one and
reports it; it never guesses one.
_Avoid_: Starting balance, Initial holdings

**Exposure profile**:
A dated breakdown of one Instrument across the Dimensions as exact percentage weights (parts per
million), each stated Dimension summing to 100% within a stated tolerance, with its source (`manual`, a Provider,
`ai` or `document`, the last two confirmed by the owner) and retrieval date. Corrections supersede. A fund-of-funds' profile
references other Instruments by weight, possibly beside direct weights, and is resolved recursively;
a super Investment option gets one through the Instrument it is mapped to (ADR-0030).
_Avoid_: Allocation (that is a target or a mix), Composition, Holdings list

**Dimension**:
One axis of look-through: asset class, region, sector or exposure currency. Dimensions and their
Exposure labels are seeded data, not code (ADR-0030).
_Avoid_: Axis, Facet, Category (that is a roll-up of Accounts)

**Exposure label**:
One entry in a Dimension's vocabulary, such as `fixed_income` in asset class. Every Dimension has an
`other` label for the residual a manager publishes. A weight names one label (ADR-0030).
_Avoid_: Tag, Bucket, Class (on its own)

**Asset class**:
The Dimension for the kind of underlying exposure (shares, fixed income, property, cash and so on).
It is **not** a synonym for Category: a Superannuation Account belongs to one Category but spans many
asset classes. Return Assumptions may be stated per asset class (ADR-0030).
_Avoid_: Category, Sector (that is another Dimension)

**Glide path**:
An Instrument's set of Exposure profiles by the owning Member's age, as a lifecycle option has: age
bands from a starting age, the last open-ended. An age below the first band uses it, and says so
(ADR-0030).
_Avoid_: Lifecycle profile, Age mix

**No profile**:
The look-through line for value whose Instrument has no Exposure profile on the date (or an unmapped
Investment option, or an underlying a fund-of-funds cannot resolve). Shown, never hidden (ADR-0030).
_Avoid_: Unknown, Missing

**Not classified**:
The look-through line, in one Dimension, for value that is profiled but has no weights in that
Dimension (a bond fund's sector; an Account's cash by region), plus a profile's shortfall from 100%
within tolerance (ADR-0030).
_Avoid_: Other (that is a published Exposure label), Unknown

**Unallocated**:
The look-through line for an Account's Position value less the value of its parts (Holdings and cash,
or Investment options). Negative when the parts exceed the Account value. Always shown, never absorbed
into the other lines, and flagged only when it is beyond tolerance (ADR-0030).
_Avoid_: Remainder (on its own), Balancing item, Unreconciled (that is Income reconciliation)

**Not analysed**:
An Account with no look-through (a cash or property Account, or a super Account with no Super
statement), listed with its value so roll-ups reconcile to the Position (ADR-0030).
_Avoid_: Excluded, Ignored

**Target allocation**:
The Household's intended mix by asset class, one set summing to 100%, compared with the actual mix as
a gap in percentage points and AUD. A Household-level record, not an Assumption: no Scenario varies it
(ADR-0030).
_Avoid_: Model portfolio, Benchmark, Allocation (on its own)

### Projection

**Scenario**:
A named set of Assumptions over a time horizon, projected forward. Best, Likely and Worst are
seeded Scenarios, not special cases.
_Also_: What-if (in a projection; the tax equivalent is a Tax what-if)
_Avoid_: Case, Model, Simulation (Monte Carlo is an engine, not a Scenario)

**Assumption**:
One projection input (a return rate, inflation, retirement age, spending level…), layered with
inheritance from Household default → Category → Account, and overridable per Scenario.
_Avoid_: Parameter, Setting

**Life event**:
A dated point on a Member's or the Household's timeline that changes cash flows or rules, such as
retirement, preservation age, Age Pension age, mortgage paid off, or a pension transfer. Rule-fixed
(from the Rule pack and date of birth) or chosen per Scenario (retirement). In M3 it is a date derived
when a projection is prepared, not a stored record; stored Life events wait for their first slice
(ADR-0017).
_Also_: Moment that matters (an investment platform's term)
_Avoid_: Milestone (reserved for delivery milestones), Trigger

**Spending phase**:
A level of annual household spending that starts at the projection start or a number of years after
the last Member retires, and runs until the next phase. A Scenario's phases replace the Household
default phases as a whole list (ADR-0017).
_Avoid_: Spending stage, Budget period

**Drawdown policy**:
The ordered rule set deciding which Accounts fund spending in a projection.
_Avoid_: Withdrawal strategy, Decumulation plan

**Projection input**:
The complete, resolved value a projection is computed from. It holds the starting balances by
Member and Category as at a date, with a return rate on each, plus inflation, cash flows, drawdown
order and horizon. It is versioned and serialisable, and has no float in it. Assumptions resolve
into it before the engine runs. A saved projection run snapshots it, together with the engine
version (ADR-0015).
_Avoid_: Parameters, Config, Snapshot (that is a Backup term), Scenario (a Scenario is what
resolves into one)

**Assessable assets**:
What the Age Pension means test counts: cash, Investments, and super and overseas pensions from their
owner's Age Pension age (all financial, so deemed), plus every Property and Vehicle Account except the
principal home (not financial, fixed per-year inputs rather than projected). Assessed on a year's
opening balances, never its closing ones (ADR-0029).
_Avoid_: Net worth, Assets (on its own)

**Line debit**:
A regular, non-discretionary amount taken from one Member's line in one projection year, with a reason
(Division 293, an insurance premium, a fund fee) and a label of what it is for. It is paid from the
line's balance and never below zero; any part it cannot pay is shown as unpaid (ADR-0028).
_Avoid_: Withdrawal (that is Drawdown meeting spending), Fee (one reason, not the thing), Deduction
(a tax term)

**Projection run**:
A saved projection: the resolved Projection input, its result, the engine version and the Rule pack
version, written once and never changed, so it can be reproduced and explained later (ADR-0016).
_Avoid_: Saved scenario, Snapshot (that is a Backup term), Simulation

### Tax

**Tax record**:
A dated entry in the tax register, owned by one Member (or, for a household fact, by none): an income
line, a deduction line, a depreciating asset, an income statement. It is evidence-bearing and kept across
years. Its financial year is derived from its dates, never stored (ADR-0019).
_Avoid_: Transaction (that is an Account's), Receipt, Entry

**Record type**:
A code-registered kind of Tax record that declares its input shape and a pure function from its records
and Rule pack values to contributions toward Return labels (`line`, `fact`, `income_statement`, later
depreciating asset). The tax calculation sees only Label totals, so a new Record type does not change it.
_Avoid_: Behaviour (that is for Account types), Plug-in (on its own)

**Return label**:
A registered item of the tax return (for example salary, or a deduction item) that a Record type
contributes to, with a value kind of money, days or flag. A `memo` label is on no return but feeds a view.
_Avoid_: Category (that is a roll-up classification), Field, Item

**Label total**:
A Member's total for one Return label in one financial year: the exact sum of Record contributions. It is
computed, never typed in and never stored, and it drills down to its records.
_Avoid_: Subtotal, Balance

**Work-use share**:
The part of a `line` Tax record's amount that counts toward its Return label, a rate held as an exact
count of parts per million (a cost used 40% for work counts 40% of its amount, rounded once per record).
_Avoid_: Apportionment, Percentage (on its own)

**Tax estimate**:
A saved, immutable calculation for the whole Household and one financial year. It holds its resolved
input (Label totals and the rules used), result and provenance, the engine version and the Rule pack
version, so it can be reproduced and explained later. Marked incomplete if a Return label with a figure
is not modelled (ADR-0019).
_Avoid_: Tax projection (a Projection run is the long-term kind), Tax return, Forecast

**Tax what-if**:
A named base plus structured overrides (set a Label total, exclude a label or record, add a hypothetical
record) for one financial year, calculated into Tax estimates and compared. Not a Scenario, which belongs
to the retirement projection. May be proposed by an AI as a hypothetical; it never writes records.
_Avoid_: Scenario, Tax scenario, Sandbox

**Lodged result**:
A Member's assessed outcome for a financial year, entered from a notice of assessment, against which a
Tax estimate is compared. A later notice supersedes the earlier, which stays retrievable.
_Avoid_: Actual, Tax return (the return is what is lodged, not what Finance360 keeps)

**Return worksheet**:
The screen that shows one Member's Tax estimate for a financial year beside their current Lodged result:
each difference, and every lodged line the engine cannot match.
_Avoid_: Reconciliation (that is Income reconciliation), Tax return

**Evidence**:
A Library document linked to a record to support it (a receipt or statement on a Tax record, a statement
on a Super statement). Evidence is a role of a Document link, not a separate store; the screen says
"Documents" (ADR-0026).
_Avoid_: Attachment, Receipt (a receipt is one kind of Evidence)

**Library**:
The area and the household's set of stored documents: PDFs, text and images, searchable, each showing
every record it is linked to. Documents can be gathered first and linked or filled in from afterwards.
_Avoid_: Document store, Vault, Files

**Library document**:
One stored file, content-addressed by its SHA-256 and kept once however many records link to it, with its
extracted text for search. Removing a record never removes it; only an explicit delete of an unlinked
document does. Covered by Backup.
_Avoid_: Attachment, Upload, File (on its own)

**Document link**:
The association of one Library document with one record (an Account, a Super statement, a Tax record, ...).
Records of any kind register to be linkable; a link follows a corrected record to its current version.
_Avoid_: Attachment, Reference

**Import target**:
What an Import profile can fill: canonical Transactions on one Stream, registered once with the closed kinds
a profile may map to, each kind's expected sign, the fields it needs, whether its Transactions may
derive a balance, and whether a Description is kept. The counterpart of a Fill target for column files; a new layout for an existing target needs
no code (ADR-0036).
_Avoid_: Template, Destination

**Fill target**:
A form that a Reading can fill (the income statement, the Super statement, an Instrument's Exposure profile), registered once with its
fillable fields and any Row groups. A Document profile names the target it feeds; a new layout for an existing target needs
no code (ADR-0026).
_Avoid_: Template, Destination

**Income reconciliation**:
A factual yearly view per Member and for the Household, at gross level, from income statement Records:
the total package (gross pay plus employer super) is 100%, split into tax withheld (which includes the
Medicare levy), super, pre-tax packaging, post-tax lease cost, other deductions and take-home. Any gap is shown as **Unreconciled**, never hidden. Reportable
fringe benefits sit beside it, not in it (ADR-0019).
_Avoid_: Budget, Payslip analysis

### Knowledge

**Knowledge**:
A durable annotation or fact about the household's finances that is not a figure, with provenance
(stated, agent-inferred or from a document). Agent-inferred Knowledge is tentative until confirmed.
_Avoid_: Note (on its own), Memory, Insight

### Currency

**Base currency**:
The reporting currency all figures roll up into: AUD.
_Avoid_: Home currency, Default currency

**Holding currency**:
The currency an Account or Holding is valued in natively.
_Avoid_: Currency (on its own, when exposure currency could be meant)

**Exposure currency**:
The currency the underlying assets are actually exposed to, derived from look-through analytics.
An AUD-listed global ETF has AUD holding currency but largely non-AUD exposure currency.
_Avoid_: Currency (on its own, when holding currency could be meant)

### Product structure

**Capability**:
A cross-cutting engine applying to every Category, at any roll-up level (Account, Category, Member,
Household). Initially: Import & reconcile, Valuation & reference data, Household (the identity
domain: Household and Members), Position, Look-through
analytics, Projection & scenarios, Goals & targets, AI assistance.
_Avoid_: Module, Feature, Service

**Position**:
The Household's assets and liabilities at a point in time, or over history, sliced along any
classification.
_Also_: Financial position, Balance sheet
_Avoid_: Net worth (that is one figure derived from a Position), Snapshot

**Rule pack**:
A pluggable, versioned jurisdiction package that Capabilities consult rather than hard-code: dated
parameters by financial year (ages, Age Pension rates and thresholds, later tax tables) and pure age
functions of date of birth. It holds data, not benefit or tax algorithms. Its version, which a
Projection run records, reads `<pack>/<last known financial year>/r<revision>`, for example
`au/2026-27/r1` (ADR-0018).
_Avoid_: Jurisdiction module, Tax engine
_Note_: a **financial year** runs 1 July to 30 June and is named by the year it ends in (FY 2026-27 is
2027). The ATO calls it the income year; Finance360 says financial year. A pack figure that is announced
but not yet law is marked **provisional**, and anything calculated with one is flagged (ADR-0019).

**Captured figure**:
A Rule pack figure a person read from the official page and confirmed in the running app, stored with its
quote, page, date and who captured it, and layered over the shipped pack. It is withdrawn or superseded,
never edited. A captured figure wins over a shipped one that differs, and the difference is flagged
(ADR-0022). Its version shows as `au/2026-27/r6+3:a3f9c1` (captures counted, then their digest).
_Avoid_: Override (that is a Scenario Assumption), Manual figure

**Carried figure**:
A captured figure written by "Start from <FY>": an earlier year's value proposed for a missing key and
accepted by the owner, provisional ("Same as <FY>, not checked against the page") until confirmed against
the page. Confirming supersedes it; nothing is carried at read time (ADR-0022).
_Avoid_: Default, Inherited figure, Rolled-over figure

**Backup**:
A restic snapshot of the database (SQLite online-backup copy), the documents folder and a manifest,
encrypted client-side with the Backup key before it leaves the host (ADR-0011). The plaintext,
local-only pre-migration copy is not a Backup.
_Avoid_: Snapshot (a Position term), Export (the full data export is plaintext and separate)

**Backup key**:
The single secret that encrypts every Backup repository. Held in the password manager, never in the
repo, logs or beside a Backup. Losing it loses the data.

**Guide**:
The pages inside the app, at `/guide`, that explain what Finance360 answers, how its pieces fit and
what to provide and when. Written as Markdown in the repo, so they ship with each release. It is not
field-level help, which lives on the screens.
_Avoid_: Help, Manual, Docs, Wiki

**Designed view**:
What a screen or section leads with: a card with a plain-language headline and a chart or stat tile
that answers its question at a glance, with the exact figures one step behind it ("Show figures"),
never removed. The chart's form follows the data's shape (ADR-0031).
_Avoid_: Dashboard, Widget, Summary (on its own)

**Display preference**:
A remembered presentation choice, such as a chart's form or cards versus list, kept in the instance
for the Login so it follows across devices. A choice for one view overrides the default for that
shape of data. It holds no financial data, changes no figure and is not audited (ADR-0031). Theme and
density are per browser and are not Display preferences.
_Avoid_: Setting, Household fact, Option, Layout (the Position table/tree control)

**Question**:
A question the household brings to Finance360, in its own words ("Are we on track for retirement?"),
registered by the Capability whose screen answers it, with the Question inputs it needs in the order
to provide them and a fixed prompt for Ask. Its wording is the bold lead of its line in the Guide page
"What Finance360 answers". Each has a Question page showing its Readiness and next step (ADR-0032).
_Avoid_: Goal (reserved for Goals & targets), Feature, Use case, Query

**Question input**:
One thing a Question's answer reads, such as the Accounts' figures or an income statement, owned by
the Capability that owns the data and shareable between Questions. Its check gives structured reasons
(missing, stale or incomplete), each with the value it affects and a link to where it is fixed
(ADR-0032).
_Avoid_: Requirement, Dependency, Projection input (that is the resolved value a projection runs on)

**Readiness**:
How far a Question can be answered from what the household has given: **Ready**, **Partly ready**,
**Not ready**, **Not started** or **Could not check**. Computed on demand, never stored, weighted by the
value each gap affects (summed per input, then compared with named tolerances), and never a number. Stale figures alone make an answer
Partly ready, never Not ready, and nothing counts that the Effort level does not ask for or the owner
has snoozed. The **next step** is the first reason to fix, in a fixed order (ADR-0032).
_Avoid_: Score, Health, Data quality, Completeness, RAG (as a label), Rating (that is an Answer rating)

**Answer rating**:
The owner's Yes, Partly or No on whether a Question's answer was useful, with an optional note. Stored
in the instance with its history, never audited, never sent anywhere, and never combined with
Readiness (ADR-0032).
_Avoid_: Feedback, Score, Survey, Owner signal (the design-discussion name)

**Notice**:
A short, stored, owner-facing record that one write moved the picture: what was added, what it moved
(the net Position change as an exact amount, or a Question whose Readiness changed) and a link to the
affected view. Made by the same service call as the write, never audited, never a status history, and
holding no account number, provider reference or document content (ADR-0033). A Super statement save makes one too (`super_statement.saved`). Not a notice of
assessment (see Lodged result).
_Avoid_: Notification, Alert, Event, Activity, Toast (that is only how one is first shown)

**Recent changes**:
The list of Notices: the last ten on Home, and a page. Dismissible and expiring (ADR-0033).
_Avoid_: Activity feed, Inbox, Log, History

**What's due**:
The home screen's list of **Due items**: places where the data Finance360 uses has gone stale or a new
period has arrived, such as a manual Valuation older than its usual gap or a missing income statement for
the last financial year. It is computed on demand from **Due rules**, each contributed by the Capability
that owns the data, and lists only what the household already uses. Items are worded as accuracy, never as
failure, and are **important** or **optional**; the screen leads with the important ones. Each links to
where it is fixed and can be **snoozed** (a week, a month, or skipped for that period); a snooze is stored
and audited, the items are not (ADR-0020).
_Avoid_: Reminders, Notifications, To-do, Alerts, Overdue (as a label)

**Due rule**:
A registered, deterministic check owned by one Capability: when its data is in use, it says what has gone
stale and where to fix it. It carries its own cadence for each Effort level, or none, and whether it is
important or optional. The expected frequency lives in the rule, not in a central list (ADR-0020).
_Avoid_: Reminder rule, Schedule, Plug-in (on its own)

**Effort level**:
A Household setting for how much Finance360 asks of the household: **Light**, **Steady** or **Thorough**.
Default Light. It scales how often each Due rule asks, and Light shows only important items. It chooses no
areas of interest and hides no screen or feature; it can be changed at any time and is audited (ADR-0020).
_Avoid_: Mode, Plan, Tier, Level (on its own), Frequency, Persona

**Ask panel**:
A panel opened from any screen that answers questions from the Guide (and, for a Written answer, the
current Due items), with sources the user can follow. It explains and points; it never changes data, and
says when it does not know. It works with nothing set up (Search only). When a model is used it sends no
balances, Valuations or Tax records to a provider (ADR-0021, ADR-0023).
_Avoid_: Chatbot, Assistant, Copilot, Guidance mode, Help

**Ask level**:
How much help Ask gives, chosen on the host and never per user: **Search only** (the default: it finds the
best Passages with no AI and sends nothing anywhere) or **Written answers** (a model writes the answer from
those Passages). Embeddings can improve Search only without changing the level (ADR-0023).
_Avoid_: Mode, Tier, Plan

**Passage**:
One section of a searchable source, currently a section of a Guide page, with a link to where it is. It is
the unit Ask searches, shows and cites (ADR-0023).
_Avoid_: Chunk, Snippet, Document

**Page reader**:
The deterministic matcher that proposes Rule figures from a pasted official page by matching words, when
no model reads it. It is not an AI call: nothing is sent or logged. Its proposals go through the same
checks as a model's and carry the origin "Matched by words on the page" (ADR-0023).
_Avoid_: Scraper, Parser (an Importer's parser reads a file), OCR

**AI gateway**:
The one internal layer every AI call passes through (keyword search is not an AI call and does not): it redacts names, numbers and amounts, admits only
the parts a data class allows, picks the provider and model from configuration, enforces the spend cap,
and writes the **AI log** (ADR-0005, ADR-0021).
_Avoid_: AI client, LLM wrapper

**AI log**:
The local record of every AI call: the redacted text exactly as sent, the reply as received, provider,
model, tokens, cost and reason. Separate from the Audit trail, which records changes to household data.
Kept for a configured number of days (ADR-0021).
_Avoid_: Audit trail (a different thing), Chat history

## Open questions

Concepts that **need a design decision before they get a name**.
They are deliberately not terms yet; see [`docs/catalogue.md`](docs/catalogue.md).

- Other non-loan **obligations** beyond the novated lease (#26).
- **Insurance policies** as contingent payouts.
- **Provisions** (money earmarked for a known future liability).
- **Reversionary** amounts on Income streams.
- **Dated terms** on loans (announced vs effective).
- **Redraw** as liquidity on a loan.
