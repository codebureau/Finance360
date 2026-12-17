import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import {
  comparisonHeadline,
  comparisonModel,
  costHeadline,
  costItems,
  costTiles,
  gapText,
  missingNotes,
  partYearNotes,
  type LeaseComparison,
} from "@/lib/lease-comparison";
import { renderAppAt } from "@/test-utils";

// jsdom has no canvas: stand in for the ECharts host and keep the option it was given.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const options: { label: string; current: any }[] = [];
vi.mock("@/components/echart", () => ({
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  default: ({ option, label }: { option: any; label: string }) => {
    options.push({ label, current: option });
    return <div data-testid="mock-echart" role="img" aria-label={label} />;
  },
}));

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

type Fig = { amount: string | null; inputs: string; source: string };
const fig = (amount: string | null, source = "calculated", inputs = "Worked out."): Fig => ({ amount, inputs, source });

/** An invented option; the figures are plain strings, as the API sends them. */
function option(
  key: string,
  name: string,
  kind: string,
  figures: {
    pre: string;
    tax: string | null;
    post: string;
    home: string | null;
    given?: string | null;
    saved?: string | null;
    /** A quote's residual, and its cost over the term when the year is a full year. */
    residual?: string;
    term?: { given: string; cost: string; days: number };
    fringe?: string | null;
  },
  leaseDays = 366,
) {
  const taxable = (120000 - Number(figures.pre)).toFixed(2);
  const base = kind === "no_lease";
  return {
    key,
    name,
    kind,
    quote_id: kind === "quote" ? Number(key.replace("quote-", "")) : null,
    lease_days: leaseDays,
    pay_before_packaging: fig("120000.00", "entered", "The Salary's stated 120,000.00 a year."),
    pre_tax_packaging: fig(figures.pre, "lease_derived", `Lease ${name}: pre-tax per period, 26 periods, 366 of 366 days.`),
    taxable_salary: fig(taxable),
    tax: fig(figures.tax, "rule_figure", figures.tax === null ? "The Rule pack holds no tax figures for FY 2026-27." : "The tax engine."),
    post_tax_lease: fig(figures.post, "lease_derived"),
    take_home: fig(figures.home),
    take_home_given_up: base ? null : fig(figures.given ?? null),
    tax_saved: base ? null : fig(figures.saved ?? null),
    employer_super: fig(base ? "14400.00" : "13000.00", "rule_figure", "SG base, times the SG rate 12% (Rule pack)."),
    reportable_fringe_benefits:
      figures.fringe === null
        ? fig(null, "rule_figure", "Not counted: the FBT figures for this year are not captured. Capture the FBT figures on Rule figures (FY 2027-28).")
        : fig(figures.fringe ?? "0.00", "lease_derived", "Lease-derived reportable fringe benefits."),
    fringe_warnings: [] as string[],
    residual: base || !figures.residual ? null : fig(figures.residual, "entered", "A stated figure, not a modelled cash flow."),
    residual_on: base || !figures.residual ? null : "2031-01-31",
    term_days: kind === "quote" ? (figures.term?.days ?? null) : null,
    term_take_home_given_up: kind === "quote" ? fig(figures.term?.given ?? null, "calculated", "Given up x term days / days in the year.") : null,
    cost_over_term:
      kind === "quote"
        ? fig(figures.term?.cost ?? null, "calculated", figures.term ? "Given up over the term plus the residual." : "FY 2026-27 is not a full year in force for this quote.")
        : null,
  };
}

