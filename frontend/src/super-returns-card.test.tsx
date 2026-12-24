import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { everyday, fakeBackend, json, type A } from "@/test-accounts-backend";
import type { ReturnFigure } from "@/lib/super-returns";
import { renderAppAt } from "@/test-utils";

afterEach(() => vi.unstubAllGlobals());

const fund: A = {
  ...everyday,
  id: 20,
  name: "Sample Super",
  category_key: "superannuation",
  category_name: "Superannuation",
  account_type_key: "super_fund_account",
  account_type_name: "Super fund account",
  tags: [],
};

const mixOf = (ppm: number | null, reason: string | null = null, missing: string[] = []) => ({
  ppm,
  percent: ppm === null ? null : String(ppm / 10_000),
  reason,
  missing,
});

const year = (
  fy: number,
  ppm: number | null,
  reason: ReturnFigure["reason"] = null,
  mix = mixOf(null, "no_options"),
  gap: { ppm: number | null; flagged: boolean } = { ppm: null, flagged: false },
) => ({
  financial_year: fy,
  statement_id: fy,
  period_start: `${fy - 1}-07-01`,
  period_end: `${fy}-06-30`,
  currency: "AUD",
  inputs: { opening: "1000.00", contributions_in: "200.00", withdrawals: "30.00", investment_returns: "75.00" },
  own_return: { ppm, percent: ppm === null ? null : String(ppm / 10_000), reason },
  option_mix_return: mix,
  options: [
    {
      name: "Sample Growth",
      value: "700.00",
      published_return: { ppm: mix.ppm, percent: mix.percent, reason: null },
      weight_ppm: 700_000,
    },
    { name: "Sample Cash", value: "300.00", published_return: null, weight_ppm: 300_000 },
  ],
  gap: {
    ppm: gap.ppm,
    percent: gap.ppm === null ? null : String(gap.ppm / 10_000),
    flagged: gap.flagged,
    tolerance_ppm: 10_000,
    causes: ["a large lump sum paid in or out", "fees and tax taken out of the account"],
  },
});

const plan = {
  status: "ok",
  rate: { ppm: 72_673, percent: "7.2673", reason: null },
  basis: "asset_class",
  basis_layer: "household",
  scenario_name: "Likely",
  category_rate_percent: "7",
  as_at: "2026-06-30",
  classes: [
    { asset_class: "cash", name: "Cash", amount: "400.00", weight_ppm: 400_000, rate_percent: "4", layer: "household" },
  ],
  fallback: [
    {
      reason: "no_profile",
      reason_text: "No Exposure profile",
      account: "Sample Super",
      detail: "No profile: Sample option",
      amount: "600.00",
    },
  ],
  fallback_weight_ppm: 600_000,
  profiles: [],
  problems: [],
};

function backend(returns: unknown) {
  fakeBackend([fund, everyday]);
  const accountsFetch = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/library/links") return json([]);
      if (path === "/api/accounts/20/super-statements") return json([]);
      if (path === "/api/accounts/20/super-returns") return json(returns);
      return accountsFetch(request);
    }),
  );
}

const returns = (over: Record<string, unknown> = {}) => ({
  account_id: 20,
  account_name: "Sample Super",
  years: [year(2026, 75_000), year(2025, null, "no_opening")],
  plan_return: plan,
  ...over,
});

