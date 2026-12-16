import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { reconciles } from "@/lib/charts/build-up";
import type { IncomeStream } from "@/lib/income-streams";
import { payFlowHeadline, payFlowModel, residualTotal, termText, type Lease } from "@/lib/leases";
import type { Position } from "@/lib/position";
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

// Invented, as in the synthetic household: Alex's salary and the fixture's lease.
const alex: IncomeStream = {
  id: 1,
  name: "Alex salary (Sample Employer)",
  notes: null,
  type_key: "salary",
  type_label: "Salary",
  tax_kind: "employment",
  ownership: "sole",
  owners: [{ member_id: 1, member_name: "Alex Sample", share_bp: 10000 }],
  gross_annual: "120000.00",
  take_home_annual: "91000.00",
  start_on: null,
  start_event: null,
  end_on: null,
  end_event: "retirement",
  credit_category: "cash",
  sg_base: "after_packaging",
};
const lease: Lease = {
  id: 7,
  name: "Alex novated lease (Sample Lessor)",
  notes: null,
  kind_key: "novated_lease",
  status: "existing",
  member_id: 1,
  member_name: "Alex Sample",
  income_stream_id: 1,
  income_stream_name: alex.name,
  frequency: "fortnightly",
  payment: "423.08",
  pre_tax_portion: "192.31",
  post_tax_portion: "230.77",
  running_costs: "110.00",
  residual: "21500.00",
  taxable_value: "9000.00",
  start_on: "2024-11-25",
  end_on: "2028-11-24",
  warnings: [],
  flow: {
    gross: "4615.38",
    pre_tax: "192.31",
    tax_and_other: "692.30",
    post_tax: "230.77",
    take_home: "3500.00",
    consistent: true,
  },
  term: { state: "in_force", payments_total: 104, payments_left: 50, as_at: "2026-12-09" },
};

// Two invented quotes on the same Salary, as in the fixture: they differ in payment, split and term.
const quoteA: Lease = {
  ...lease,
  id: 11,
  name: "Quote A (Sample Lessor)",
  status: "quote",
  payment: "380.00",
  pre_tax_portion: "240.00",
  post_tax_portion: "140.00",
  running_costs: "95.00",
  residual: "18000.00",
  start_on: "2027-02-01",
  end_on: "2031-01-31",
  flow: { ...lease.flow, pre_tax: "240.00", tax_and_other: "644.61", post_tax: "140.00" },
  term: { state: "not_started", payments_total: 104, payments_left: 104, as_at: "2026-12-09" },
};
const quoteB: Lease = {
  ...quoteA,
  id: 12,
  name: "Quote B (Sample Financier)",
  payment: "455.00",
  pre_tax_portion: "155.00",
  post_tax_portion: "300.00",
  running_costs: null,
  residual: "26500.00",
  end_on: "2030-01-31",
  flow: { ...lease.flow, pre_tax: "155.00", tax_and_other: "559.61", post_tax: "300.00" },
};

test("the pay flow is a waterfall that reconciles to the cent and the headline names the figures", () => {
  const model = payFlowModel(lease);
  expect(model.steps.map((s) => s.name)).toEqual([
    "Pay before packaging",
    "Pre-tax packaging",
    "Tax and other",
    "Post-tax lease",
    "Take-home",
  ]);
  expect(reconciles(model)).toBe(true);
  expect(model.steps[1].amount).toBe("-192.31");
  expect(payFlowHeadline(lease)).toBe(
    "Of Alex's 4,615.38 a fortnight before packaging, 192.31 comes out before tax and 230.77 after it, leaving 3,500.00 take-home.",
  );
});

test("a take-home above pay less packaging still reconciles, drawn as a rise rather than hidden", () => {
  const odd = { ...lease, flow: { ...lease.flow, tax_and_other: "-10.00", take_home: "4202.30", consistent: false } };
  const model = payFlowModel(odd);
  expect(model.steps[2].amount).toBe("10.00");
  expect(reconciles(model)).toBe(true);
});