// Invented figures, not tax-engine output: the screen only shows what the API returns.
const full: LeaseComparison = {
  income_stream_id: 1,
  income_stream_name: "Alex salary (Sample Employer)",
  member_name: "Alex Sample",
  financial_year: 2028,
  financial_year_label: "2027-28",
  years: [2027, 2028, 2029].map((y) => ({ financial_year: y, label: `${y - 1}-${String(y).slice(2)}` })),
  default_year: 2028,
  default_note: "",
  year_days: 366,
  salary_days: 366,
  rule_pack: "au/test",
  tax_available: true,
  tax_note: "",
  options: [
    option("no_lease", "No lease", "no_lease", { pre: "0.00", tax: "30000.00", post: "0.00", home: "90000.00" }),
    option("current", "Keep current", "current", { pre: "5000.00", tax: "27500.00", post: "6000.00", home: "81500.00", given: "8500.00", saved: "2500.00" }),
    option("quote-11", "Quote A (Sample Lessor)", "quote", {
      pre: "6240.00",
      tax: "27000.00",
      post: "3640.00",
      home: "83120.00",
      given: "6880.00",
      saved: "3000.00",
      residual: "18000.00",
      term: { given: "27520.00", cost: "45520.00", days: 1461 },
      fringe: "8502.00",
    }),
    option("quote-12", "Quote B (Sample Financier)", "quote", {
      pre: "4030.00",
      tax: "28000.00",
      post: "7800.00",
      home: "80170.00",
      given: "9830.00",
      saved: "2000.00",
      residual: "26500.00",
      term: { given: "29490.00", cost: "55990.00", days: 1096 },
    }),
  ],
  common_gap: { baseline_name: "Keep current", entered_take_home: "91000.00", modelled_take_home: "81500.00", gap: "9500.00" },
  exclusions: ["The vehicle's resale value.", "Division 293 and HELP repayments.", "No lease also means no car."],
};
const noTables: LeaseComparison = {
  ...full,
  financial_year: 2027,
  financial_year_label: "2026-27",
  tax_available: false,
  tax_note: "The Rule pack (au/test) holds no tax figures for FY 2026-27, and an estimate never uses another year's.",
  options: [
    option("no_lease", "No lease", "no_lease", { pre: "0.00", tax: null, post: "0.00", home: null }),
    option("quote-11", "Quote A (Sample Lessor)", "quote", { pre: "6240.00", tax: null, post: "3640.00", home: null, residual: "18000.00", fringe: null }, 150),
  ],
  common_gap: null,
};

test("the headline leads with the quote that leaves the most take-home and names every figure", () => {
  expect(comparisonHeadline(full)).toBe(
    "Quote A (Sample Lessor) leaves about 6,880.00 a year less in your pocket than no lease, and cuts tax by 3,000.00. " +
      "Keeping the current lease: 8,500.00 less, tax cut by 2,500.00. Quote B (Sample Financier): 9,830.00 less, tax cut by 2,000.00.",
  );
});

test("a quote that leaves more in the pocket or raises tax says so rather than showing a minus", () => {
  const better = {
    ...full,
    options: [
      full.options[0],
      { ...full.options[2], take_home_given_up: fig("-100.00"), tax_saved: fig("-50.00") },
    ],
  };
  expect(comparisonHeadline(better)).toBe(
    "Quote A (Sample Lessor) leaves about 100.00 a year more in your pocket than no lease, and raises tax by 50.00.",
  );
});

test("without tax tables the headline says nothing is compared; with no Salary in force it says that", () => {
  expect(comparisonHeadline(noTables)).toMatch(/FY 2026-27 has no tax tables yet, so take-home and tax are not compared/);
  expect(comparisonHeadline({ ...full, salary_days: 0, options: [] })).toMatch(/not in force in FY 2027-28/);
  expect(comparisonHeadline({ ...full, options: [full.options[0]] })).toMatch(/no quotes/);
});

test("the bars are the differences from No lease for every option but No lease", () => {
  const model = comparisonModel(full);
  expect(model.items.map((i) => i.name)).toEqual(["Keep current", "Quote A (Sample Lessor)", "Quote B (Sample Financier)"]);
  expect(model.measures.map((m) => [m.name, m.values])).toEqual([
    ["Take-home given up", ["8500.00", "6880.00", "9830.00"]],
    ["Tax cut", ["2500.00", "3000.00", "2000.00"]],
  ]);
});

test("the common gap is one statement and a part-year is not annualised", () => {
  expect(gapText(full)).toMatch(/9,500.00 more than the modelled take-home for Keep current \(entered 91,000.00, modelled 81,500.00\)/);
  expect(gapText(noTables)).toBeNull();
  expect(partYearNotes(noTables)).toEqual([
    "Quote A (Sample Lessor) is in force for 150 of 366 days of this year, so its figures are for those days, not a full year.",
  ]);
  expect(partYearNotes(full)).toEqual([]);
});

