import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Reading } from "@/lib/documents";
import type { IncomeStream } from "@/lib/income-streams";
import type { Lease } from "@/lib/leases";
import { renderAppAt } from "@/test-utils";

// jsdom has no canvas: stand in for the ECharts host.
vi.mock("@/components/echart", () => ({
  default: ({ label }: { label: string }) => <div data-testid="mock-echart" role="img" aria-label={label} />,
}));

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

// Invented, as in the synthetic household.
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
  flow: { gross: "4615.38", pre_tax: "192.31", tax_and_other: "692.30", post_tax: "230.77", take_home: "3500.00", consistent: true },
  term: { state: "in_force", payments_total: 104, payments_left: 50, as_at: "2026-12-09" },
};

const found = (key: string, kind: string, value: string) => ({ key, kind, value, page: 1, how: "read", parts: [] });
/** The quote fixture's Reading: what the shipped profile gives for the synthetic quote PDF. */
const quoteReading = (frequency = "Fortnightly"): Reading => ({
  outcome: "ok",
  profile_key: "novated-lease-schedule",
  profile_version: 1,
  found: [
    found("frequency", "text", frequency),
    found("payment", "money", "380.00"),
    found("pre_tax_portion", "money", "240.00"),
    found("post_tax_portion", "money", "140.00"),
    found("running_costs", "money", "95.00"),
    found("residual", "money", "18000.00"),
    found("taxable_value", "money", "8000.00"),
    found("start_on", "date", "2027-02-01"),
    found("end_on", "date", "2031-01-31"),
  ],
  not_found: [],
  checks: [],
  tables: [],
});
const unrecognised: Reading = { ...quoteReading(), outcome: "unrecognised", found: [] };

type Call = { method: string; path: string; body?: Record<string, unknown>; bytes?: number };

function backend(reading: Reading) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const path = url.pathname;
      const call: Call = { method: request.method, path };
      if (path === "/api/documents/read") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        calls.push(call);
        return json(reading);
      }
      if (path === "/api/library/documents" && request.method === "POST") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        calls.push(call);
        return json(
          {
            document: {
              id: 5,
              file_name: "quote.pdf",
              media_type: "application/pdf",
              size_bytes: 9,
              sha256: "a".repeat(64),
              added_at: "2026-12-17T00:00:00Z",
              text_status: "extracted",
              link_count: 0,
            },
            already_in_library: false,
          },
          201,
        );
      }
      if (path === "/api/library/links" && request.method === "POST") {
        call.body = (await request.json()) as Record<string, unknown>;
        calls.push(call);
        return json({ id: 9, document_id: 5, target_kind: "obligation", target_id: 12 }, 201);
      }
      if (path === "/api/library/links") return json([]);
      const text = ["POST", "PUT"].includes(request.method) ? await request.text() : "";
      call.body = text ? JSON.parse(text) : undefined;
      calls.push(call);
      if (path === "/api/income-streams/1") return json(alex);
      if (path === "/api/leases" && request.method === "GET") return json([lease]);
      if (path === "/api/leases/7" && request.method === "PUT") return json({ ...lease, ...call.body });
      if (path === "/api/lease-quotes" && request.method === "GET") return json([]);
      if (path === "/api/lease-quotes" && request.method === "POST") return json({ ...lease, status: "quote", id: 12 }, 201);
      if (path === "/api/household")
        return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [{ id: 1, name: "Alex Sample", date_of_birth: "1984-03-12" }] });
      if (path === "/health") return json({ status: "ok" });
      return json({ message: "not mocked" }, 404);
    }),
  );
  return calls;
}

// jsdom has no object URLs.
beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:invented-1");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

const PDF = () => new File(["%PDF-1.4 invented"], "quote.pdf", { type: "application/pdf" });
const writes = (calls: Call[]) => calls.filter((c) => ["POST", "PUT"].includes(c.method) && c.path !== "/api/documents/read");

async function openQuoteForm() {
  await renderAppAt("/income-streams/1");
  const section = await screen.findByRole("region", { name: "Lease quotes" });
  fireEvent.click(await within(section).findByRole("button", { name: "Add a quote" }));
  return screen.findByRole("form", { name: "New lease quote" });
}

async function readPdf(form: HTMLElement) {
  fireEvent.change(within(form).getByLabelText("Choose the lease or quote PDF"), { target: { files: [PDF()] } });
  await within(form).findByTestId("reading-summary");
}

const field = (form: HTMLElement, label: RegExp) => within(form).getByLabelText(label) as HTMLInputElement;

