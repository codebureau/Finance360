import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Reading } from "@/lib/documents";
import { json } from "@/test-accounts-backend";
import { renderAppAt } from "@/test-utils";

vi.mock("@/components/echart", () => ({
  default: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

// The Reading of the synthetic factsheet, as the backend pins it. Every value is invented.
const golden = JSON.parse(
  readFileSync(
    join(process.cwd(), "..", "fixtures", "sample_household", "documents", "factsheet_sample_reading.json"),
    "utf-8",
  ),
) as Reading;

const labels = (...keys: string[]) => keys.map((k) => ({ key: k, name: k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()) }));
const VOCAB = [
  {
    key: "asset_class",
    name: "Asset class",
    labels: labels("australian_shares", "international_shares", "property", "infrastructure", "fixed_income", "cash", "other"),
  },
  {
    key: "region",
    name: "Region",
    labels: labels("australia", "north_america", "europe", "united_kingdom", "japan", "asia_pacific", "emerging_markets", "other"),
  },
  { key: "sector", name: "Sector", labels: labels("energy", "materials", "other") },
  { key: "exposure_currency", name: "Exposure currency", labels: labels("aud", "usd", "other") },
];
const INSTRUMENT = { id: 1, name: "Sample High Growth Fund", kind: "fund", currency: "AUD", notes: null, identifiers: [] };

type Call = { method: string; path: string; search: string; body?: Record<string, unknown>; bytes?: number };

function backend(reading: unknown = golden) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const path = url.pathname;
      const call: Call = { method: request.method, path, search: url.search };
      if (path === "/api/preferences") return json({ preferences: {} });
      if (path === "/api/instruments") return json([INSTRUMENT]);
      if (path === "/api/household") return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [] });
      if (path === "/api/exposure/vocabulary") return json(VOCAB);
      if (path === "/api/instruments/1/prices") return json([]);
      if (path === "/api/instruments/1/exposure-profiles" && request.method === "GET") return json([]);
      if (path === "/api/library/links" && request.method === "GET") return json([]);
      if (path === "/api/documents/read") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        calls.push(call);
        return json(reading);
      }
      if (path === "/api/instruments/1/exposure-profiles" && request.method === "POST") {
        call.body = (await request.json()) as Record<string, unknown>;
        calls.push(call);
        return json(
          {
            id: 9,
            instrument_id: 1,
            as_at: call.body.as_at,
            age_from: null,
            source: call.body.source,
            retrieved_on: "2026-11-30",
            provenance_note: call.body.provenance_note,
            recorded_at: "2026-11-30T00:00:00",
            status: "current",
            superseded_at: null,
            superseded_by_id: null,
            references: [],
            weights: call.body.weights,
            resolutions: [],
          },
          201,
        );
      }
      if (path === "/api/library/documents" && request.method === "POST") {
        call.bytes = (await request.arrayBuffer()).byteLength;
        calls.push(call);
        return json(
          {
            document: {
              id: 1,
              file_name: "factsheet.pdf",
              media_type: "application/pdf",
              size_bytes: 9,
              sha256: "a".repeat(64),
              added_at: "2026-11-30T00:00:00Z",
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
        return json({ id: 7, document_id: 1, target_kind: "exposure_profile", target_id: 9 }, 201);
      }
      return new Response("?", { status: 500 });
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

const PDF = () => new File(["%PDF-1.4 invented"], "factsheet.pdf", { type: "application/pdf" });

async function openForm() {
  await renderAppAt("/instruments/1");
  const enter = await screen.findByRole("button", { name: "Enter exposure profile" });
  await waitFor(() => expect(enter).toBeEnabled());
  fireEvent.click(enter);
  return screen.findByRole("form", { name: "Enter exposure profile of Sample High Growth Fund" });
}

async function readPdf(form: HTMLElement) {
  fireEvent.change(within(form).getByLabelText("Choose the factsheet PDF"), { target: { files: [PDF()] } });
  await within(form).findByTestId("reading-summary");
}

test("the summary leads, the weights fill, the PDF sits beside the form, and nothing is stored yet", async () => {
  const calls = backend();
  const form = await openForm();
  await readPdf(form);
  const f = within(form);

  expect(f.getByTestId("reading-summary")).toHaveTextContent(
    "Read 12 weights in 2 Dimensions from the factsheet. 3 left to type.",
  );
  // The date, the weights and the generated note are filled for the owner to check.
  expect(f.getByLabelText("As at")).toHaveValue("2026-06-30");
  expect(f.getByLabelText("Source note")).toHaveValue(
    "Read from a fund factsheet by the Document profile factsheet-sample-layout (version 1).",
  );
  expect(f.getByLabelText(/^Australian shares/)).toHaveValue("38.2");
  expect(f.getByLabelText(/^Emerging markets/)).toHaveValue("5");
  // The unmapped row is named and not filled; a Dimension the factsheet omits stays blank.
  expect(f.getByText('Asset class: "Private credit" 0.6% (no matching Exposure label)')).toBeInTheDocument();
  expect(f.getByLabelText(/^Fixed income/)).toHaveValue("");
  expect(f.getByLabelText(/^Energy/)).toHaveValue("");
  expect(f.getByText("Sector (optional)")).toBeInTheDocument();
  expect(screen.getByTitle("The factsheet PDF")).toBeInTheDocument();
  expect(calls.map((c) => c.path)).toEqual(["/api/documents/read"]);
  expect(calls[0].search).toBe("?target=reference.exposure_profile");
});

test("the totals lead: a shortfall shows as Not classified and a total in tolerance is not rejected", async () => {
  backend();
  const form = await openForm();
  await readPdf(form);
  const overview = within(within(form).getByRole("region", { name: "Totals by Dimension" }));
  // The mapped asset class rows add to 99.2%, not the printed 99.8%: the unmapped row is missing.
  expect(overview.getByText("Asset class 99.2%")).toBeInTheDocument();
  expect(overview.getByText("0.8 short: Not classified")).toBeInTheDocument();
  expect(overview.getByText("Region 100.2%")).toBeInTheDocument();
  expect(overview.getByText("0.2 over: trimmed")).toBeInTheDocument();
  expect(overview.queryByText(/Sector/)).not.toBeInTheDocument(); // left blank, so left out
  const bars = overview.getAllByTestId("total-bar-overview");
  expect(bars.map((b) => b.getAttribute("data-state"))).toEqual(["short", "over"]);
});

test("a total outside tolerance fills as printed and says it cannot be saved", async () => {
  const reading = structuredClone(golden);
  Object.assign(reading.checks[0], { status: "disagree", residual: -37000 });
  const asset = reading.tables.find((t) => t.key === "asset_class")!;
  asset.rows[0].cells[1].value = "34.5"; // 3.7 points less than printed: the mapped rows now total 95.5
  backend(reading);
  const form = await openForm();
  await readPdf(form);
  const f = within(form);
  expect(f.getByTestId("reading-warning")).toHaveTextContent(
    "On the factsheet, the asset class weights are 3.7% short of 100%, more than the 1% allowed.",
  );
  expect(f.getByLabelText(/^Australian shares/)).toHaveValue("34.5");
  expect(within(f.getByRole("region", { name: "Totals by Dimension" })).getByText("4.5 short: cannot be saved")).toBeInTheDocument();
  expect(f.getByRole("status", { name: "Asset class total" })).toHaveTextContent("More than 1 point either way is rejected");
});

test("saving sends source document, then files the PDF in the Library linked to the saved profile", async () => {
  const calls = backend();
  const form = await openForm();
  await readPdf(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save profile" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/library/links" && c.method === "POST")).toBe(true));
  const post = calls.find((c) => c.path === "/api/instruments/1/exposure-profiles")!;
  expect(post.body).toMatchObject({
    as_at: "2026-06-30",
    source: "document",
    provenance_note: "Read from a fund factsheet by the Document profile factsheet-sample-layout (version 1).",
  });
  const weights = post.body!.weights as { dimension_key: string; label_key: string; percent: string }[];
  expect(weights).toHaveLength(12);
  expect(weights).toContainEqual({ dimension_key: "asset_class", label_key: "property", percent: "6" });
  expect(weights.some((w) => w.dimension_key === "sector")).toBe(false); // the blank Dimension is left out
  expect(calls.find((c) => c.path === "/api/library/links")!.body).toEqual({
    document_id: 1,
    target_kind: "exposure_profile",
    target_id: 9,
  });
});

test("a factsheet no profile claims leaves the form as it was and says so; the save stays manual", async () => {
  const calls = backend({
    outcome: "unrecognised",
    profile_key: null,
    profile_version: null,
    found: [],
    not_found: [],
    checks: [],
    tables: [],
  });
  const form = await openForm();
  const f = within(form);
  fireEvent.change(f.getByLabelText(/^Australian shares/), { target: { value: "50" } });
  fireEvent.change(f.getByLabelText("Choose the factsheet PDF"), { target: { files: [PDF()] } });
  expect(await f.findByText(/No Document profile reads this PDF, so the form is as it was/)).toBeInTheDocument();
  expect(f.getByLabelText(/^Australian shares/)).toHaveValue("50"); // what was typed is kept
  expect(f.queryByTestId("reading-summary")).not.toBeInTheDocument();
  expect(screen.getByTitle("The factsheet PDF")).toBeInTheDocument(); // still shown beside the form

  fireEvent.change(f.getByLabelText("Source note"), { target: { value: "Typed from the PDF" } });
  fireEvent.click(f.getByRole("button", { name: "Save profile" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/instruments/1/exposure-profiles")).toBe(true));
  expect(calls.find((c) => c.path === "/api/instruments/1/exposure-profiles")!.body).toMatchObject({
    source: "manual",
  });
  expect(calls.some((c) => c.path.startsWith("/api/library"))).toBe(false); // nothing was filed
});

test("typing over a weight that was read takes its Read-from-the-PDF mark off", async () => {
  backend();
  const form = await openForm();
  await readPdf(form);
  const f = within(form);
  const before = f.getAllByText("Read from the PDF").length;
  expect(before).toBe(12);
  const input = f.getByLabelText(/^Australian shares/);
  fireEvent.change(input, { target: { value: "38.3" } });
  expect(f.getAllByText("Read from the PDF")).toHaveLength(before - 1);
});
