import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Reading } from "@/lib/documents";
import type { IncomeStream } from "@/lib/income-streams";
import type { Lease } from "@/lib/leases";
import { renderAppAt } from "@/test-utils";

// The Reading of the synthetic sample payslip, as the backend pins it. Every value is invented.
const golden = JSON.parse(
  readFileSync(
    join(process.cwd(), "..", "fixtures", "sample_household", "documents", "payslip_sample_reading.json"),
    "utf-8",
  ),
) as Reading;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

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

type Call = { method: string; path: string; search: string; body?: Record<string, unknown>; bytes?: number };

function backend(reading: unknown = golden, leases: Lease[] = [lease]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const path = url.pathname;
      const call: Call = { method: request.method, path, search: url.search };
      calls.push(call);
      if (path === "/api/documents/read") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        return json(reading);
      }
      if (path === "/api/library/documents" && request.method === "POST") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        return json(
          {
            document: {
              id: 1,
              file_name: "payslip.pdf",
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
        return json({ id: 7, document_id: 1, target_kind: "income_stream", target_id: 1 }, 201);
      }
      if (path === "/api/library/links") return json([]);
      if (path === "/api/leases") return json(leases);
      if (path === "/api/lease-quotes") return json([]);
      if (path === "/api/income-streams/1" && request.method === "GET") return json(alex);
      if (path === "/api/income-streams/1" && request.method === "PUT") {
        call.body = (await request.json()) as Record<string, unknown>;
        return json({ ...alex, ...call.body });
      }
      if (path === "/api/household")
        return json({
          name: "The Sample Household",
          time_zone: "Australia/Melbourne",
          members: [{ id: 1, name: "Alex Sample", date_of_birth: "1984-03-12" }],
        });
      if (path === "/health") return json({ status: "ok" });
      return json({ message: "not mocked" }, 404);
    }),
  );
  return calls;
}

// jsdom has no object URLs: a numbered stand-in.
beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:invented-1");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

const PDF = () => new File(["%PDF-1.4 invented"], "payslip.pdf", { type: "application/pdf" });

async function openEditForm() {
  await renderAppAt("/income-streams/1");
  fireEvent.click(await screen.findByRole("button", { name: "Edit income stream" }));
  return screen.findByRole("form", { name: `Edit ${alex.name}` });
}

async function readPdf(form: HTMLElement) {
  fireEvent.change(within(form).getByLabelText("Choose the payslip PDF"), { target: { files: [PDF()] } });
  await within(form).findByTestId("reading-summary");
}

const gross = (form: HTMLElement) => within(form).getByLabelText(/^Gross pay a year/);

test("reading a payslip fills the annualised gross, shows how, and saves and files nothing yet", async () => {
  const calls = backend();
  const form = await openEditForm();
  await readPdf(form);

  // 4,615.38 a fortnight x 26, exactly; the Salary's own 120,000.00 is not touched by a guess
  await waitFor(() => expect(gross(form)).toHaveValue("119999.88"));
  const field = gross(form).closest("label") as HTMLElement;
  expect(within(field).getByText("Read from the PDF")).toBeInTheDocument();
  expect(field).toHaveTextContent("4,615.38 a fortnight x 26 = 119,999.88");
  expect(within(form).getByLabelText("Pay frequency")).toHaveValue("fortnightly");
  expect(screen.getByTitle("The payslip PDF")).toBeInTheDocument();

  // nothing is stored or filed until Save, and the other figures stay as they were
  expect(calls.find((c) => c.path === "/api/documents/read")?.search).toContain("target=projection.salary");
  expect(calls.some((c) => c.method === "PUT" || c.path === "/api/library/documents")).toBe(false);
  expect(within(form).getByLabelText(/^Take-home pay a year/)).toHaveValue("91000.00");
});

test("packaging and the lease deduction that agree with the Lease show as matching, with both figures", async () => {
  backend();
  const form = await openEditForm();
  await readPdf(form);
  const pre = await within(form).findByTestId("lease-check-pre_tax_packaging");
  expect(pre).toHaveTextContent("Matches");
  expect(pre).toHaveTextContent("payslip 192.31, Lease 192.31");
  expect(within(form).getByTestId("lease-check-post_tax_lease")).toHaveTextContent("payslip 230.77, Lease 230.77");
});

