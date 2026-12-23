# Accounts and imports

This is the "keep it current" group in the sidebar: the places where figures go in. Everything else in Finance360 is worked out from what you put here.

[What's due](/), at the top of the sidebar (the Finance360 name also links to it), lists which Valuations and income statements could be brought up to date, and links to each. A screen you open from it has a "Back to What's due" link.

## Household
[Household](/household) holds the household's name, its time zone and its Members. Add the Members first, because every Account and Income stream belongs to one. A Member's date of birth drives the ages used in the Projection.

Household also holds three **Household facts**: whether the Members are a **couple** or **single** for pension purposes, whether the household is a **homeowner**, and which Property Account is the **principal home**. They are facts Finance360 cannot work out for itself. Each is listed with its value and whether it was **entered** or is a **default, not entered**: a blank couple status follows the number of Members (two is a couple, one is single), a blank homeowner is yes, and a blank principal home is your only open Property Account when you have exactly one. Press **Change** beside a fact to set it, or choose "Not entered" to go back to the default. Each change is recorded in the [audit trail](/audit).

Two cases are flagged on the card. **Needs a choice of home** means you are a homeowner with several open Property Accounts and have not said which is the home. **Not modelled** means the Household does not fit (more than two Members, or a couple status that disagrees with the number of Members). The [Projection](/projection) reads these facts for the Age Pension, and its Age Pension card lists each one as used, with the same entered or default label.

## Accounts
An Account is one real thing with a value: a bank account, a super fund, a loan, a property, a brokerage account. On [Accounts](/accounts), add one and choose:
- its **owner**: one Member, or jointly with shares that add up to 100%;
- its **Category and Account type**, which decide how its value works;
- its **currency**, AUD unless it is held in another.

An Account is closed, never deleted, and a closed Account still counts for the dates it was open. Tags are optional labels for your own groupings.

## Valuations: how an Account gets its value
Most Accounts are valued by hand. Open the Account, choose Add Valuation, and enter a date, the figure on the statement and where it came from (manual, statement or estimate). A loan's Valuation is the amount owed, as a positive number. If you enter a wrong figure, correct it: the original stays in the history, marked superseded.

## Recording a Super statement
A super fund sends an annual statement, usually in August or September. On a super fund Account's page, the **Super statements** section is where you type it in, one for each financial year. Choose Add Super statement, pick the year, and enter:
- the **balance roll**: opening balance, contributions in, investment returns, withdrawals (including tax, premiums and fees) and closing balance;
- optionally the **outflow breakdown**: contributions tax, fees before the tax rebate, the rebate, fees taken inside the investment, Division 293 released, other withdrawals and insurance premiums. Leave a figure blank when the statement does not state it: blank is not zero;
- optionally the **contributions received**, concessional and non-concessional, as the fund reports them;
- optionally each **Investment option** at 30 June: its name, units, unit price and value. Add a row for each option.

### Filling it from the fund's PDF
Instead of typing, choose **Choose the PDF** at the top of the form and pick the fund's annual statement. The PDF is read on this server (nothing is sent anywhere and nothing is stored until you save) and the form fills in, with the PDF beside it (a tab on a phone). It fills the year, the balance roll, the breakdown, the contributions received and every Investment option row, each marked "Read from the PDF" with its page: click the page to open the PDF there. Type over a figure and its mark goes.

A **Reading summary** leads, in words: "Read 12 figures and 4 Investment options from the PDF. 2 left to type." It names what was not read, such as an optional figure the statement does not state, or one cell of an option row. Those are left blank for you to type and never guessed. **Show figures** opens the exact figures read, with their pages. A check that does not add up on the statement is shown beside its figures, as when you type, and needs its tick before you save. A PDF that no Document profile claims leaves the form as it was and says so, and the PDF stays beside the form so you can copy from it.

This is a pre-fill, not an import: nothing is saved until you choose Add Super statement, and the form's own checks and ticks work as above. On saving, the PDF is also filed in the [Library](/guide/library) and linked to the statement. It needs a [Document profile](/guide/library) for your fund's layout that is switched on in Settings; Finance360 ships none yet, so a layout needs a profile added first. The profile reads only the figures: never your name, address, member number, tax file number status, beneficiaries or the barcode line.

Finance360 checks the figures as you type, to the cent. The roll must add up (opening + contributions in + returns - withdrawals = closing). If you entered the breakdown, its parts (the rebate subtracts) must add up to withdrawals; fees taken inside the investment are left out of that sum, because they are already taken from returns. The Investment options must add up to the closing balance, allowing a cent for each option because funds round. A figure that does not agree is shown beside the figures involved with a tick: tick that you have checked it against the statement to save. The checks you ticked are kept and shown on the saved statement. Only a figure that is not an amount, a year that is not 1 July to 30 June, a second statement for the same year, or an Account that is not a super fund stops the save.

Saving also records a Valuation at 30 June from the closing balance, with the source "statement", so the Account's value and the Position use it. Click a statement's row in the list to open it **read-only**: the balance roll, the outflows, the contributions received, each Investment option and the checks (with the ones you ticked marked "You checked this"), without opening the form. Correct and Remove are offered there as well as in the row's menu. Correct a statement from either place: the original stays in the history, superseded, and its Valuation is corrected with it. A corrected statement keeps its documents. Removing a statement removes its Valuation too. The statement is for one Account, so a couple with two funds enters one for each. The **concessional contributions received** line feeds the [Division 293](/guide/division-293) working on the Tax estimate, and **Division 293 released** is shown beside its prediction. What the statements say the Account earned, set beside the plan, is on the Account's page: see "What your super earned" below.

## What your super earned
A super fund Account's page opens with a card, **What your super earned**. It answers one question: is what the plan assumes for this super realistic? A headline gives the latest year ("In 2025-26 your super earned about 3.82%; the plan assumes about 7.27%"), and a dot chart shows each financial year that has a Super statement, oldest on the left, on one percentage axis. **Show figures** opens the working behind every figure.

- **Own return** (a circle). What the Account earned in a year, from its Super statement, by the simple method: the investment returns over the opening balance plus half of the contributions in less the withdrawals. Half, because money in and out is assumed to arrive evenly through the year, so a large lump sum, or a switch between Investment options part-way through, moves the answer. The working lists the four figures it used (opening balance, contributions in, withdrawals and investment returns), each year linked to its statement. It is exact whole-number arithmetic, rounded once.
- **Why it can differ from the fund's own figure.** The withdrawals on a statement include contributions tax and fees taken out of the account, so the Own return can sit below the fund's headline figure, which is an option's return after the fund's own fees and tax and weighted by dates. This card is not date-weighted, and it is a check on your own statements, not a replacement for the fund's number.
- **When there is no figure.** The card says why instead of guessing: "Not calculated: no opening balance" (a first or part year, such as joining a fund part-way through), "Not calculated: the money out was larger than the base" (a year that emptied the Account), or "Not meaningful" (a result at or beyond plus or minus 100%).
- **Plan return** (a diamond, and a dashed line across the chart). What the Likely Scenario assumes for this Account's money **today**: each asset class in the Account's Look-through, on its latest Super statement, at the Likely Scenario's return for that class, weighted by how much is held; money with no asset-class return takes the superannuation Category's return. It is the same calculation the [projection](/guide/projection) uses, so the two cannot disagree about the same mix. It is one figure for the Account, drawn the same in every year: Assumptions are not kept by date, so what the plan assumed in a past year cannot be recovered. If the Assumptions are on the Category basis, it is the Category return, and the working says so. The working lists each asset class with its share and return, the money that took the Category return and why, and the date of each Exposure profile used.
- **Coming later:** the **Option-mix return**, what the Account would have earned had each Investment option earned the fund's published return for it, and a note when it and the Own return differ by more than a set amount.

Nothing here changes an Assumption; it is a comparison to look at. See [Projection](/guide/projection) to change one.

## Documents on an Account and its Super statements
The page of every Account has a **Documents** section, and so does the page of each Super statement. Use **Add** to attach a file (a PDF, an image, text or CSV, up to 10 MB), for example the fund's statement PDF, so the real statements live beside the Account they describe. Use **Link existing** to attach a document that is already in the [Library](/guide/library). Open a document from the list, or go to its Library page to see everything it is attached to. **Unlink** takes a document off the Account or statement and leaves it in the Library. Removing a Super statement leaves its documents in the Library too. A statement saved from a PDF you chose on its form (see above) has that PDF here, filed and linked for you. A file you add here is not read into the form.

## Imports: a super fund's transactions export
A fund's list of contributions and movements is read by a generic **column-file Importer** through an **Import profile**, with no code for the layout: see [Import profiles](/guide/import-profiles). On [Imports](/imports), add the file, choose the super Account and review what is staged. The page says the file is "Contributions and movements, not a balance": it never changes the Account's value, which still comes from its Super statement.

## Imports: a brokerage Account valued from its exports
An investment platform Account works differently. You do not type its value. You add the exported files and Finance360 works it out from the Holdings and the day's Prices.
1. On [Imports](/imports), choose Add file. Pick the Account (or let the account reference in the file match it).
2. The file is **staged**, not saved. Read the review: any unmatched references need an Instrument chosen, and any new transaction type needs a meaning.
3. Check "Changes if committed". A later file that overlaps an earlier one replaces it for the dates it covers, and the replaced rows stay retrievable.
4. Commit.

There are two files per Account, for trades and for cash, and each is its own Stream. If an Account already held units before its first export, record an Opening position on the Account so its Holdings are right.

The one Importer Finance360 has today reads Vanguard Personal Investor files. Other providers are **coming later**.

## Exposure profiles: seeing what an investment Account is made of
An Instrument says what you hold; its **exposure profile** says what it holds. On the Instrument's page (open it from [Instruments](/instruments)), choose Enter exposure profile and type the fund's published split in each of four **Dimensions**: **asset class** (Australian shares, International shares, Property, Infrastructure, Fixed income, Cash, Alternatives), **region** (Australia, North America, Europe, United Kingdom, Japan, Asia Pacific, Emerging markets), **sector** (the eleven standard equity sectors) and **exposure currency** (AUD, USD, EUR and other commonly held currencies). Each Dimension also has Other, the fund's own leftover. Add the date it is as at and where it came from, and leave a weight blank for none. Each Dimension is a section of the form, and you can leave a whole Dimension blank when the fund does not publish it (a bond fund has no sectors). The form keeps a running total for each Dimension as you type and says how it will be treated:
- **Within one percentage point of 100%** is accepted exactly as you typed it. A total that is short (say 99.5%) puts the missing 0.5% in a line called **Not classified**. A total that is over (say 100.5%) takes the excess off the largest weight, and the profile says which one and by how much.
- **Further from 100%** is refused, with the difference given, so a typo cannot get through.

Correct a profile with Correct: the original stays in the history under Earlier versions, marked superseded. Every change is in the [audit trail](/audit).

**Fill it from the fund's factsheet.** Instead of typing, choose **Choose the factsheet** at the top of the form and pick the fund's factsheet PDF. A [Document profile](/guide/library) for that fund manager's layout reads it on this server (nothing is sent anywhere), and the as-at date and the weights it read are filled in for you to check, with the PDF beside the form (under a Form and Document tab on a phone). A summary leads: how many weights it read, and what is **left to type**. The totals for each Dimension are shown against 100%, a shortfall within a point resolving to Not classified exactly as when you type it. A few things to know:
- A factsheet row whose wording the profile does not map to one of the Exposure labels (a "Private credit" row, say) is listed and **left unfilled**. It is never guessed and never put under Other for you. The Dimension's total then shows the gap: type the row under the label you judge right, or leave it as Not classified if it is within a point.
- A Dimension the factsheet does not give (many give asset class and region only) stays blank, which leaves it out of the profile.
- A Dimension whose rows are more than a point from 100% is filled as printed and the difference is shown. It cannot be saved until you type the missing rows or clear the Dimension: there is no tick that overrides it.
- If no Document profile reads the PDF, the form is left as it was and says so; the PDF is still beside it so you can type from it.
- On save the profile is recorded with the source **document** (a fund's data feed will never replace it), the PDF is kept in the [Library](/guide/library) and linked to that dated profile. A fund manager's layout needs a profile only: see [Writing a Document profile](/guide/writing-a-profile).

The profile card leads with a sentence on what the fund mostly is and one small chart for each Dimension. The chart is a donut by default; the **Chart type** control at the top of the card switches all of them to a stacked bar or to bars together, and the app remembers your choice (Use as my default makes it the form for every share chart). The exact weights are under Show figures.

**A fund that holds other funds** (a fund of funds) lists them instead of repeating their weights. In the form, choose Add underlying fund under **Underlying funds**, pick the Instrument and type its share of the fund. Underlying funds count towards every Dimension's total, so a fund that is 60% in one other fund needs only the remaining 40% in each Dimension it publishes. A Dimension left blank leaves that part as Not classified. The fund can also hold some things directly (a cash sleeve), typed as ordinary weights. An underlying fund needs its own profile to be looked through; one with none shows as No profile, naming it, and the rest still adds up. Funds may nest up to five levels, and the app refuses a loop (a fund that holds itself, directly or through others), naming it. Typing the underlying funds in by hand from the fund's documents is the toil here; reading them from the documents is **coming later** (Document intake), as is having an AI assistant enter profiles for you through the MCP server.

An Instrument's page also shows its **Holding currency** (what it is priced in) beside its **Exposure currency** (what the assets are actually exposed to, from its profile). They differ: an Australian-listed global fund has AUD Holding currency but mostly foreign Exposure currency.

An investment Account built from its Holdings then has **Look-through** on its page, with a switcher for the four Dimensions (the choice is kept in the address, so a view can be linked). It leads with a sentence and a chart (a donut by default; the Chart type control switches it, and the app remembers the choice for each Dimension), with the exact lines under Show figures. A chart shows at most six parts: beyond that the smallest fold into one Other for the picture, and the figures keep every line. It splits the Account's value by the chosen Dimension, using each Holding's latest Price and the Instrument's profile on the date shown (the profile as at on or before it; if there is none, the earliest later one, and the panel says so). It has a few lines you should know:
- **No profile**: a Holding whose Instrument has no profile yet. It links to its page to enter one, and is never hidden.
- **Not classified**: value a profile does not place in the chosen Dimension: a profile's shortfall from 100%, a profile that leaves that Dimension out (the panel names it), and the Account's cash in region and sector (cash is Cash in asset class, and in its own currency in exposure currency).
- **Unallocated**: the Account's value less its Holdings and cash. It is zero when the value is built from Holdings; it appears when you record a newer Valuation, and it is flagged only when it is more than the larger of 1% of the value and A$50.

The lines always add up to the Account's value, in every Dimension. A Holding of a fund of funds is resolved through its underlying funds: a line any underlying fund gave to is marked **Through a fund**, and Show underlying (in the figures) lists which fund gave what, so the parts add up to the line. The [Exposure](/exposure) screen adds these up across the whole Household (see [Exposure](/guide/exposure)).

### Look-through on a super fund Account
A super fund Account's page has the same **Look-through** panel, built from its latest Super statement on or before the date. Each **Investment option** on the statement is a part, at the value the statement states. Finance360 never scales them to the Account's current value.
- **Map each option to a fund, once.** An option is only a name on a statement, and an exposure profile belongs to an Instrument. So under Show figures, choose Map to a fund beside an option: pick an existing Instrument, or create a fund from the option's name (in the Account's currency). Then open that fund from [Instruments](/instruments) and enter its exposure profile, typed from the option's fact sheet, as for any fund. The mapping belongs to this Account and is kept: next year's statement with the same option name (any capitals or spacing) needs no new mapping. Two Accounts in the same option can map to one fund and share its profile.
- **No profile** appears for an option that is not mapped yet, or is mapped to a fund with no profile. It links to the mapping or to profile entry, and is never hidden.
- **Unallocated** is the Account's value less its options, shown with either sign. The statement is at 30 June, so once you record a later Valuation the line is labelled "change since" the statement's date. It is quiet up to 15% of the Account's value (a year's returns and contributions explain a gap of that size) and flagged beyond it, with "the option mix may have changed". With no later Valuation it is flagged only beyond the larger of 1% and A$50, as for any Account.
- With **no Super statement** on or before the date, the Account is Not analysed and asks you to provide one.