test("the remaining term is worded from the dates and the residuals add exactly", () => {
  expect(termText(lease)).toBe("About 50 fortnights left");
  expect(termText({ ...lease, term: { ...lease.term, payments_left: 1 } })).toBe("About 1 fortnight left");
  expect(termText({ ...lease, term: { ...lease.term, state: "ended", payments_left: 0 } })).toBe(
    "Ended on 24 November 2028",
  );
  expect(residualTotal([{ residual: "21500.10" }, { residual: "0.20" }])).toBe("21500.30");
});

type Call = { method: string; path: string; body?: Record<string, unknown> };

function fakeBackend(
  opts: {
    leases?: Lease[];
    quotes?: Lease[];
    save?: (body: Record<string, unknown>) => Response;
    acceptance?: { kind: string; message: string; lease_id: number | null }[];
  } = {},
) {
  const calls: Call[] = [];
  const leases = [...(opts.leases ?? [lease])];
  const quotes = [...(opts.quotes ?? [])];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const path = url.pathname;
      const text = ["POST", "PUT"].includes(request.method) ? await request.text() : "";
      const body = text ? JSON.parse(text) : undefined;
      calls.push({ method: request.method, path, body });
      if (path === "/api/income-streams/1") return json(alex);
      if (path === "/api/leases" && request.method === "GET") return json(leases);
      if (path === "/api/leases" && request.method === "POST")
        return opts.save ? opts.save(body ?? {}) : json({ ...lease, id: 8 }, 201);
      if (path === "/api/leases/7" && request.method === "PUT") return json({ ...lease, ...body });
      if (path === "/api/leases/7" && request.method === "DELETE") return new Response(null, { status: 204 });
      if (path === "/api/lease-quotes" && request.method === "GET") return json(quotes);
      if (path === "/api/lease-quotes" && request.method === "POST") return json({ ...quoteA, id: 12 }, 201);
      if (path === "/api/lease-quotes/11/acceptance") return json({ warnings: opts.acceptance ?? [] });
      if (path === "/api/lease-quotes/11/accept" && request.method === "POST") {
        const accepted = { ...quoteA, status: "existing" };
        quotes.splice(0, quotes.length, ...quotes.filter((q) => q.id !== 11));
        leases.push(accepted);
        return json({ lease: accepted, warnings: opts.acceptance ?? [] });
      }
      if (path === "/api/lease-quotes/11" && request.method === "DELETE") return new Response(null, { status: 204 });
      if (path === "/api/household")
        return json({
          name: "The Sample Household",
          time_zone: "Australia/Melbourne",
          members: [{ id: 1, name: "Alex Sample", date_of_birth: "1984-03-12" }],
        });
      if (path === "/api/position") {
        const none = {
          household: "0.00",
          joint: "0.00",
          members: [{ member_id: 1, sole: "0.00", joint_share: "0.00", total: "0.00" }],
        };
        const position: Position = {
          as_at: "2026-12-09",
          tag: null,
          members: [{ id: 1, name: "Alex Sample" }],
          tags: [],
          classes: [
            { class: "asset", figures: none, flagged: 0, categories: [] },
            { class: "liability", figures: none, flagged: 0, categories: [] },
          ],
          net: none,
          flagged: 0,
        } as Position;
        return json(position);
      }
      if (path === "/health") return json({ status: "ok" });
      return json({ message: "not mocked" }, 404);
    }),
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

