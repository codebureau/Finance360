import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Reading } from "@/lib/documents";
import { clearAnnouncement } from "@/lib/notices";
import { everyday, fakeBackend, json, type A } from "@/test-accounts-backend";
import { renderAppAt } from "@/test-utils";

// The Reading of the synthetic sample PDF, as the backend pins it. Every value is invented.
const golden = JSON.parse(
  readFileSync(
    join(process.cwd(), "..", "fixtures", "sample_household", "documents", "super_statement_sample_reading.json"),
    "utf-8",
  ),
) as Reading;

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

/** The second synthetic PDF: insurance premiums 150.00, so the outflow parts are 30.00 over. */
function sumDiffers(): Reading {
  const reading = structuredClone(golden);
  reading.outcome = "warnings";
  const insurance = reading.found.find((f) => f.key === "insurance_premiums")!;
  insurance.value = "150.00";
  reading.checks[1].status = "disagree";
  return reading;
}

type Call = { method: string; path: string; search: string; body?: Record<string, unknown>; bytes?: number };

const cents = (v: unknown) => Math.round(Number(String(v ?? "0")) * 100);

/** The server's live check, as a stand-in: the outflow breakdown against withdrawals only. */
function liveChecks(body: Record<string, unknown>) {
  const parts =
    cents(body.contributions_tax) + cents(body.fees_before_rebate) + cents(body.insurance_premiums) - cents(body.rebate);
  const stated = ["contributions_tax", "fees_before_rebate", "rebate", "insurance_premiums"].some((k) => body[k] != null);
  const out = !stated || parts === cents(body.withdrawals);
  return [
    { name: "roll", status: "ok", message: "The balance roll adds up to the closing balance." },
    {
      name: "outflows",
      status: !stated ? "not_applicable" : out ? "ok" : "warn",
      message: out ? "The outflow breakdown adds up to withdrawals." : `The outflow breakdown adds up to ${parts / 100}, not withdrawals.`,
    },
    { name: "options", status: "ok", message: "The Investment options add up to the closing balance." },
  ];
}

function backend(reading: unknown = golden) {
  fakeBackend([fund]);
  const accounts = globalThis.fetch;
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const path = url.pathname;
      const call: Call = { method: request.method, path, search: url.search };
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
              id: 1,
              file_name: "statement.pdf",
              media_type: "application/pdf",
              size_bytes: 9,
              sha256: "a".repeat(64),
              added_at: "2026-11-07T00:00:00Z",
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
        return json({ id: 7, document_id: 1, target_kind: "super_statement", target_id: 9 }, 201);
      }
      if (path === "/api/library/links") return json([]);
      if (path === "/api/notices") return json({ items: [] });
      if (path === "/api/questions") return json({ questions: [] });
      const mine = /^\/api\/accounts\/20\/super-statements(\/checks)?$/.exec(path);
      if (!mine) return accounts(request);
      if (request.method === "GET") return json([]);
      call.body = (await request.json()) as Record<string, unknown>;
      calls.push(call);
      if (mine[1]) return json(liveChecks(call.body));
      return json(
        {
          id: 9,
          account_id: 20,
          financial_year: 2026,
          period_start: "2025-07-01",
          period_end: "2026-06-30",
          currency: "AUD",
          ...call.body,
          options: call.body.options,
          valuation_id: 77,
          checks: [],
          recorded_at: "2026-11-29T00:00:00",
          notice: {
            id: 3,
            created_at: "2026-11-29T00:00:00",
            kind: "super_statement.saved",
            headline: "You saved a Super statement for Sample Super.",
            effect: "Net position moved by $117,300.00 (up).",
            delta: { minor: 11_730_000, currency: "AUD", amount: "117300.00" },
            direction: "up",
            link_path: "/position",
            dismissed: false,
          },
        },
        201,
      );
    }),
  );
  return calls;
}

// jsdom has no object URLs: a numbered stand-in.
beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:invented-1");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  vi.unstubAllGlobals();
  clearAnnouncement();
});

const PDF = () => new File(["%PDF-1.4 invented"], "statement.pdf", { type: "application/pdf" });

async function openAddForm() {
  await renderAppAt(`/accounts/${fund.id}`);
  fireEvent.click(await screen.findByRole("button", { name: "Add Super statement" }));
  return screen.findByRole("form", { name: "Add Super statement to Sample Super" });
}