const yp = (key: string, name: string, amount: string | null, days: number, part: boolean, reason = "") => ({
  key,
  name,
  kind: key === "current" ? "current" : "quote",
  quote_id: key === "current" ? null : 11,
  take_home_given_up: amount,
  gap_reason: reason,
  lease_days: days,
  part_year: part,
});
const yearsBody = {
  income_stream_id: 1,
  income_stream_name: "Alex salary (Sample Employer)",
  member_name: "Alex Sample",
  years: [
    { financial_year: 2027, label: "2026-27", year_days: 365, points: [yp("quote-11", "Quote A (Sample Lessor)", null, 150, true, "The Rule pack holds no tax figures for FY 2026-27.")] },
    { financial_year: 2028, label: "2027-28", year_days: 366, points: [yp("quote-11", "Quote A (Sample Lessor)", "6880.00", 366, false)] },
    { financial_year: 2029, label: "2028-29", year_days: 365, points: [yp("quote-11", "Quote A (Sample Lessor)", null, 365, false, "The Rule pack holds no tax figures for FY 2028-29.")] },
    { financial_year: 2030, label: "2029-30", year_days: 365, points: [yp("quote-11", "Quote A (Sample Lessor)", "3100.50", 200, true)] },
  ],
};

function backend(byYear: Record<string, LeaseComparison>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      calls.push(`${request.method} ${url.pathname}${url.search}`);
      if (url.pathname === "/api/lease-quotes/comparison") {
        const year = url.searchParams.get("financial_year") ?? "default";
        return byYear[year] ? json(byYear[year]) : json({ detail: "none" }, 404);
      }
      if (url.pathname === "/api/lease-quotes/comparison/years") return json(yearsBody);
      if (url.pathname === "/health") return json({ status: "ok" });
      return json({ message: "not mocked" }, 404);
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  options.length = 0;
});

test("the screen leads with the headline and a chart, the figures one click away with their inputs and sources", async () => {
  backend({ default: full });
  await renderAppAt("/income-streams/1/compare-quotes");
  expect(await screen.findByRole("heading", { name: "Compare quotes" })).toBeInTheDocument();
  expect(await screen.findByText(/Quote A \(Sample Lessor\) leaves about 6,880.00 a year less/)).toBeInTheDocument();
  expect(screen.getByTestId("lease-comparison-chart")).toBeInTheDocument();
  const chart = options[options.length - 1].current;
  expect(chart.legend.show).toBe(true); // two measures, so a legend
  expect(chart.series.map((s: { name: string }) => s.name)).toEqual(["Take-home given up", "Tax cut"]);
  expect(screen.getByText(/9,500.00 more than the modelled take-home for Keep current/)).toBeInTheDocument();
  expect(screen.getByText(/Shown for FY 2027-28, the first financial year/)).toBeInTheDocument();

  expect(screen.queryByRole("table", { name: "Figures for each option" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Show figures: for the comparison/ }));
  const table = await screen.findByRole("table", { name: "Figures for each option" });
  expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
    "Figure",
    "No lease",
    "Keep current",
    "Quote A (Sample Lessor)",
    "Quote B (Sample Financier)",
  ]);
  expect(within(table).getByText("Modelled take-home").closest("tr")).toHaveTextContent("83,120.00");
  const why = screen.getByRole("table", { name: "Where the figures for Quote A (Sample Lessor) come from" });
  expect(within(why).getByText("Pre-tax packaging").closest("tr")).toHaveTextContent("26 periods, 366 of 366 days");
  expect(within(why).getByText("Tax").closest("tr")).toHaveTextContent("From the Rule pack's figures");
});

test("choosing another year asks for it, puts it in the address and says what a year without tax tables lacks", async () => {
  const calls = backend({ default: full, "2027": noTables });
  const { router } = await renderAppAt("/income-streams/1/compare-quotes");
  const select = await screen.findByRole("combobox", { name: "Financial year" });
  expect(select).toHaveValue("2028");
  fireEvent.change(select, { target: { value: "2027" } });
  await waitFor(() => expect(router.state.location.search).toEqual({ year: 2027 }));
  expect(await screen.findAllByText(/holds no tax figures for FY 2026-27/)).not.toHaveLength(0);
  expect(screen.getByText(/FY 2026-27 has no tax tables yet/)).toBeInTheDocument();
  expect(screen.queryByTestId("lease-comparison-chart")).not.toBeInTheDocument();
  expect(screen.getByText(/is in force for 150 of 366 days/)).toBeInTheDocument();
  expect(calls.some((c) => c.endsWith("financial_year=2027") || c.includes("financial_year=2027"))).toBe(true);
  // the lines that need no tax tables still show behind Show figures
  fireEvent.click(screen.getByRole("button", { name: /Show figures: for the comparison/ }));
  const table = await screen.findByRole("table", { name: "Figures for each option" });
  expect(within(table).getByText("Pre-tax packaging").closest("tr")).toHaveTextContent("6,240.00");
  expect(within(table).getByText("Tax").closest("tr")).toHaveTextContent("—");
});