test("the Salary's page leads with the lease headline and a one-period flow chart, figures behind a disclosure", async () => {
  fakeBackend();
  await renderAppAt("/income-streams/1");
  const chart = await screen.findByTestId("lease-pay-flow");
  expect(chart).toBeInTheDocument();
  expect(screen.getByText(/Of Alex's 4,615.38 a fortnight before packaging/)).toBeInTheDocument();
  // exact figures, the term and the residual are one click away, each with where it came from
  expect(screen.queryByRole("table", { name: /Figures for/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Show figures: Alex novated lease/ }));
  const table = await screen.findByRole("table", { name: "Figures for Alex novated lease (Sample Lessor)" });
  expect(within(table).getByText("Running costs (included in the payment)").closest("tr")).toHaveTextContent("110.00");
  expect(within(table).getByText(/Payments left/).closest("tr")).toHaveTextContent("About 50 fortnights left of 104");
  expect(within(table).getByText(/Residual due 24 November 2028/).closest("tr")).toHaveTextContent("21,500.00");
  expect(within(table).getByText("Tax and other deductions").closest("tr")).toHaveTextContent("Not a tax calculation");
});

test("a lease whose split disagrees shows its warning in the card, not a rejection", async () => {
  fakeBackend({ leases: [{ ...lease, warnings: ["The portions add up to 10.00 less than the payment."] }] });
  await renderAppAt("/income-streams/1");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("10.00 less than the payment");
});

test("a lease is stated in a sheet and sent as exact decimal text", async () => {
  const calls = fakeBackend({ leases: [] });
  await renderAppAt("/income-streams/1");
  fireEvent.click(await screen.findByRole("button", { name: "Add novated lease" }));
  const form = await screen.findByRole("form", { name: "New lease" });
  const field = (label: RegExp) => within(form).getByLabelText(label);
  fireEvent.change(field(/^Name/), { target: { value: "Alex novated lease (Sample Lessor)" } });
  fireEvent.change(field(/^Lease payment/), { target: { value: "423.08" } });
  fireEvent.change(field(/^Pre-tax portion/), { target: { value: "192.31" } });
  fireEvent.change(field(/^Post-tax portion/), { target: { value: "230.77" } });
  fireEvent.change(field(/^Residual/), { target: { value: "21500.00" } });
  fireEvent.change(field(/^Starts/), { target: { value: "2024-11-25" } });
  fireEvent.change(field(/^Ends/), { target: { value: "2028-11-24" } });
  fireEvent.click(within(form).getByRole("button", { name: "Create lease" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")).toBeDefined());
  expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
    income_stream_id: 1,
    frequency: "fortnightly",
    payment: "423.08",
    pre_tax_portion: "192.31",
    post_tax_portion: "230.77",
    running_costs: null,
    residual: "21500.00",
    taxable_value: null,
    start_on: "2024-11-25",
    end_on: "2028-11-24",
  });
});

test("deleting a lease is confirmed in a dialog that names it", async () => {
  const calls = fakeBackend();
  await renderAppAt("/income-streams/1");
  fireEvent.keyDown(await screen.findByRole("button", { name: /More actions for Alex novated lease/ }), {
    key: "Enter",
  });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Delete lease" }));
  const dialog = await screen.findByRole("alertdialog");
  expect(dialog).toHaveTextContent("Delete Alex novated lease (Sample Lessor)?");
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete lease" }));
  await waitFor(() => expect(calls.find((c) => c.method === "DELETE")?.path).toBe("/api/leases/7"));
});

test("the Position shows the residual as a stated, dated commitment beside it, and nothing without a lease", async () => {
  fakeBackend();
  await renderAppAt("/position");
  const note = await screen.findByTestId("lease-commitments");
  expect(note).toHaveTextContent("Stated commitments: lease residual");
  expect(note).toHaveTextContent("21,500.00");
  expect(note).toHaveTextContent("due 24 November 2028");
  expect(note).toHaveTextContent("not an Account");
  expect(within(note).getByRole("link", { name: lease.name })).toHaveAttribute("href", "/income-streams/1");
});

test("the Position has no commitment note while there is no lease", async () => {
  fakeBackend({ leases: [] });
  await renderAppAt("/position");
  await screen.findByRole("heading", { name: "Position" });
  await waitFor(() => expect(screen.queryByTestId("lease-commitments")).not.toBeInTheDocument());
});

test("the Salary's Lease quotes each lead with a Quote badge and a pay-flow chart, figures behind a disclosure", async () => {
  fakeBackend({ quotes: [quoteA, quoteB] });
  await renderAppAt("/income-streams/1");
  const section = await screen.findByRole("region", { name: "Lease quotes" });
  expect(await within(section).findAllByTestId("lease-quote-pay-flow")).toHaveLength(2);
  expect(within(section).getAllByText("Quote")).toHaveLength(2);
  expect(within(section).getByText(/240.00 comes out before tax/)).toBeInTheDocument();
  expect(within(section).queryByRole("table")).not.toBeInTheDocument();
  fireEvent.click(within(section).getByRole("button", { name: /Show figures: Quote A/ }));
  const table = await within(section).findByRole("table", { name: "Figures for Quote A (Sample Lessor)" });
  expect(within(table).getByText(/Residual due 31 January 2031/).closest("tr")).toHaveTextContent("18,000.00");
  expect(within(table).getByText("Pre-tax packaging").closest("tr")).toHaveTextContent("Entered on this quote");
  // the existing lease card is unchanged and stays a separate section
  expect(screen.getAllByTestId("lease-pay-flow")).toHaveLength(1);
});

test("a quote is stated in a sheet and sent to the quote route, not the lease route", async () => {
  const calls = fakeBackend({ quotes: [] });
  await renderAppAt("/income-streams/1");
  const section = await screen.findByRole("region", { name: "Lease quotes" });
  fireEvent.click(await within(section).findByRole("button", { name: "Add a quote" }));
  const form = await screen.findByRole("form", { name: "New lease quote" });
  const field = (label: RegExp) => within(form).getByLabelText(label);
  fireEvent.change(field(/^Name/), { target: { value: "Quote A (Sample Lessor)" } });
  fireEvent.change(field(/^Lease payment/), { target: { value: "380.00" } });
  fireEvent.change(field(/^Pre-tax portion/), { target: { value: "240.00" } });
  fireEvent.change(field(/^Post-tax portion/), { target: { value: "140.00" } });
  fireEvent.change(field(/^Residual/), { target: { value: "18000.00" } });
  fireEvent.change(field(/^Starts/), { target: { value: "2027-02-01" } });
  fireEvent.change(field(/^Ends/), { target: { value: "2031-01-31" } });
  fireEvent.click(within(form).getByRole("button", { name: "Create quote" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")).toBeDefined());
  const post = calls.find((c) => c.method === "POST");
  expect(post?.path).toBe("/api/lease-quotes");
  expect(post?.body).toMatchObject({ income_stream_id: 1, payment: "380.00", residual: "18000.00" });
});

test("deleting a quote is confirmed in a dialog that names it and goes to the quote route", async () => {
  const calls = fakeBackend({ quotes: [quoteA] });
  await renderAppAt("/income-streams/1");
  fireEvent.keyDown(await screen.findByRole("button", { name: /More actions for Quote A/ }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Delete quote" }));
  const dialog = await screen.findByRole("alertdialog");
  expect(dialog).toHaveTextContent("Delete Quote A (Sample Lessor)?");
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete quote" }));
  await waitFor(() => expect(calls.find((c) => c.method === "DELETE")?.path).toBe("/api/lease-quotes/11"));
});

test("with no quote the section says so and offers to add one", async () => {
  fakeBackend({ quotes: [] });
  await renderAppAt("/income-streams/1");
  const section = await screen.findByRole("region", { name: "Lease quotes" });
  expect(await within(section).findByText(/No quotes on this Salary/)).toBeInTheDocument();
  // nothing to compare yet, so no link to the comparison
  expect(within(section).queryByRole("link", { name: "Compare quotes" })).not.toBeInTheDocument();
});

test("with quotes the section links to the comparison, a child screen of the Salary", async () => {
  fakeBackend({ quotes: [quoteA, quoteB] });
  await renderAppAt("/income-streams/1");
  const section = await screen.findByRole("region", { name: "Lease quotes" });
  const link = await within(section).findByRole("link", { name: "Compare quotes" });
  expect(link).toHaveAttribute("href", "/income-streams/1/compare-quotes");
});

test("accepting a quote is confirmed: it lists what will count, from the start date, and moves the card", async () => {
  const calls = fakeBackend({ quotes: [quoteA, quoteB] });
  await renderAppAt("/income-streams/1");
  const quotes = await screen.findByRole("region", { name: "Lease quotes" });
  fireEvent.click((await within(quotes).findAllByRole("button", { name: "Accept this quote" }))[0]);
  const dialog = await screen.findByRole("alertdialog");
  expect(dialog).toHaveTextContent("Accept Quote A (Sample Lessor) as your lease?");
  expect(dialog).toHaveTextContent("From 1 February 2027 it will count in");
  for (const what of ["Tax estimate", "Income reconciliation", "Position", "projection"]) {
    expect(dialog).toHaveTextContent(what);
  }
  expect(dialog).toHaveTextContent("18,000.00");
  expect(dialog).toHaveTextContent("Your current lease is not changed or ended");
  expect(calls.some((c) => c.path.endsWith("/accept"))).toBe(false); // asking writes nothing
  fireEvent.click(within(dialog).getByRole("button", { name: "Accept quote" }));
  await waitFor(() => expect(calls.find((c) => c.path === "/api/lease-quotes/11/accept")?.method).toBe("POST"));
  // the quote leaves Lease quotes and joins the Leases; the other quote stays
  const leases = screen.getByRole("region", { name: "Novated leases" });
  expect(await within(leases).findByText("Quote A (Sample Lessor)")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "Lease quotes" })).queryByText("Quote A (Sample Lessor)")).toBeNull();
  expect(within(screen.getByRole("region", { name: "Lease quotes" })).getByText("Quote B (Sample Financier)")).toBeInTheDocument();
  expect(within(leases).getByText("Alex novated lease (Sample Lessor)")).toBeInTheDocument();
  // nothing was sent to the current lease
  expect(calls.filter((c) => c.path === "/api/leases/7" && c.method !== "GET")).toEqual([]);
});

test("an overlap warns in the dialog with a link to the Lease, and accepting is still offered", async () => {
  fakeBackend({
    quotes: [quoteA],
    acceptance: [
      {
        kind: "overlap",
        message: "Its dates overlap 'Alex novated lease (Sample Lessor)' on the same Salary.",
        lease_id: 7,
      },
      { kind: "no_start", message: "This quote has no start date.", lease_id: null },
    ],
  });
  await renderAppAt("/income-streams/1");
  fireEvent.click(await screen.findByRole("button", { name: "Accept this quote" }));
  const dialog = await screen.findByRole("alertdialog");
  const alerts = await within(dialog).findAllByRole("alert");
  expect(alerts).toHaveLength(2);
  expect(alerts[0]).toHaveTextContent("Its dates overlap 'Alex novated lease (Sample Lessor)'");
  const link = within(alerts[0]).getByRole("link", { name: "Edit that lease's end date" });
  expect(link).toHaveAttribute("href", "/income-streams/1");
  expect(within(alerts[1]).queryByRole("link")).toBeNull(); // the no-start warning has no Lease to edit
  expect(within(dialog).getByRole("button", { name: "Accept quote" })).toBeEnabled();
});

test("cancelling the acceptance sends nothing and an existing lease has no accept button", async () => {
  const calls = fakeBackend({ quotes: [quoteA] });
  await renderAppAt("/income-streams/1");
  fireEvent.click(await screen.findByRole("button", { name: "Accept this quote" }));
  fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  expect(screen.getAllByRole("button", { name: "Accept this quote" })).toHaveLength(1);
});
