import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { shortPercent } from "@/lib/tax";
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

// Invented figures. The first Member has a positive gap, the second a negative one.
const slice = (key: string, name: string, amount: string, share_percent: string | null) => ({
  key,
  name,
  amount,
  share_percent,
});
const alex = {
  member_id: 1,
  name: "Alex Sample",
  gross_pay: "100000.00",
  pre_tax_packaging: "0.00",
  total_pay: "100000.00",
  employer_super: "12000.00",
  package: "112000.00",
  slices: [
    slice("tax", "Tax withheld (includes Medicare levy)", "24000.00", "21.4286"),
    slice("super", "Super", "12000.00", "10.7143"),
    slice("lease", "Novated lease costs", "5000.00", "4.4643"),
    slice("other", "Other deductions", "1000.00", "0.8929"),
    slice("take_home", "Take-home", "69000.00", "61.6071"),
    slice("unreconciled", "Unreconciled", "1000.00", "0.8928"),
  ],
  unreconciled: "1000.00",
  reportable_fringe_benefits: "8000.00",
  super_insurance_premiums: "600.00",
  take_home_worked_out: "0.00",
};
const jordan = {
  member_id: 2,
  name: "Jordan Sample",
  gross_pay: "50000.00",
  pre_tax_packaging: "0.00",
  total_pay: "50000.00",
  employer_super: "6000.00",
  package: "56000.00",
  slices: [
    slice("tax", "Tax withheld (includes Medicare levy)", "9000.00", "16.0714"),
    slice("super", "Super", "6000.00", "10.7143"),
    slice("lease", "Novated lease costs", "0.00", "0"),
    slice("other", "Other deductions", "0.00", "0"),
    slice("take_home", "Take-home", "41500.00", "73.2143"),
  ],
  unreconciled: "-500.00",
  reportable_fringe_benefits: "0.00",
  super_insurance_premiums: "0.00",
  take_home_worked_out: "0.00",
};

function fakeBackend(members: unknown[], modelled: unknown[] = [], fringe: unknown[] = []) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/tax/income-reconciliation") {
        return json({
          financial_year: 2097,
          financial_year_label: "2096-97",
          members,
          household: members.length ? { ...alex, member_id: null, name: "Household" } : null,
          modelled,
          fringe,
        });
      }
      if (path === "/api/tax/setup") return json({ rule_pack_version: "x", years: [], sections: [], labels: [] });
      if (path === "/health") return json({ status: "ok" });
      return json({ message: "not mocked" }, 404);
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

const openFigures = (card: HTMLElement) => fireEvent.click(within(card).getByRole("button", { name: /Show figures/ }));

