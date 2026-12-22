# Roadmap

The standing coordination surface for milestone selection. Kept in sync with native GitHub
Milestones (every scoped issue is assigned to its milestone). Product Manager and Architect update
it when a milestone starts or completes. Full milestone definitions are in
[`docs/requirements.md` §5b](../requirements.md#5b-roadmap-session-2-agreed-2026-10-16).

**Milestones are sequential, demonstrable checkpoints**: one closes when its observable outcome is
real. Every epic hangs off the backlog index, [#1](https://github.com/codebureau/Finance360/issues/1).

## Current milestone

**Super returns** ([#10](https://github.com/codebureau/Finance360/issues/10), milestone 11; scoped
2026-12-22): for each super Account and financial year the household sees its own return against the
return its own option mix implies and the return the plan assumes, each with its working shown, so it can
judge whether the plan's super assumption is realistic.

- **Definition of Done:** on a super Account's page a card leads with a plain-language headline and a dot
  chart per financial year (own return, option-mix return, plan return on one percentage axis); each
  figure's working sits behind a disclosure (the own return's four inputs and their statement, each option's
  value and Published return, where the plan return came from); the own return is exact and a golden test on
  a synthetic statement lists its four inputs; a missing Published return makes the option-mix return
  "incomplete", never a guess; a gap beyond 1 percentage point says so and names the usual causes, and one
  within it does not; Published returns can be entered on the Super statement and read by a Document profile;
  the synthetic household has at least two financial years of Super statements with Published returns
  (invented values); the Guide's super page explains the method and why it differs from the fund's figure;
  light and dark at 390px and desktop.
- **Sub-issues:** #199 ADR-0040; #200 own return and the plan return on the super Account; #201 the
  option-mix return and the gap message.
- **Not in this milestone:** a money-weighted or time-weighted return, periods other than a financial year,
  fetching Published returns from fund websites, comparing funds, a Scenario picker, changing an Assumption
  from the result.

**Lease documents** ([#192](https://github.com/codebureau/Finance360/issues/192) and
[#173](https://github.com/codebureau/Finance360/issues/173), milestone 10; closed 2026-12-18, v0.20.0): the
lease form and the Lease quote form each offer **Read from a document**, and a payslip Document profile
fills its Fill target, all as pre-fills the owner confirms, never as writes (#192 PR #193, #173 PR #194).

**Lease quotes** ([#174](https://github.com/codebureau/Finance360/issues/174); closed 2026-12-17,
v0.19.0): two or more Lease quotes on a Salary are compared with no lease and with the current Lease,
each worked through the Salary's real pay, Tax estimate, super and reportable fringe benefits, year by
year over the term, and a chosen quote can be accepted, becoming the Lease (#180 ADR-0038, #181, #182,
#183, #184, #185).

**Salary packaging** ([#169](https://github.com/codebureau/Finance360/issues/169); closed 2026-12-14,
v0.18.0): an existing novated lease is reflected in pay, taxable salary, the Income reconciliation, the
Tax estimate and reportable fringe benefits, and the projection's Superannuation Guarantee uses each
Salary's stated base (#170 ADR-0037, #32, #171, #14, #172).

**M4 Look-through analytics** ([#5](https://github.com/codebureau/Finance360/issues/5)) closed
2026-12-08 (v0.17.0), after #88, #6 and #89. It ran interleaved with the Visual layer and Document
intake from 2026-11-23. #115 (tuning the Best Scenario) moved to the backlog.

**Visual layer** ([#94](https://github.com/codebureau/Finance360/issues/94), milestone 6; closed
2026-12-07): Position, Projection, Compare Scenarios, the Tax estimate and Income reconciliation lead with a Designed view
(a headline card and a chart or stat tile, the tables one disclosure away); Home shows net Position
and how ready each Question is; after a Valuation or Import the household sees what changed.
- **Definition of Done:** each sub-issue's designed view holds on the synthetic household, light and
  dark, at 390px and desktop; a label keeps one colour across screens and filters; no screen that
  shows percentages or a time series lacks a chart; the Guide pages for each changed screen describe
  the new view.
- **Sub-issues of #94:** #96 ADR (ADR-0031) and #103 ADR (Questions); #97 V1, #98 V2, #99 V3, #100
  V5 (#117); V6 Home (#119: #120, #101, #104, #121, #102; done); #105 (delivered); V7 and V8 once scoped.

**Document intake** ([#95](https://github.com/codebureau/Finance360/issues/95), milestone 7; closed
2026-12-07): a PDF the household already receives is read by a Document profile into the form it belongs to, beside the
document, checks run, the owner confirming; a new provider's layout needs no code or release
(ADR-0024, ADR-0027). Shown for two Fill targets: the Super statement and the Exposure profile.
- **Definition of Done:** the epic's acceptance criteria hold: a table construct for repeated rows; a
  synthetic statement fills the Super statement form with Investment options and a synthetic
  factsheet fills the Exposure profile form; profiles are authored and tested over MCP, proposed and
  activated by the owner; each fill reports what it read and what is left to type.
- **Sub-issues of #95:** #133 (ADR-0034), #106, #135, #17, #134, #18, #136, #90, #9 (moved from M5);
  #19 stays optional.

**In flight alongside:**
- **Orientation** (inserted 2026-11-03): someone can open Finance360 cold and know why
  they are there, what it answers, where each answer lives, what is out of date and what to provide
  next. **Complete** (2026-11-03): the Guide, the sidebar, What's due, the home and back links and the
  Ask panel ADR (ADR-0021) are in; building the panel itself is outside this milestone.
  - **Definition of Done:** each section reachable from the sidebar has Guide coverage and the Guide
    opens with "Start here"; the sidebar is grouped by question; What's due lists stale and missing
    data on the synthetic household, for the areas in use; the Ask panel ADR is accepted.
  - **Sub-issues:** O1 the Guide and O2 the sidebar ship together; O3 What's due
    (needs design); O4 the Ask panel ADR.

**Earlier phases:**
- Bootstrap: done 2026-10-16.
- M0 Financial inventory: closed 2026-10-19. The private inventory has had two passes; the
  catalogue is in `docs/catalogue.md`, and the Importer backlog was ranked from it.
- UX foundation (ADR-0014): closed 2026-10-20 (U1–U4).
- Lean dev cycle (2026-10-21): tiered tests, opt-in Tester passes, thin slices.
- M2 Investment platform import (ADR-0013): closed 2026-10-24. G1–G6 were released as
  `v0.2.0`. Fixes from real exports followed in `v0.2.1`–`v0.2.4`.
- M1 Household position (epic #2): closed 2026-11-17. `v0.9.0` is deployed, the restore was
  exercised from the off-site copy, and the maintainer confirmed a representative position.
- Tax planning (epic #11, ADR-0019): closed 2026-11-20. Records, Tax estimates, what-ifs, break-even
  and the Return worksheet; released as `v0.10.0`.
- Tax in the plan (ADR-0028): done, delivered under #11. Take-home pay and Division 293 are in the projection.
- M3 First projection (epic #4): closed 2026-11-22. Scenarios, saved reproducible runs, Drawdown,
  Life events, Income streams, spending phases, tax in the plan and, last, the Age Pension (ADR-0029:
  Household facts, the means test on opening balances, its working on screen). Released as `v0.11.0`.
  Its deferred items stay open on their own: survivor amounts (#26), inheritance (#35) and rent as an
  Income stream (#76).

## Committed sequence

| # | Milestone | Observable outcome |
|---|---|---|
| M0 | Financial inventory | Private inventory of every item in today's position, plus a seeded Category/Account type catalogue and a ranked Importer backlog in the repo |
| M1 | Household position (walking skeleton; closed 2026-11-17) ([#2](https://github.com/codebureau/Finance360/issues/2)) | Real Accounts entered in a deployment show the true household net position by Member and Category, in AUD, today and over time. Includes the review slot, backup and a tested restore |
| UX | UX foundation (inserted 2026-10-20; done) | URL routing, sidebar shell, list and detail pages, anchored editing, confirmed destructive actions and semantic theming. New screens follow one pattern (ADR-0014) |
| M2 | Investment platform import | The platform's exports derive an investment Account's value and history automatically, kept current by daily prices |
| M3 | First projection (closed 2026-11-22) ([#4](https://github.com/codebureau/Finance360/issues/4)) | "Are we on track for retirement?" is roughly answerable per Scenario, with reproducible saved runs |
| O | Orientation (inserted 2026-11-03; complete 2026-11-03) | Someone can open Finance360 cold and know why they are here, what it answers, where each answer lives, what is out of date and what to provide next |
| T1 | Tax planning (closed 2026-11-20) ([#11](https://github.com/codebureau/Finance360/issues/11)) | Records for a financial year produce a Tax estimate that matches a lodged return to the cent; Tax what-ifs can be saved, compared and break-even searched |
| T2 | Tax in the plan (done; delivered under #11) | The tax engine supplies take-home pay to the projection, and Division 293 is predicted with its lag |
| M4 | Look-through analytics (closed 2026-12-08; v0.17.0) ([#5](https://github.com/codebureau/Finance360/issues/5)) | Exposure of investment-platform and super Accounts by asset class, region, sector and currency, with fund-of-funds resolved |
| V | Visual layer ([#94](https://github.com/codebureau/Finance360/issues/94); interleaved with M4 from 2026-11-23; closed 2026-12-07) | The main screens lead with a Designed view (headline card, chart or stat tile, figures one disclosure away); Home shows net Position and Question readiness; a write shows what it changed |
| D | Document intake ([#95](https://github.com/codebureau/Finance360/issues/95); closed 2026-12-07) | A PDF the household already receives fills the Super statement or Exposure profile form through a Document profile, checked and owner-confirmed, with no code per provider |
| M5 | Super import (closed 2026-12-06; v0.15.0, v0.15.1) ([#7](https://github.com/codebureau/Finance360/issues/7)) | Super fund statements and exports replace manual super Valuations and option mix |
| SP | Salary packaging (closed 2026-12-14; v0.18.0) ([#169](https://github.com/codebureau/Finance360/issues/169)) | An existing novated lease is reflected in pay, taxable salary, the Income reconciliation, the Tax estimate, reportable fringe benefits and the projection's SG base |
| LQ | Lease quotes (closed 2026-12-17; v0.19.0) ([#174](https://github.com/codebureau/Finance360/issues/174)) | Two or more Lease quotes on a Salary are compared with no lease and the current Lease through the Salary's real pay, Tax estimate, super and reportable fringe benefits; a chosen quote can be accepted |
| LD | Lease documents (closed 2026-12-18; v0.20.0) ([#192](https://github.com/codebureau/Finance360/issues/192), [#173](https://github.com/codebureau/Finance360/issues/173)) | A lessor's schedule or quote fills the lease form or the Lease quote form, and a payslip fills its form, from a PDF through a Document profile, each as a pre-fill the owner confirms and the PDF linked to the saved record |
| SR | Super returns (current) ([#10](https://github.com/codebureau/Finance360/issues/10)) | For each super Account and financial year, its own return, the return its own option mix implies and the return the plan assumes, each with its working, and a message when the first two differ by more than a tolerance |

## Candidate milestones (unordered)

- Read-only MCP server (early, soon after M1)
- Attorney view: acting for someone outside the household (#48, decided with #35)
- Goals (solve for targets)
- Knowledge & agent v1
- Mortgage & offset
- Bank accounts and transfer recognition
- Property valuation
- Overseas pensions (partial transfer, a foreign-jurisdiction Rule pack)
- Age Pension in full
- Question-first navigation: the Guide, Ask and What's due built around the questions (#72, with
  #24); now folded into the Visual layer's Questions ADR (#103)
- Tax: provisional figures and document parsing (#56)
- Monte Carlo engine
- Investment accounting (cost base, CGT, performance)
- Representative budget (AI)
- Point-in-time export/summary for sharing
- History views: splits over time, a CPI trend line, and history joined to projection (requirements §5a, Valuations & history)

## Milestone selection rule

1. When the current milestone closes, pick the next from the committed sequence or, after M5, from
   the candidates.
2. Write its observable outcome and Definition of Done here.
3. Create the native GitHub Milestone and assign every scoped issue to it.