test("an unknown Salary says so and links back", async () => {
  backend({});
  await renderAppAt("/income-streams/99/compare-quotes");
  expect(await screen.findByRole("heading", { name: "Comparison not found" })).toBeInTheDocument();
});

test("the cost over the term leads: the cheapest quote first, with what makes it up", () => {
  expect(costHeadline(full)).toBe(
    "Quote A (Sample Lessor) costs the least over its term: about 45,520.00, which is 27,520.00 of take-home given up " +
      "(at FY 2027-28's figures, held for 1461 days) plus a 18,000.00 residual. Quote B (Sample Financier): about 55,990.00.",
  );
  expect(costTiles(full).map((t) => [t.name, t.cost, t.givenUp, t.residual, t.termDays])).toEqual([
    ["Quote A (Sample Lessor)", "45520.00", "27520.00", "18000.00", 1461],
    ["Quote B (Sample Financier)", "55990.00", "29490.00", "26500.00", 1096],
  ]);
  expect(costItems(full).map((i) => [i.name, i.givenUp, i.residual])).toEqual([
    ["Quote A (Sample Lessor)", "27520.00", "18000.00"],
    ["Quote B (Sample Financier)", "29490.00", "26500.00"],
  ]);
  // Nothing to say without quotes, a Salary, or any cost.
  expect(costHeadline({ ...full, options: [full.options[0]] })).toMatch(/no quotes/);
  expect(costHeadline(noTables)).toMatch(/cannot be worked out for FY 2026-27. FY 2026-27 is not a full year/);
  expect(costItems(noTables)).toEqual([]);
});

test("a missing note is stated once per line, naming what to capture", () => {
  expect(missingNotes(full)).toEqual([]);
  expect(missingNotes(noTables)).toEqual([
    "Not counted: the FBT figures for this year are not captured. Capture the FBT figures on Rule figures (FY 2027-28).",
  ]);
});

test("the tiles and the stacked bar lead, with the exclusions listed and the figures behind Show figures", async () => {
  backend({ default: full });
  await renderAppAt("/income-streams/1/compare-quotes");
  const tiles = await screen.findByTestId("cost-tiles");
  const [a, b] = within(tiles).getAllByTestId("stat-hero");
  expect(a).toHaveTextContent("45,520.00");
  expect(b).toHaveTextContent("55,990.00");
  expect(within(tiles).getByText("Quote A (Sample Lessor)")).toBeInTheDocument();
  expect(within(tiles).getAllByText("Residual")).toHaveLength(2);
  expect(within(tiles).getAllByText(/a stated figure due 2031-01-31, not a modelled cash flow/)).toHaveLength(2);
  // The cost card leads: its chart comes before the take-home comparison chart.
  const cost = screen.getByTestId("cost-term-chart");
  const diff = screen.getByTestId("lease-comparison-chart");
  expect(cost.compareDocumentPosition(diff) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const chart = options.find((o) => o.label.startsWith("Stacked bar chart of the cost over the term"))?.current;
  expect(chart.legend.show).toBe(true);
  expect(chart.series.map((s: { name: string }) => s.name)).toEqual(["Take-home given up", "Residual (a stated figure)"]);
  expect(chart.series[0].stack).toBe(chart.series[1].stack);
  expect(chart.series[0].data).toEqual([27520, 29490]);
  expect(chart.series[1].data).toEqual([18000, 26500]);
  expect(chart.series[1].label.formatter({ dataIndex: 0 })).toBe("45,520.00");
  expect(chart.yAxis.data).toEqual(["Quote A (Sample Lessor)", "Quote B (Sample Financier)"]);
  // What it leaves out is listed on the screen.
  const list = screen.getByTestId("cost-exclusions");
  expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(full.exclusions);
  // The interim note about the surcharge ignoring fringe benefits is gone.
  expect(screen.queryByText(/not included yet/)).not.toBeInTheDocument();
  expect(screen.queryByText(/ignores reportable/)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Show figures: for the cost over the term/ }));
  const table = await screen.findByRole("table", { name: "Cost over the term for each quote" });
  expect(within(table).getByText("Quote A (Sample Lessor)").closest("tr")).toHaveTextContent("1461");
  expect(within(table).getByText("Quote A (Sample Lessor)").closest("tr")).toHaveTextContent("2031-01-31");
  expect(screen.getAllByText(/Given up over the term plus the residual/).length).toBeGreaterThan(0);
});