test("each Member's card leads with a headline and a stacked bar; the table is behind Show figures", async () => {
  fakeBackend([alex, jordan]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Alex Sample");
  expect(within(card).getByText(/Take-home is 61\.6% of the package; tax withheld is the next largest\./)).toBeInTheDocument();
  expect(await within(card).findByTestId("mock-echart")).toHaveAccessibleName(/Stacked bar chart/);
  expect(within(card).queryByRole("table")).not.toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button", { name: /Show figures/ }));
  const table = within(card).getByRole("table");
  expect(within(table).getByRole("row", { name: /Take-home/ })).toHaveTextContent("61.6%");
  expect(within(table).getByTestId("unreconciled")).toHaveTextContent("1,000.00");
  expect(within(card).getByText("Total package (100%)")).toBeInTheDocument();
});

test("take-home worked out from the statements that state no net pay says so, whole or in part", async () => {
  // Alex states none: all of take-home is worked out, and nothing is Unreconciled. Jordan states some.
  const worked = { ...alex, slices: alex.slices.filter((s) => s.key !== "unreconciled"), unreconciled: "0.00", take_home_worked_out: "69000.00" };
  const mixed = { ...jordan, take_home_worked_out: "30000.00" };
  fakeBackend([worked, mixed]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const alexCard = await screen.findByLabelText("Income reconciliation for Alex Sample");
  openFigures(alexCard);
  expect(within(alexCard).getByTestId("take-home-worked-out")).toHaveTextContent(/^Worked out, not stated$/);
  expect(within(alexCard).getByTestId("unreconciled")).toHaveTextContent("0.00");
  const jordanCard = screen.getByLabelText("Income reconciliation for Jordan Sample");
  openFigures(jordanCard);
  expect(within(jordanCard).getByTestId("take-home-worked-out")).toHaveTextContent("Includes 30,000.00 worked out, not stated");
});

test("a Member whose statements all state net pay shows no worked-out note", async () => {
  fakeBackend([alex]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Alex Sample");
  openFigures(card);
  expect(within(card).queryByTestId("take-home-worked-out")).not.toBeInTheDocument();
});

test("reportable fringe benefits and super insurance premiums are beside and under the chart, not slices", async () => {
  fakeBackend([alex]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Alex Sample");
  expect(within(card).getByText("Reportable fringe benefits").parentElement).toHaveTextContent("8,000.00");
  openFigures(card);
  expect(within(within(card).getByRole("table")).queryByText(/fringe/i)).not.toBeInTheDocument();
  expect(within(card).getByTestId("insurance-note")).toHaveTextContent("600.00");
  expect(within(within(card).getByRole("table")).queryByText(/insurance/i)).not.toBeInTheDocument();
});

test("a negative Unreconciled is shown, signed, as a note: not a slice, and the chart still draws", async () => {
  fakeBackend([jordan, alex]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Jordan Sample");
  expect(within(card).getByTestId("negative-note")).toHaveTextContent("-500.00");
  const bar = options.filter((o) => /Jordan Sample/.test(o.label)).at(-1)!.current;
  // tax, super, take-home: no segment for the negative gap
  expect(bar.series.map((x: { name: string }) => x.name)).toEqual(["Tax withheld", "Super", "Take-home"]);
  openFigures(card);
  const row = within(card).getByTestId("unreconciled");
  expect(row).toHaveTextContent("-500.00");
  expect(row).toHaveTextContent("Not drawn");
});

test("the Household is shown after the Members when there are several", async () => {
  fakeBackend([alex, jordan]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  expect(await screen.findByLabelText("Income reconciliation for Household")).toBeInTheDocument();
});

test("a year with no income statement says so", async () => {
  fakeBackend([]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  expect(await screen.findByTestId("reconciliation-empty")).toHaveTextContent("FY 2096-97");
});

test("a positive Unreconciled is drawn as its own segment, last, and a part with nothing is not", async () => {
  fakeBackend([alex]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  await screen.findByLabelText("Income reconciliation for Alex Sample");
  const bar = options.filter((o) => /Alex Sample/.test(o.label)).at(-1)!.current;
  expect(bar.series.map((x: { name: string }) => x.name)).toEqual([
    "Tax withheld",
    "Super",
    "Post-tax lease costs",
    "Other deductions",
    "Take-home",
    "Unreconciled",
  ]);
});

test("a Member whose figures are all nil shows a note, not an empty chart", async () => {
  const empty = { ...alex, gross_pay: "0.00", employer_super: "0.00", package: "0.00", unreconciled: "0.00", slices: alex.slices.map((s) => ({ ...s, amount: "0.00" })), reportable_fringe_benefits: "0.00", super_insurance_premiums: "0.00" };
  fakeBackend([empty]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Alex Sample");
  expect(within(card).getByText("No figures on the income statements.")).toBeInTheDocument();
  expect(within(card).queryByTestId("mock-echart")).not.toBeInTheDocument();
});

test("shortPercent shows one decimal place", () => {
  expect(shortPercent("21.4286")).toBe("21.4%");
  expect(shortPercent(null)).toBe("");
});

test("every card starts on the stacked bar, each with its own chart-type switch", async () => {
  fakeBackend([alex, jordan]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  await screen.findByLabelText("Income reconciliation for Household");
  const charts = await screen.findAllByTestId("share-chart");
  expect(charts).toHaveLength(3);
  charts.forEach((c) => expect(c).toHaveAttribute("data-form", "stacked-bar"));
  // One radio group per card: all three show "Stacked bar" selected.
  const selected = screen.getAllByRole("radio", { name: "Stacked bar" });
  expect(selected).toHaveLength(3);
  selected.forEach((r) => expect(r).toBeChecked());
});

const packaged = {
  ...alex,
  gross_pay: "120000.00",
  pre_tax_packaging: "5000.00",
  total_pay: "125000.00",
  employer_super: "14400.00",
  package: "139400.00",
  slices: [
    slice("tax", "Tax withheld (includes Medicare levy)", "28500.00", "20.4448"),
    slice("super", "Super", "14400.00", "10.3299"),
    slice("packaging", "Pre-tax packaging", "5000.00", "3.5868"),
    slice("lease", "Novated lease costs (post-tax)", "6000.00", "4.3041"),
    slice("other", "Other deductions", "1200.00", "0.8608"),
    slice("take_home", "Take-home", "84100.00", "60.3299"),
    slice("unreconciled", "Unreconciled", "200.00", "0.1435"),
  ],
  unreconciled: "200.00",
};

test("a packaged Member's card adds total pay before packaging, a packaging slice and an Unreconciled tile", async () => {
  fakeBackend([packaged]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByLabelText("Income reconciliation for Alex Sample");
  expect(within(card).getByRole("region", { name: "Unreconciled" })).toHaveTextContent("200.00");
  openFigures(card);
  expect(within(card).getByTestId("total-pay")).toHaveTextContent("125,000.00");
  const table = within(card).getByRole("table");
  expect(within(table).getByRole("row", { name: /Pre-tax packaging/ })).toHaveTextContent("5,000.00");
  expect(within(table).getByRole("row", { name: /Novated lease costs \(post-tax\)/ })).toHaveTextContent("6,000.00");
});

const modelled = {
  member_id: 1,
  name: "Alex Sample",
  total_pay: "120000.00",
  pre_tax_packaging: "5000.06",
  taxable_salary: "114999.94",
  tax: "27588.00",
  tax_note: "",
  post_tax_lease: "6000.02",
  take_home: "81411.92",
  entered_take_home: "91000.00",
  net_pay_received: "84100.00",
  unreconciled_vs_entered: "9588.08",
  unreconciled_vs_received: "2688.08",
};

test("a leased Salary shows its modelled take-home with both differences, signed, and the figures behind a disclosure", async () => {
  fakeBackend([packaged], [modelled]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByTestId("modelled-pay");
  expect(within(card).getByText(/lease model works out take-home of \$?81,411\.92/)).toBeInTheDocument();
  expect(within(card).getByRole("region", { name: "Unreconciled against net pay received" })).toHaveTextContent("2,688.08");
  expect(within(card).getByRole("region", { name: "Unreconciled against entered take-home" })).toHaveTextContent("9,588.08");
  expect(within(card).queryByRole("table")).not.toBeInTheDocument();
  openFigures(card);
  expect(within(within(card).getByRole("table")).getByRole("row", { name: /Tax \(modelled\)/ })).toHaveTextContent("27,588.00");
});

test("where tax cannot be worked out the card says why and compares nothing", async () => {
  fakeBackend([], [{ ...modelled, tax: null, tax_note: "There is no Rule pack for tax.", take_home: null, unreconciled_vs_entered: null, unreconciled_vs_received: null, net_pay_received: null }]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByTestId("modelled-pay");
  expect(within(card).getByTestId("modelled-pay-no-tax")).toHaveTextContent("There is no Rule pack for tax.");
  expect(within(card).queryByTestId("modelled-pay-chart")).not.toBeInTheDocument();
  expect(within(card).getAllByText("Nothing to compare")).toHaveLength(2);
});

// The reportable fringe benefits of a Member with a lease in force (issue #14). Invented figures.
const figure = (key: string, name: string, value: string) => ({
  key,
  name,
  financial_year: 2097,
  financial_year_label: "2096-97",
  value,
  source: "ATO, Fringe benefits tax: reportable fringe benefits",
  url: "https://example.com/invented-fbt-rates",
  url_confirmed: true,
  retrieved: "2097-01-01",
  provisional: false,
  provisional_note: null,
  rule_pack_version: "au/test",
  origin: "captured",
  capture_id: 1,
  quote: "INVENTED for the test.",
  captured_by: "owner",
  captured_at: "2097-01-02T00:00:00",
  shipped_value: null,
  method: "typed",
});
const warning =
  "The contribution $6,000.02 is $2,999.98 less than the taxable value $9,000.00 for 'Sample lease'. The shortfall is stated here and never adjusted; it is reported only when the total is above the reporting threshold.";
const fringe = {
  member_id: 1,
  name: "Alex Sample",
  source: "lease_derived",
  amount: "5849.96",
  recorded: null,
  note: "",
  warnings: [warning],
  figures: [figure("tax.fbt.gross_up_rate", "FBT gross-up rate", "19500"), figure("tax.fbt.reporting_threshold", "FBT reporting threshold", "1500.00 a year")],
  prediction: {
    fbt_year_start: "2096-04-01",
    fbt_year_end: "2097-03-31",
    leases: [
      {
        name: "Sample lease",
        days: 365,
        year_days: 365,
        annual_taxable_value: "9000.00",
        taxable_value: "9000.00",
        contribution: "6000.02",
        shortfall: "2999.98",
        note: "",
        warning,
      },
    ],
    taxable_after_contribution: "2999.98",
    threshold: "1500.00",
    below_threshold: false,
    gross_up_rate: "1.9500",
    amount: "5849.96",
  },
};

test("the reportable fringe benefits are a stat tile with the shortfall warning and a why-this-figure disclosure", async () => {
  fakeBackend([], [], [fringe]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByTestId("fringe-benefit");
  expect(within(card).getByTestId("stat-hero")).toHaveTextContent("5,849.96");
  expect(within(card).getByTestId("fringe-source")).toHaveTextContent("Lease-derived");
  expect(within(card).getByTestId("fringe-warning")).toHaveTextContent("never adjusted");
  expect(within(card).queryByRole("table")).not.toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button", { name: /Show why this figure/ }));
  const table = within(card).getByRole("table");
  expect(within(table).getByRole("row", { name: /Employee contribution/ })).toHaveTextContent("6,000.02");
  expect(within(table).getByRole("row", { name: /^Shortfall.*never below nil/ })).toHaveTextContent("2,999.98");
  expect(within(table).getByRole("row", { name: /Gross-up rate/ })).toHaveTextContent("1.9500");
  expect(within(card).getByText("FBT gross-up rate")).toBeInTheDocument();
  expect(within(card).getAllByText(/INVENTED for the test/)).toHaveLength(2);
});

test("a Record's figure is the one in use and the lease's is shown beside it", async () => {
  fakeBackend([], [], [{ ...fringe, source: "record", amount: "9000.00", recorded: "9000.00", note: "An income statement is recorded for this Member and year." }]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByTestId("fringe-benefit");
  expect(within(card).getByTestId("stat-hero")).toHaveTextContent("9,000.00");
  expect(within(card).getByTestId("fringe-source")).toHaveTextContent("From the income statement");
  expect(within(card).getByRole("region", { name: /reportable fringe benefits/ })).toHaveTextContent("5,849.96");
});

test("without the FBT figures nothing is worked out and the card links to Rule figures", async () => {
  fakeBackend([], [], [{ ...fringe, source: "not_captured", amount: null, prediction: null, warnings: [], figures: [], note: "Capture the FBT figures on Rule figures (FY 2096-97)." }]);
  await renderAppAt("/tax/reconciliation?fy=2097");
  const card = await screen.findByTestId("fringe-benefit");
  expect(within(card).getByTestId("stat-hero")).toHaveTextContent("Not worked out");
  expect(within(card).getByTestId("fringe-source")).toHaveTextContent("Not worked out");
  expect(within(card).getByRole("link", { name: "Capture the FBT figures" })).toHaveAttribute("href", expect.stringContaining("/rule-figures"));
  expect(within(card).queryByRole("button", { name: /why this figure/ })).not.toBeInTheDocument();
});