test("a deduction that differs from the Lease shows as differing with both figures, and the Lease is never written", async () => {
  const calls = backend(golden, [{ ...lease, pre_tax_portion: "240.00" }]);
  const form = await openEditForm();
  await readPdf(form);
  const pre = await within(form).findByTestId("lease-check-pre_tax_packaging");
  expect(pre).toHaveTextContent("Differs");
  expect(pre).toHaveTextContent("payslip 192.31, Lease 240.00");
  expect(within(form).getByTestId("lease-check-post_tax_lease")).toHaveTextContent("Matches");

  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.some((c) => c.path.startsWith("/api/leases") && c.method !== "GET")).toBe(false);
});

test("a frequency word the form does not know leaves the gross blank until the owner picks one", async () => {
  const reading = structuredClone(golden);
  reading.found.find((f) => f.key === "frequency")!.value = "Bi-weekly";
  backend(reading);
  const form = await openEditForm();
  await readPdf(form);

  const summary = within(form).getByTestId("reading-summary");
  expect(summary).toHaveTextContent('"Bi-weekly" is not a pay frequency this form knows');
  expect(within(form).getByLabelText("Pay frequency")).toHaveValue("");
  expect(gross(form)).toHaveValue("120000.00"); // as it was: nothing guessed
  expect(within(form).queryByTestId("lease-check-pre_tax_packaging")).not.toBeInTheDocument();

  fireEvent.change(within(form).getByLabelText("Pay frequency"), { target: { value: "fortnightly" } });
  await waitFor(() => expect(gross(form)).toHaveValue("119999.88"));
  expect(await within(form).findByTestId("lease-check-pre_tax_packaging")).toHaveTextContent("Matches");
});

test("typing over the gross takes its mark away", async () => {
  backend();
  const form = await openEditForm();
  await readPdf(form);
  fireEvent.change(gross(form), { target: { value: "120000.00" } });
  expect(within(gross(form).closest("label") as HTMLElement).queryByText("Read from the PDF")).not.toBeInTheDocument();
});

test("year-to-date figures are shown for information only and never saved", async () => {
  const calls = backend();
  const form = await openEditForm();
  await readPdf(form);
  fireEvent.click(within(form).getByRole("button", { name: /Show figures/ }));
  expect(within(form).getByRole("list", { name: "Year to date" })).toHaveTextContent("46,153.80");
  expect(form).toHaveTextContent("never stands in for the yearly income statement");

  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  const put = calls.find((c) => c.method === "PUT")!;
  expect(JSON.stringify(put.body)).not.toContain("46153");
  expect(calls.some((c) => c.path.includes("/tax"))).toBe(false);
});

test("saving files the payslip in the Library and links it to the Salary", async () => {
  const calls = backend();
  const form = await openEditForm();
  await readPdf(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: `Edit ${alex.name}` })).not.toBeInTheDocument());

  const order = calls.filter((c) => c.method !== "GET" || c.path === "/api/documents/read").map((c) => c.path);
  expect(order).toEqual([
    "/api/documents/read",
    "/api/income-streams/1",
    "/api/library/documents",
    "/api/library/links",
  ]);
  expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ gross_annual: "119999.88" });
  expect(calls.find((c) => c.path === "/api/library/documents")?.bytes).toBe("%PDF-1.4 invented".length);
  expect(calls.find((c) => c.method === "POST" && c.path === "/api/library/links")?.body).toMatchObject({
    target_kind: "income_stream",
    target_id: 1,
  });
});

test("a PDF no profile claims leaves the form as it is, says so and is not filed", async () => {
  const calls = backend({
    outcome: "unrecognised",
    profile_key: null,
    profile_version: null,
    found: [],
    not_found: [],
    checks: [],
    tables: [],
  });
  const form = await openEditForm();
  fireEvent.change(within(form).getByLabelText("Choose the payslip PDF"), { target: { files: [PDF()] } });
  expect(await within(form).findByText(/No Document profile reads this PDF, so the form is as it was/)).toBeInTheDocument();
  expect(gross(form)).toHaveValue("120000.00");
  expect(within(form).queryByTestId("reading-summary")).not.toBeInTheDocument();

  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.some((c) => c.path === "/api/library/documents")).toBe(false);
});

test("a gross that is not taxable pay plus packaging is warned about and needs a tick to save", async () => {
  const reading = structuredClone(golden);
  reading.outcome = "warnings";
  reading.checks[0].status = "disagree";
  backend(reading);
  const form = await openEditForm();
  await readPdf(form);
  expect(within(form).getByTestId("reading-warning")).toHaveTextContent("before packaging");
  const save = within(form).getByRole("button", { name: "Save" });
  expect(save).toBeDisabled();
  fireEvent.click(within(form).getByRole("checkbox", { name: /I have checked the gross pay/ }));
  expect(save).toBeEnabled();
});