async function readPdf(form: HTMLElement) {
  fireEvent.change(within(form).getByLabelText("Choose the Super statement PDF"), {
    target: { files: [PDF()] },
  });
  await within(form).findByTestId("reading-summary");
}

const value = (form: HTMLElement, name: RegExp | string) => within(form).getByLabelText(name);

test("the summary leads, the form is filled and the PDF sits beside it, with nothing stored yet", async () => {
  const calls = backend();
  const form = await openAddForm();
  await readPdf(form);

  const summary = within(form).getByTestId("reading-summary");
  expect(summary).toHaveTextContent("Read 12 figures and 4 Investment options from the PDF. 2 left to type.");
  expect(summary).toHaveTextContent("Left to type: Division 293 released (optional), Other withdrawals (optional).");
  // the exact figures are one step behind the headline
  expect(within(summary).queryByRole("list", { name: "Figures read" })).not.toBeInTheDocument();
  fireEvent.click(within(summary).getByRole("button", { name: /Show figures/ }));
  const figures = within(summary).getByRole("list", { name: "Figures read" });
  expect(within(figures).getByText("Closing balance")).toBeInTheDocument();
  expect(within(summary).getByRole("list", { name: "Investment options read" })).toHaveTextContent("Sample Growth Option");

  expect(value(form, /^Opening balance/)).toHaveValue("100000.00");
  expect(value(form, /^Closing balance/)).toHaveValue("117300.00");
  // the outflow breakdown opens by itself, and a figure not read stays blank
  expect(value(form, /^Insurance premiums/)).toHaveValue("120.00");
  expect(value(form, /^Division 293 released/)).toHaveValue("");
  expect(value(form, /^Concessional contributions received/)).toHaveValue("6000.00");
  expect(within(form).getAllByLabelText(/^Option \d name/).map((e) => (e as HTMLInputElement).value)).toEqual([
    "Sample Growth Option",
    "Sample Balanced Option",
    "Sample High Growth Option",
    "Sample Conservative Option",
  ]);
  expect(value(form, "Option 4 units")).toHaveValue("10000.000000");
  expect(value(form, "Option 4 unit price")).toHaveValue("2.569778");
  expect(value(form, "Option 4 value")).toHaveValue("25697.78");
  expect(within(form).getByRole("combobox")).toHaveValue("2026");

  // marks, and the PDF beside the form
  const closing = value(form, /^Closing balance/).closest("label") as HTMLElement;
  expect(within(closing).getByText("Read from the PDF")).toBeInTheDocument();
  expect(screen.getByTitle("The Super statement PDF")).toBeInTheDocument();
  // the file was read for this form, and nothing was saved or filed
  const read = calls.find((c) => c.path === "/api/documents/read")!;
  expect(read.search).toContain("target=position.super_statement");
  expect(calls.some((c) => c.path === "/api/library/documents")).toBe(false);
  expect(calls.some((c) => c.method === "POST" && c.path === "/api/accounts/20/super-statements")).toBe(false);
});

test("typing over a figure that was read takes its mark away", async () => {
  backend();
  const form = await openAddForm();
  await readPdf(form);
  const closing = value(form, /^Closing balance/);
  fireEvent.change(closing, { target: { value: "117301.00" } });
  expect(within(closing.closest("label") as HTMLElement).queryByText("Read from the PDF")).not.toBeInTheDocument();
});

test("a sum that differs is shown beside its figures and needs a tick, then saves with it", async () => {
  const calls = backend(sumDiffers());
  const form = await openAddForm();
  await readPdf(form);

  expect(within(form).getByTestId("reading-warning")).toHaveTextContent(
    "On the statement, the outflow breakdown does not add up.",
  );
  const alert = await within(form).findByRole("alert");
  expect(alert).toHaveTextContent("The outflow breakdown adds up to 1432.5, not withdrawals.");
  // the alert sits in the outflow breakdown, beside its figures
  expect(alert.closest("fieldset")).toHaveTextContent("Insurance premiums");
  const save = within(form).getByRole("button", { name: "Add Super statement" });
  expect(save).toBeDisabled();

  fireEvent.click(within(form).getByRole("checkbox", { name: /I have checked this/ }));
  expect(save).toBeEnabled();
  fireEvent.click(save);
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/api/accounts/20/super-statements")).toBe(true));
  const post = calls.find((c) => c.method === "POST" && c.path === "/api/accounts/20/super-statements")!;
  expect(post.body).toMatchObject({ insurance_premiums: "150.00", ticked_checks: ["outflows"] });
});