test("the main figures table adds super, reportable fringe benefits, the residual and the cost", async () => {
  backend({ default: full });
  await renderAppAt("/income-streams/1/compare-quotes");
  await screen.findByTestId("cost-tiles");
  fireEvent.click(screen.getByRole("button", { name: /Show figures: for the comparison/ }));
  const table = await screen.findByRole("table", { name: "Figures for each option" });
  expect(within(table).getByText("Employer super (before contributions tax)").closest("tr")).toHaveTextContent("13,000.00");
  expect(within(table).getByText("Reportable fringe benefits").closest("tr")).toHaveTextContent("8,502.00");
  expect(within(table).getByText("Cost over the term").closest("tr")).toHaveTextContent("45,520.00");
});

test("a missing figure says what to capture on its own line, counts nothing, and a year with no full term shows why", async () => {
  backend({ default: noTables });
  await renderAppAt("/income-streams/1/compare-quotes");
  const tiles = await screen.findByTestId("cost-tiles");
  expect(within(tiles).getByText("Not available")).toBeInTheDocument();
  expect(within(tiles).getByText(/is not a full year in force for this quote/)).toBeInTheDocument();
  expect(within(tiles).getByText("Residual").closest("div")).toHaveTextContent("18,000.00"); // the residual still shows
  expect(screen.queryByTestId("cost-term-chart")).not.toBeInTheDocument();
  const note = screen.getByText(/Capture the FBT figures on Rule figures \(FY 2027-28\)/);
  expect(note.closest("[role=alert]")).toHaveTextContent("Open Rule figures");
  expect(screen.getByRole("link", { name: "Open Rule figures" })).toHaveAttribute("href", "/rule-figures");
});

test("a shortfall is stated with a warning", async () => {
  const warned = {
    ...full,
    options: full.options.map((o) =>
      o.key === "quote-11" ? { ...o, fringe_warnings: ["The contribution 3,640.00 is 4,360.00 less than the taxable value 8,000.00."] } : o,
    ),
  };
  backend({ default: warned });
  await renderAppAt("/income-streams/1/compare-quotes");
  expect(await screen.findByText(/is 4,360.00 less than the taxable value/)).toBeInTheDocument();
});

test("the toggle switches to year by year: a line chart with a gap and its reason, the table behind Show figures", async () => {
  backend({ default: full });
  const { router } = await renderAppAt("/income-streams/1/compare-quotes");
  expect(await screen.findByTestId("lease-comparison-chart")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "Year by year" }));
  await waitFor(() => expect(router.state.location.search).toEqual({ view: "years" }));
  expect(await screen.findByTestId("lease-years-chart")).toBeInTheDocument();
  expect(screen.queryByTestId("lease-comparison-chart")).not.toBeInTheDocument();
  const chart = options[options.length - 1].current;
  expect(chart.series[0].type).toBe("line");
  expect(chart.series[0].data.map((d: { value: number | null }) => d.value)).toEqual([null, 6880, null, 3100.5]); // a gap is a null, never filled
  expect(chart.series[0].data[3].incomplete).toBe(true); // the part-year is a hollow marker
  expect(screen.getByText(/In FY 2029-30, the latest year with figures, Quote A \(Sample Lessor\) gives up 3,100.50/)).toBeInTheDocument();
  // the reasons for the gaps sit below the chart; nothing is filled
  const gaps = screen.getByTestId("lease-years-gaps");
  expect(gaps).toHaveTextContent("FY 2026-27 (Quote A (Sample Lessor)): The Rule pack holds no tax figures for FY 2026-27.");
  expect(gaps).toHaveTextContent("FY 2028-29");
  expect(screen.getByTestId("lease-years-parts")).toHaveTextContent("in force 200 of 365 days");

  expect(screen.queryByRole("table", { name: "Take-home given up for each financial year" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Show figures: for each year/ }));
  const table = await screen.findByRole("table", { name: "Take-home given up for each financial year" });
  expect(within(table).getByText("FY 2027-28").closest("tr")).toHaveTextContent("6,880.00");
  expect(within(table).getByText("FY 2026-27").closest("tr")).toHaveTextContent("No figure");
  expect(within(table).getByText("FY 2029-30").closest("tr")).toHaveTextContent("200 of 365 days");

  fireEvent.click(screen.getByRole("radio", { name: "One year" }));
  expect(await screen.findByTestId("lease-comparison-chart")).toBeInTheDocument();
});
