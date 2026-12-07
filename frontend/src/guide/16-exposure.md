# Exposure

The [Exposure](/exposure) screen answers "what is it all made of?": the whole Household's Position split by what it holds, by Member, by Category or by Account. It is built from the [look-through](/guide/accounts-and-imports) of each Account, so it is only as complete as the exposure profiles you have entered.

## What you see
A picture first, the exact figures one click behind it.
- **A sentence and a chart.** The card says how much of the Position is analysed, then what to notice ("Mostly Australian shares and International shares; 9% has no profile yet"). The chart is a donut by default; the Chart type icons switch it to a stacked bar or bars, and the app remembers your choice for each view. At most six parts are drawn; the smallest are folded into Other for the picture, and the figures keep every line.
- **Dimension**: switch between asset class, region, sector and exposure currency. The choice is kept in the address, so a view can be linked.
- **Level**: Household (everything together), Member, Category or Account. Each of the last three shows one small card per Member, Category or Account, each with its own small chart and its total, all in the one chart type you choose with the switch at the top of the card.
- **Show figures** opens the full table at the level you chose: each line with its share and exact value, what is Not analysed in it, and its total, ending in the Household total. Each Account name opens that Account's own look-through, which shows where its figures come from.

## What is analysed, and what is Not analysed
- An Account is **analysed** when it is built from Holdings (an investment platform Account) or is a super fund Account with a Super statement. Its value is split exactly as on its own page: by label, with No profile, Not classified and Unallocated as lines of their own, so the parts always add up to the Account's value.
- Everything else (cash, property, vehicles, an overseas pension, loans) has no look-through. It is listed under **Not analysed**, with its value and the reason, and still counts in the Position.
- So **analysed plus Not analysed is the Position**, as at the same date, to the cent. Loans are negative, as in the Position. An Account with no value in the Position is listed too, marked Not counted, and left out of every total.
- A holdings Account that cannot be split on the date is Not analysed, and its row says why, one line per Stream: **Missing** (the Stream has no committed Import) before **Stale** (its Coverage ends before the date), each with an **Add an Import** link to the Imports screen. Until you do, the Position uses the Account's latest Valuation, and the row says which date. The Account's own page words each Stream the same way.

## Members and joint Accounts
A jointly held Account is shared between its owners by their ownership share, so that both sides add up exactly: each Member's lines add to that Member's share of the Account's value in the Position, and for each line the Members' parts add to the Account's line. Where a share does not divide evenly the odd cents go to the largest remainders, so nothing is rounded away. No part is negative except Unallocated, which is negative when the parts stated for an Account are more than its value.

## The date
Leave it as it is, and the screen uses today, or the latest date the holdings Accounts' imports reach when that is earlier, so an Account is not Not analysed only because its imports lag a few days. To see a particular date, add `?asat=2026-09-30` to the address. The Position link on the screen opens the Position for the same date.

## Where each figure comes from
Open an Account from the figures or the Not analysed list. Its page shows its look-through, with each Holding, the profile used and its date, and the underlying funds of a fund of funds. The Exposure screen adds Accounts together, and never changes them.

## Where a profile comes from
Each fund's exposure profile is entered on its Instrument's page: typed from the fund's factsheet, or filled from the factsheet PDF (choose it on the form and check what was read; see [Accounts and imports](/guide/accounts-and-imports)). The profile says where it came from: **manual** for what you typed, **document** for weights read from a factsheet and confirmed by you. The PDF is kept in the [Library](/guide/library), linked to that profile. This screen only adds profiles up and never changes them.

## The largest exposures
Below the Household card, **Top exposures** ranks the five largest parts of the Dimension you chose, as bars in each part's own colour. The sentence says whether any is above your **concentration line**, a share of the analysed value (25% unless you change it with **Change the line**, which applies to every Dimension). Anything above the line is named beside the chart and marked in the figures. Only parts with a label count: No profile, Not classified and Unallocated are not exposures, so they are never ranked. A share exactly on the line is not above it.

## Your target allocation
The last card, **Asset mix against your target**, compares the actual asset-class mix with the mix you want. It is optional, and entered once for the whole Household: choose **Set a target allocation** (later **Change target**), type a percentage for each asset class, and save. The total must be exactly 100% (the form shows what is still to give as you type; there is no allowance for rounding, because you type it yourself). Leave every box blank to remove it. With no target the card says so and shows nothing else.
- **A sentence and a chart.** The sentence names the asset class furthest from its target ("Shares are 8 points above your target"), and the chart sets each class's actual value beside its target value.
- **Only value with an asset class is compared.** Value with no profile, not classified or unallocated has no asset class, so it cannot be above or below a target. The mix and the target are shares of the rest (the **compared** value), and the card says how much was left out ("18% of the analysed value has no asset class ... so it is not compared"). Without this, a holding with no profile would make every asset class look below its target.
- **Show figures** gives each asset class's actual and target as a percentage and an amount, and the gap: **actual minus target**, in percentage points and in dollars, so a plus means you hold more than you want. The target amount is the compared value split by your percentages to the cent, so the gaps add up exactly. A **Compared** line totals them; No profile and Unallocated follow with their value and no target, and the **Analysed** line totals everything.
- The comparison covers the analysed part only (not the Not analysed Accounts), and it follows the same date as the rest of the screen. A target does not change the [projection](/guide/projection). Changes to it are kept in the Audit trail.

## Ignore at first
The Category and Account levels and the Dimensions other than asset class. The Household card and the Member level are enough to start.

## Coming later
History over time, targets for other Dimensions or for a Member, and suggestions for rebalancing.
