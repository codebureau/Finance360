import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { comparisonHeadline, comparisonModel, gapText, partYearNotes, type LeaseComparison } from "@/lib/lease-comparison";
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
  figures: { pre: string; tax: string | null; post: string; home: string | null; given?: string | null; saved?: string | null },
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
    option("quote-11", "Quote A (Sample Lessor)", "quote", { pre: "6240.00", tax: "27000.00", post: "3640.00", home: "83120.00", given: "6880.00", saved: "3000.00" }),
    option("quote-12", "Quote B (Sample Financier)", "quote", { pre: "4030.00", tax: "28000.00", post: "7800.00", home: "80170.00", given: "9830.00", saved: "2000.00" }),
  ],
  common_gap: { baseline_name: "Keep current", entered_take_home: "91000.00", modelled_take_home: "81500.00", gap: "9500.00" },
};
const noTables: LeaseComparison = {
  ...full,
  financial_year: 2027,
  financial_year_label: "2026-27",
  tax_available: false,
  tax_note: "The Rule pack (au/test) holds no tax figures for FY 2026-27, and an estimate never uses another year's.",
  options: [
    option("no_lease", "No lease", "no_lease", { pre: "0.00", tax: null, post: "0.00", home: null }),
    option("quote-11", "Quote A (Sample Lessor)", "quote", { pre: "6240.00", tax: null, post: "3640.00", home: null }, 150),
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
  fireEvent.click(screen.getByRole("button", { name: /Show figures/ }));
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
  fireEvent.click(screen.getByRole("button", { name: /Show figures/ }));
  const table = await screen.findByRole("table", { name: "Figures for each option" });
  expect(within(table).getByText("Pre-tax packaging").closest("tr")).toHaveTextContent("6,240.00");
  expect(within(table).getByText("Tax").closest("tr")).toHaveTextContent("—");
});

test("an unknown Salary says so and links back", async () => {
  backend({});
  await renderAppAt("/income-streams/99/compare-quotes");
  expect(await screen.findByRole("heading", { name: "Comparison not found" })).toBeInTheDocument();
});
