import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { bandRange, bandText, glideBands } from "@/lib/exposure";
import { everyday, fakeBackend as accountsBackend, json } from "@/test-accounts-backend";
import { renderAppAt } from "@/test-utils";

vi.mock("@/components/echart", () => ({
  default: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

afterEach(() => vi.unstubAllGlobals());

const aud = (amount: string, minor: number) => ({ amount, amount_minor: minor, currency: "AUD" });

// --- the pure parts --------------------------------------------------------------------------

test("a band's range reads as an age range, open-ended for the last", () => {
  expect(bandRange(50, 59)).toBe("50 to 59");
  expect(bandRange(60, null)).toBe("60+");
});

test("the band line names the age and the band, and says when the age is below the first band", () => {
  expect(bandText({ age: 52, age_from: 50, age_to: 59, below_first: false })).toBe("Age 52: the 50 to 59 band");
  expect(bandText({ age: 64, age_from: 60, age_to: null, below_first: false })).toBe("Age 64: the 60+ band");
  expect(bandText({ age: 38, age_from: 40, age_to: 49, below_first: true })).toBe(
    "Age 38 is below the first band, so the 40 to 49 band is used",
  );
});

test("glide bands are ordered by age and each ends the year before the next starts", () => {
  const p = (id: number, age_from: number | null) => ({ id, age_from }) as never;
  const got = glideBands([p(3, 60), p(1, 40), p(9, null), p(2, 50)]);
  expect(got.map((b) => [b.profile.id, b.to])).toEqual([
    [1, 49],
    [2, 59],
    [3, null],
  ]);
});

// --- the Instrument page ---------------------------------------------------------------------

const VOCAB = [
  {
    key: "asset_class",
    name: "Asset class",
    labels: [
      { key: "australian_shares", name: "Australian shares" },
      { key: "fixed_income", name: "Fixed income" },
      { key: "other", name: "Other" },
    ],
  },
];
const INSTRUMENT = { id: 1, name: "Sample Lifecycle Option", kind: "fund", currency: "AUD", notes: null, identifiers: [] };
const band = (id: number, age_from: number, shares: string, bonds: string, over: Record<string, unknown> = {}) => ({
  id,
  instrument_id: 1,
  as_at: "2026-06-30",
  age_from,
  source: "manual",
  retrieved_on: "2026-11-22",
  provenance_note: "Invented fact sheet",
  recorded_at: "2026-11-22T00:00:00",
  status: "current",
  superseded_at: null,
  superseded_by_id: null,
  references: [],
  weights: [
    { dimension_key: "asset_class", label_key: "australian_shares", percent: shares },
    { dimension_key: "asset_class", label_key: "fixed_income", percent: bonds },
  ],
  resolutions: [],
  ...over,
});
const PATH = [band(1, 40, "90", "10"), band(2, 50, "60", "40"), band(3, 60, "30", "70")];

function instrumentBackend(rows: unknown[], reject = false) {
  const posted: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/preferences") return json({ preferences: {} });
      if (url.pathname === "/api/instruments") return json([INSTRUMENT]);
      if (url.pathname === "/api/household")
        return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [] });
      if (url.pathname === "/api/exposure/vocabulary") return json(VOCAB);
      if (url.pathname === "/api/instruments/1/prices") return json([]);
      if (url.pathname === "/api/instruments/1/exposure-profiles") return json(rows);
      if (url.pathname === "/api/instruments/1/glide-path" && request.method === "POST") {
        posted.push((await request.json()) as Record<string, unknown>);
        if (reject)
          return json({ errors: [{ field: "bands.1.age_from", message: "Ages must be distinct and ascending." }] }, 422);
        return json(PATH, 201);
      }
      return new Response("?", { status: 500 });
    }),
  );
  return posted;
}

test("a glide path shows how the mix moves with age, each band on its own, corrected as a whole", async () => {
  instrumentBackend(PATH);
  await renderAppAt("/instruments/1");
  const path = within(await screen.findByRole("region", { name: "Glide path as at 2026-06-30" }));
  expect(
    path.getByText(
      "From age 40: mostly Australian shares and Fixed income. From age 60: mostly Fixed income and Australian shares.",
    ),
  ).toBeInTheDocument();
  // a band per card, titled by its age range; a band is never corrected on its own
  for (const title of ["Age 40 to 49", "Age 50 to 59", "Age 60+"])
    expect(path.getByRole("region", { name: `Glide path band, age ${title.slice(4)}` })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Correct the profile as at/ })).not.toBeInTheDocument();
  expect(path.getByRole("button", { name: "Correct the glide path as at 2026-06-30" })).toBeInTheDocument();
});