test("the card leads with a headline and a chart, and the working is behind Show figures", async () => {
  backend(returns());
  await renderAppAt("/accounts/20");
  const card = await screen.findByRole("region", { name: "What your super earned" });
  expect(within(card).getByText("In 2025-26 your super earned about 7.50%; the plan assumes about 7.27%.")).toBeInTheDocument();
  expect(within(card).getByTestId("super-returns-chart")).toBeInTheDocument();
  expect(within(card).queryByRole("table")).not.toBeInTheDocument(); // closed by default

  fireEvent.click(within(card).getByRole("button", { name: /Show figures/ }));
  const own = await within(card).findByRole("region", { name: "How each Own return was worked out" });
  expect(within(own).getByText("Own return = investment returns / (opening + (contributions in - withdrawals) / 2).", { exact: false })).toBeInTheDocument();
  // Each year lists its four inputs and the figure, or why there is none (never a number).
  const rows = within(own).getAllByRole("row");
  expect(within(rows[1]).getByText("7.50%")).toBeInTheDocument();
  expect(within(rows[1]).getByText("1,000.00")).toBeInTheDocument();
  expect(within(rows[2]).getByText("Not calculated: no opening balance")).toBeInTheDocument();

  const source = within(card).getByRole("region", { name: "Where the plan return came from" });
  expect(within(source).getByText(/Likely Scenario, on its asset-class mix/)).toBeInTheDocument();
  expect(within(source).getByText("40.00%")).toBeInTheDocument(); // Cash's share of the mix
  expect(within(source).getByText(/No profile: Sample option/)).toBeInTheDocument();
});

test("a plan return that cannot be shown says why, and the own returns still show", async () => {
  backend(
    returns({
      plan_return: { ...plan, status: "no_likely_scenario", rate: null, classes: [], fallback: [] },
    }),
  );
  await renderAppAt("/accounts/20");
  const card = await screen.findByRole("region", { name: "What your super earned" });
  expect(within(card).getByText("In 2025-26 your super earned about 7.50%.")).toBeInTheDocument();
  expect(within(card).getByText(/There is no Likely Scenario/)).toBeInTheDocument();
});

test("a super Account with no statement says there is nothing to show, and no chart", async () => {
  backend(returns({ years: [], plan_return: { ...plan, status: "no_statement", rate: null, classes: [], fallback: [] } }));
  await renderAppAt("/accounts/20");
  const card = await screen.findByRole("region", { name: "What your super earned" });
  expect(within(card).getByText("No Super statement yet, so there is no return to show.")).toBeInTheDocument();
  expect(within(card).queryByTestId("super-returns-chart")).not.toBeInTheDocument();
});

test("only a super fund Account has the card", async () => {
  backend(returns());
  await renderAppAt(`/accounts/${everyday.id}`);
  await screen.findByRole("region", { name: `Valuations of ${everyday.name}` });
  await waitFor(() => expect(screen.queryByRole("region", { name: "What your super earned" })).not.toBeInTheDocument());
});

test("an incomplete year is named, and a gap beyond the tolerance shows its message with the usual causes", async () => {
  backend(
    returns({
      years: [
        year(2026, 75_000, null, mixOf(40_000), { ppm: 35_000, flagged: true }),
        year(2025, 50_000, null, mixOf(null, "incomplete", ["Sample Cash"])),
        year(2024, 50_000, null, mixOf(49_000), { ppm: 1_000, flagged: false }),
      ],
    }),
  );
  await renderAppAt("/accounts/20");
  const card = await screen.findByRole("region", { name: "What your super earned" });
  // The gap message shows on the card itself, before "Show figures" is opened; only the year beyond
  // the tolerance has one, and it names both figures and the causes.
  const notes = await within(card).findAllByRole("note");
  expect(within(card).queryByRole("region", { name: "How each Option-mix return was worked out" })).not.toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button", { name: /Show figures/ }));
  const mix = await within(card).findByRole("region", { name: "How each Option-mix return was worked out" });
  expect(within(mix).getByText("FY 2025-26: 4.00%")).toBeInTheDocument();
  expect(within(mix).getByText("FY 2024-25: Incomplete: enter the published return for Sample Cash")).toBeInTheDocument();
  expect(within(mix).getAllByText("Not stated").length).toBeGreaterThan(0);
  expect(within(mix).queryByRole("note")).not.toBeInTheDocument();
  expect(notes).toHaveLength(1);
  expect(notes[0]).toHaveTextContent("In 2025-26 the Own return (7.50%) is 3.50 percentage points above the Option-mix return (4.00%)");
  expect(notes[0]).toHaveTextContent("Usual causes: a large lump sum paid in or out; fees and tax taken out of the account.");
});