Today the option names come from Super statements, typed in by hand or filled from the fund's PDF, and an option's profile from the fund's fact sheet, typed by hand. Reading the fact sheets, authoring profiles through an AI client (MCP) and importing a fund's option allocations are **coming later**.

### Lifecycle options: a glide path by age
A **lifecycle option** shifts its mix as the member gets older, so one fixed profile would be wrong. Enter it as a **glide path** on the option's fund (its Instrument page, Enter glide path): the date it is as at, where it came from, and age bands. Each band is a **From age** and its weights, entered as for any profile, and runs to the next band's age; the last band has no end. The whole path is entered and corrected together, and a glide path and an ordinary profile cannot share a date.
- **The age is the owning Member's, in whole years on the look-through date** (a birthday counts from the day it falls). The panel says which band it used: "Age 52: the 50 to 59 band". Two Members in the same lifecycle option, at different ages, see different mixes from the same glide path.
- **An age below the first band** uses the first band, and the panel says so.
- **A joint Account** has no single owning Member, so a glide path on it is not resolved: it shows as No profile, "a glide path needs one owning Member". Put the option on a single-owner Account.
- **In the projection:** with returns weighted by asset class, the option's return follows the band for the Member's age each year, so it steps down as they age ([Projection](/guide/projection)).

## Prices and FX rates
A brokerage Account's value needs a Price for each Instrument and, for a foreign currency, an FX rate. See [What to provide, when](/guide/what-to-provide): they are fetched daily if a provider is set up, and can always be entered by hand. A figure you enter yourself wins over a fetched one for the same date. The Account page flags a Price that is stale.

## Income streams
[Income streams](/income-streams) are pay that funds the household until a Member retires. Only salary is available so far. Enter gross pay and take-home pay a year; the Projection uses the take-home figure, and puts employer super into the Member's Superannuation. Take-home is typed by you, unless a Scenario switches on the projection estimate.

## Ignore at first
Tags, Opening positions, Instruments and FX rates (unless you hold something foreign), and the Projection's use of Income streams. Add Accounts and Valuations first.