test("reading a quote fills the form with a page mark on each figure and saves nothing yet", async () => {
  const calls = backend(quoteReading());
  const form = await openQuoteForm();
  await readPdf(form);
  expect(within(form).getByTestId("reading-summary")).toHaveTextContent("Read 9 figures from the PDF. Nothing is left to type.");
  expect(field(form, /^Lease payment/).value).toBe("380.00");
  expect(field(form, /^Pre-tax portion/).value).toBe("240.00");
  expect(field(form, /^Post-tax portion/).value).toBe("140.00");
  expect(field(form, /^Running costs/).value).toBe("95.00");
  expect(field(form, /^Residual/).value).toBe("18000.00");
  expect(field(form, /^Taxable value/).value).toBe("8000.00");
  expect(field(form, /^Starts/).value).toBe("2027-02-01");
  expect(field(form, /^Ends/).value).toBe("2031-01-31");
  expect((within(form).getByLabelText(/^Pay period/) as HTMLSelectElement).value).toBe("fortnightly");
  // each of the nine figures says where it came from
  expect(within(form).getAllByText("Read from the PDF")).toHaveLength(9);
  expect(within(form).getAllByText("page 1")).toHaveLength(9);
  // the PDF sits beside the form, and nothing was stored or sent anywhere but the read
  expect(screen.getByTitle("The lease or quote PDF")).toBeInTheDocument();
  expect(calls.filter((c) => c.path === "/api/documents/read")).toHaveLength(1);
  expect(writes(calls)).toEqual([]);
});

test("saving the quote files the PDF in the Library and links it to the saved quote", async () => {
  const calls = backend(quoteReading());
  const form = await openQuoteForm();
  await readPdf(form);
  fireEvent.change(field(form, /^Name/), { target: { value: "Quote C (Sample Lessor)" } });
  fireEvent.change(field(form, /^Residual/), { target: { value: "17500.00" } }); // the owner edits one
  expect(within(form).getAllByText("Read from the PDF")).toHaveLength(8); // and it is no longer "read"
  fireEvent.click(within(form).getByRole("button", { name: "Create quote" }));
  await waitFor(() => expect(calls.find((c) => c.path === "/api/library/links" && c.method === "POST")).toBeDefined());
  const order = writes(calls).map((c) => `${c.method} ${c.path}`);
  expect(order).toEqual(["POST /api/lease-quotes", "POST /api/library/documents", "POST /api/library/links"]);
  expect(calls.find((c) => c.path === "/api/lease-quotes" && c.method === "POST")?.body).toMatchObject({
    income_stream_id: 1,
    frequency: "fortnightly",
    payment: "380.00",
    pre_tax_portion: "240.00",
    post_tax_portion: "140.00",
    residual: "17500.00",
    start_on: "2027-02-01",
    end_on: "2031-01-31",
  });
  expect(calls.find((c) => c.path === "/api/library/links")?.body).toEqual({
    document_id: 5,
    target_kind: "obligation",
    target_id: 12,
  });
});

test("a pay period the form does not know is left for the owner to choose, never guessed", async () => {
  const calls = backend(quoteReading("Bi-weekly"));
  const form = await openQuoteForm();
  await readPdf(form);
  const period = within(form).getByLabelText(/^Pay period/) as HTMLSelectElement;
  expect(period.value).toBe("");
  expect(within(form).getByText(/The PDF says .Bi-weekly., which is not weekly, fortnightly or monthly/)).toBeInTheDocument();
  expect(within(form).getByTestId("reading-summary")).toHaveTextContent("Left to type: Pay period.");
  expect(field(form, /^Lease payment/).value).toBe("380.00"); // the rest is still filled
  fireEvent.change(period, { target: { value: "monthly" } });
  expect(period.value).toBe("monthly");
  expect(within(form).queryByText(/The PDF says/)).not.toBeInTheDocument(); // chosen: the note goes
  expect(writes(calls)).toEqual([]);
});

test("reading into the lease form on edit fills it too, and nothing is saved until Save", async () => {
  const calls = backend(quoteReading());
  await renderAppAt("/income-streams/1");
  fireEvent.click(await screen.findByRole("button", { name: "Edit lease" }));
  const form = await screen.findByRole("form", { name: "Edit Alex novated lease (Sample Lessor)" });
  expect(field(form, /^Lease payment/).value).toBe("423.08");
  await readPdf(form);
  expect(field(form, /^Lease payment/).value).toBe("380.00");
  expect(field(form, /^Starts/).value).toBe("2027-02-01");
  expect(writes(calls)).toEqual([]);
  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.path).toBe("/api/leases/7"));
  await waitFor(() => expect(calls.find((c) => c.path === "/api/library/links" && c.method === "POST")).toBeDefined());
});

test("a PDF no profile reads leaves the form as it was and is not filed", async () => {
  const calls = backend(unrecognised);
  const form = await openQuoteForm();
  await readPdf0(form);
  expect(field(form, /^Lease payment/).value).toBe("");
  expect(within(form).queryByText("Read from the PDF")).not.toBeInTheDocument();
  fireEvent.change(field(form, /^Name/), { target: { value: "Quote D (Sample Lessor)" } });
  fireEvent.change(field(form, /^Lease payment/), { target: { value: "400.00" } });
  fireEvent.click(within(form).getByRole("button", { name: "Create quote" }));
  await waitFor(() => expect(calls.find((c) => c.path === "/api/lease-quotes" && c.method === "POST")).toBeDefined());
  expect(calls.some((c) => c.path === "/api/library/documents")).toBe(false);
});

async function readPdf0(form: HTMLElement) {
  fireEvent.change(within(form).getByLabelText("Choose the lease or quote PDF"), { target: { files: [PDF()] } });
  await within(form).findByText(/No Document profile reads this PDF/);
}