test("entering a glide path sends each band's age and weights as percent strings, and a rejection stays on its band", async () => {
  const posted = instrumentBackend([], true);
  await renderAppAt("/instruments/1");
  const enter = await screen.findByRole("button", { name: "Enter glide path" });
  await waitFor(() => expect(enter).toBeEnabled());
  fireEvent.click(enter);
  const form = within(await screen.findByRole("form", { name: "Enter glide path of Sample Lifecycle Option" }));
  fireEvent.change(form.getByLabelText("As at"), { target: { value: "2026-06-30" } });
  fireEvent.change(form.getByLabelText("Source note"), { target: { value: "Invented fact sheet" } });
  fireEvent.change(form.getByLabelText("Band 1 from age"), { target: { value: "40" } });
  fireEvent.click(form.getByRole("button", { name: "Add age band" }));
  fireEvent.change(form.getByLabelText("Band 2 from age"), { target: { value: "40" } });
  const shares = form.getAllByLabelText("Australian shares");
  fireEvent.change(shares[0], { target: { value: "90" } });
  fireEvent.change(form.getAllByLabelText("Fixed income")[0], { target: { value: "10" } });
  fireEvent.change(shares[1], { target: { value: "60" } });
  fireEvent.change(form.getAllByLabelText("Fixed income")[1], { target: { value: "40" } });
  fireEvent.click(form.getByRole("button", { name: "Save glide path" }));
  expect(await form.findByText("Ages must be distinct and ascending.")).toBeInTheDocument();
  expect(posted[0]).toEqual({
    as_at: "2026-06-30",
    provenance_note: "Invented fact sheet",
    source: "manual",
    bands: [
      {
        age_from: 40,
        weights: [
          { dimension_key: "asset_class", label_key: "australian_shares", percent: "90" },
          { dimension_key: "asset_class", label_key: "fixed_income", percent: "10" },
        ],
      },
      {
        age_from: 40,
        weights: [
          { dimension_key: "asset_class", label_key: "australian_shares", percent: "60" },
          { dimension_key: "asset_class", label_key: "fixed_income", percent: "40" },
        ],
      },
    ],
  });
  expect(screen.getByRole("form", { name: /glide path/ })).toBeInTheDocument(); // stays open on failure
});

// --- the look-through ------------------------------------------------------------------------

const ACCOUNT = {
  ...everyday,
  id: 21,
  name: "Sample Lifecycle Super (Alex)",
  category_key: "superannuation",
  account_type_key: "super_fund_account",
};
const part = (over: Record<string, unknown>) => ({
  instrument_id: 5,
  name: "Lifecycle",
  amount: aud("30000.00", 3000000),
  option_name: "Lifecycle",
  instrument_name: "Sample Lifecycle Option",
  profile_as_at: "2026-06-30",
  dated_after: false,
  shortfall_percent: "0",
  trimmed: [],
  omitted: false,
  underlying: [],
  band: null,
  ...over,
});
const line = (over: Record<string, unknown>) => ({
  kind: "label",
  key: "australian_shares",
  name: "Australian shares",
  amount: aud("27000.00", 2700000),
  percent: "90.00",
  instrument_id: null,
  option_name: null,
  through_fund: false,
  contributions: [],
  reason: null,
  ...over,
});

function lookBackend(parts: unknown[], lines: unknown[]) {
  accountsBackend([ACCOUNT]);
  const inner = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/preferences") return json({ preferences: {} });
      if (url.pathname === "/api/accounts/21/look-through")
        return json({
          applies: true,
          source: "super_statement",
          statement_id: 1,
          statement_date: "2026-06-30",
          change_since: null,
          as_at: "2026-09-30",
          status: "ok",
          reason: null,
          issues: [],
          dimension_key: "asset_class",
          dimension_name: "Asset class",
          total: aud("30000.00", 3000000),
          lines,
          parts,
          flagged: false,
          tolerance: aud("300.00", 30000),
        });
      if (url.pathname === "/api/exposure/vocabulary") return json(VOCAB);
      if (url.pathname === "/api/accounts/21/super-statements") return json([]);
      if (url.pathname === "/api/instruments") return json([INSTRUMENT]);
      return inner(request);
    }),
  );
}

test("the panel says which band of the glide path was used, for the Member's age", async () => {
  lookBackend(
    [part({ band: { age: 52, age_from: 50, age_to: 59, below_first: false } })],
    [line({})],
  );
  await renderAppAt("/accounts/21");
  const panel = within(await screen.findByRole("region", { name: /^Look-through/ }));
  expect(await panel.findByText("Lifecycle: Age 52: the 50 to 59 band of its glide path.")).toBeInTheDocument();
});

test("an age below the first band says the first band is used", async () => {
  lookBackend(
    [part({ band: { age: 38, age_from: 40, age_to: 49, below_first: true } })],
    [line({})],
  );
  await renderAppAt("/accounts/21");
  const panel = within(await screen.findByRole("region", { name: /^Look-through/ }));
  expect(
    await panel.findByText("Lifecycle: Age 38 is below the first band, so the 40 to 49 band is used of its glide path."),
  ).toBeInTheDocument();
});

test("a glide path on a joint Account is No profile with the reason, and no link to enter a profile", async () => {
  lookBackend(
    [part({ profile_as_at: null })],
    [
      line({
        kind: "no_profile",
        key: null,
        name: "No profile: Sample Lifecycle Option (a glide path needs one owning Member)",
        percent: "100.00",
        amount: aud("30000.00", 3000000),
        instrument_id: 5,
        reason: "needs_member",
      }),
    ],
  );
  await renderAppAt("/accounts/21");
  const panel = within(await screen.findByRole("region", { name: /^Look-through/ }));
  fireEvent.click(await panel.findByRole("button", { name: "Show figures" }));
  const table = within(await panel.findByRole("table", { name: "Look-through lines" }));
  const row = table.getByText(/a glide path needs one owning Member/).closest("tr")!;
  expect(within(row).queryByRole("link", { name: "Enter a profile" })).not.toBeInTheDocument();
});