test("saving files the PDF in the Library, links it to the statement and announces the Notice", async () => {
  const calls = backend();
  const form = await openAddForm();
  await readPdf(form);
  fireEvent.click(within(form).getByRole("button", { name: "Add Super statement" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: /Add Super statement to/ })).not.toBeInTheDocument());

  // (the live check runs a moment after the figures settle: not part of the save order)
  const order = calls.filter((c) => c.method === "POST" && !c.path.endsWith("/checks"));
  expect(order.map((c) => c.path)).toEqual([
    "/api/documents/read",
    "/api/accounts/20/super-statements",
    "/api/library/documents",
    "/api/library/links",
  ]);
  const posted = calls.find((c) => c.path === "/api/accounts/20/super-statements")!;
  expect(posted.body).toMatchObject({
    period_start: "2025-07-01",
    period_end: "2026-06-30",
    closing: "117300.00",
    rebate: "67.50",
    division_293_released: null, // not read: not stated, never zero
    ticked_checks: [],
  });
  expect(calls.find((c) => c.path === "/api/library/documents")?.bytes).toBe("%PDF-1.4 invented".length);
  expect(calls.find((c) => c.path === "/api/library/links")?.body).toMatchObject({
    target_kind: "super_statement",
    target_id: 9,
  });
  expect(await screen.findByTestId("notice-toast")).toHaveTextContent("You saved a Super statement for Sample Super.");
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
  const form = await openAddForm();
  fireEvent.change(value(form, /^Opening balance/), { target: { value: "5.00" } });
  fireEvent.change(within(form).getByLabelText("Choose the Super statement PDF"), {
    target: { files: [PDF()] },
  });
  expect(await within(form).findByText(/No Document profile reads this PDF, so the form is as it was/)).toBeInTheDocument();
  expect(value(form, /^Opening balance/)).toHaveValue("5.00"); // what was typed is kept
  expect(value(form, /^Closing balance/)).toHaveValue("");
  expect(within(form).queryByTestId("reading-summary")).not.toBeInTheDocument();
  expect(screen.getByTitle("The Super statement PDF")).toBeInTheDocument(); // the document is still beside it

  fireEvent.change(value(form, /^Closing balance/), { target: { value: "5.00" } });
  fireEvent.change(value(form, /^Contributions in/), { target: { value: "0.00" } });
  fireEvent.change(value(form, /^Investment returns/), { target: { value: "0.00" } });
  fireEvent.change(value(form, /^Withdrawals/), { target: { value: "0.00" } });
  await waitFor(() => expect(within(form).getByRole("button", { name: "Add Super statement" })).toBeEnabled());
  fireEvent.click(within(form).getByRole("button", { name: "Add Super statement" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/accounts/20/super-statements" && c.method === "POST" && !c.search)).toBe(true));
  expect(calls.some((c) => c.path === "/api/library/documents")).toBe(false);
});

test("a row or figure the profile could not read is left blank and named", async () => {
  const reading = structuredClone(golden);
  reading.found = reading.found.filter((f) => f.key !== "opening");
  reading.not_found = [{ key: "opening", reason: "label_not_found", required: true }];
  const cell = reading.tables[0].rows[2].cells.find((c) => c.key === "unit_price")!;
  Object.assign(cell, { found: false, value: null, kind: null, reason: "not_a_number" });
  backend(reading);
  const form = await openAddForm();
  await readPdf(form);
  const summary = within(form).getByTestId("reading-summary");
  expect(summary).toHaveTextContent("Read 11 figures and 4 Investment options from the PDF. 4 left to type.");
  expect(summary).toHaveTextContent("Opening balance");
  expect(summary).toHaveTextContent("Option 3: unit price");
  expect(value(form, /^Opening balance/)).toHaveValue("");
  expect(value(form, "Option 3 unit price")).toHaveValue("");
  expect(value(form, "Option 3 value")).toHaveValue("25601.60");
});
