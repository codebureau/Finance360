import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { reportHeadline, type ImportProfileReport } from "@/lib/import-profiles";
import { renderAppAt } from "@/test-utils";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const facts = {
  target: "super_transactions",
  target_title: "Super transactions",
  overrides_shipped: false,
  overridden: false,
  failure: null as string | null,
  created_at: null as string | null,
};
const shipped = {
  ...facts,
  id: null,
  key: "example_super_transactions",
  version: 1,
  title: "Example super transactions export",
  source: "shipped",
  status: "shipped",
};
const proposed = {
  ...facts,
  id: 7,
  key: "sample_super_export_c",
  version: 1,
  title: "Sample super export, third invented layout",
  source: "mcp",
  status: "proposed",
  created_at: "2026-12-04T01:00:00Z",
};
const broken = {
  ...facts,
  id: 9,
  key: "broken_one",
  version: 2,
  title: "broken_one",
  source: "mcp",
  status: "failed_to_load",
  failure: "The profile names an unknown target 'gone'.",
  created_at: "2026-12-03T01:00:00Z",
};
const detailOf = (summary: typeof proposed | typeof shipped, extra: object = {}) => ({
  ...summary,
  recognise: ["Posting date", "Reference text", "Movement", "Value"],
  currency: "AUD",
  columns: [
    { field: "date", header: "Posting date" },
    { field: "type", header: "Movement" },
    { field: "amount", header: "Value" },
    { field: "description", header: "Reference text" },
  ],
  types: [
    { wording: "employer sg", kind: "concessional_contribution" },
    { wording: "fund fee", kind: "fee" },
  ],
  skip_types: ["rebalance"],
  skip_rules: ["blank", "zero_amount"],
  profile_json: '{\n  "key": "' + summary.key + '"\n}',
  test_snapshot: { header_found: true, read: 12, skipped: { zero_amount: 1 }, errored: {}, kinds: { fee: 3 }, unmapped_rows: 0, dated_rows: 15, warnings: [] },
  test_file: { id: 4, file_name: "sample_super_export_layout_c.csv" },
  proposed_by: "token:1",
  activated_at: null,
  ended_at: null,
  ended_reason: null,
  ...extra,
});
const report = (extra: Partial<ImportProfileReport> = {}) => ({
  header_found: true,
  missing_headers: [] as string[],
  read: 12,
  skipped: { zero_amount: 1, skipped_type: 2 },
  errored: {} as Record<string, number>,
  kinds: [
    { kind: "concessional_contribution", rows: 6, total: { amount: "6450.00", amount_minor: 645000, currency: "AUD" } },
    { kind: "fee", rows: 3, total: { amount: "-112.50", amount_minor: -11250, currency: "AUD" } },
  ],
  unmapped_types: [] as { shown: string; rows: number }[],
  unmapped_rows: 0,
  coverage_from: "2026-07-05",
  coverage_to: "2026-10-05",
  dated_rows: 15,
  warnings: ["skipped_rows"],
  blocking: [] as string[],
  explanation: "",
  acceptable: true,
  not_a_balance: "Contributions and movements, not a balance.",
  ...extra,
});
const review = (extra: Partial<ImportProfileReport> = {}, also: string[] = []) => ({
  profile: proposed,
  report: report(extra),
  also_claimed_by: also,
});

type Call = { method: string; path: string };

function backend(opts: { review?: object; activateError?: object } = {}) {
  const calls: Call[] = [];
  let state = proposed.status;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      calls.push({ method: request.method, path });
      if (path === "/api/household") return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [] });
      if (path === "/health") return json({ status: "ok" });
      if (path === "/api/import-profiles") return json([shipped, { ...proposed, status: state }, broken]);
      if (path === "/api/import-profiles/shipped/example_super_transactions") return json(detailOf(shipped));
      if (path === "/api/import-profiles/7") return json(detailOf(proposed, { status: state }));
      if (path === "/api/import-profiles/7/review") return json(opts.review ?? review());
      if (path === "/api/import-profiles/7/activate") {
        if (opts.activateError) return json(opts.activateError, 422);
        state = "active";
        return json({ profile: detailOf(proposed, { status: "active" }), also_claimed_by: [] });
      }
      if (path === "/api/import-profiles/7/retire") {
        state = "retired";
        return json(detailOf(proposed, { status: "retired" }));
      }
      if (path === "/api/import-profiles/9") return json(detailOf(broken, { test_file: null, test_snapshot: null }));
      return json({ message: `unexpected ${path}` }, 404);
    }),
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

test("Settings links to Import profiles, which lists shipped and saved profiles with status", async () => {
  backend();
  await renderAppAt("/settings");
  expect(await screen.findByRole("link", { name: "Open Import profiles" })).toHaveAttribute("href", "/settings/import-profiles");

  await renderAppAt("/settings/import-profiles");
  const table = await screen.findByRole("table", { name: "Import profiles" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(3);
  expect(within(rows[0]).getByText("Shipped")).toBeInTheDocument();
  expect(within(rows[0]).getByRole("link", { name: /Example super transactions export/ })).toHaveAttribute(
    "href",
    "/settings/import-profiles/shipped/example_super_transactions",
  );
  expect(within(rows[1]).getByText("Proposed")).toBeInTheDocument();
  expect(within(rows[1]).getByText("Proposed over MCP")).toBeInTheDocument();
  expect(within(rows[1]).getByRole("link", { name: /Sample super export/ })).toHaveAttribute("href", "/settings/import-profiles/7");
  expect(within(rows[2]).getByText("Failed to load")).toBeInTheDocument();
  expect(within(rows[2]).getByRole("alert")).toHaveTextContent("unknown target 'gone'");
  expect(screen.getByRole("link", { name: "About Import profiles" })).toHaveAttribute("href", "/guide/import-profiles");
});

test("a shipped profile is read-only: how it reads each column, its JSON, and no Activate or Retire", async () => {
  backend();
  await renderAppAt("/settings/import-profiles/shipped/example_super_transactions");
  expect(await screen.findByRole("heading", { name: "Example super transactions export" })).toBeInTheDocument();
  expect(screen.getByRole("table", { name: "Types it maps", hidden: true })).toHaveTextContent("Concessional contributions");
  expect(screen.getByLabelText("Profile JSON", { selector: "pre" })).toHaveTextContent("example_super_transactions");
  expect(screen.queryByRole("button", { name: "Activate profile" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "More actions" })).not.toBeInTheDocument();
});

test("a proposed profile leads with a plain sentence and rows read, figures behind a disclosure, then activates", async () => {
  const calls = backend();
  await renderAppAt("/settings/import-profiles/7");
  const view = await screen.findByTestId("import-report");
  expect(screen.getByText(/Reads 12 of 15 rows as Super transactions, covering 5 Jul 2026 to 5 Oct 2026; 3 skipped\./)).toBeInTheDocument();
  expect(within(view).getByTestId("stat-hero")).toHaveTextContent("12");
  expect(within(view).getByText("Contributions and movements, not a balance.")).toBeInTheDocument();
  // the exact figures are one click away
  expect(screen.queryByRole("table", { name: "Total per kind" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Show figures/ }));
  const totals = await screen.findByRole("table", { name: "Total per kind" });
  expect(totals).toHaveTextContent("Concessional contributions");
  expect(totals).toHaveTextContent("6,450.00");
  expect(totals).toHaveTextContent("-112.50");
  expect(screen.getByRole("link", { name: "sample_super_export_layout_c.csv" })).toHaveAttribute("href", "/library/4");

  fireEvent.click(screen.getByRole("button", { name: "Activate profile" }));
  expect(await screen.findByText(/Activated\. It reads files from now on/)).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.path === "/api/import-profiles/7/activate")).toBe(true);
});

test("Activate is off, and why, when the profile no longer reads its file", async () => {
  backend({
    review: review(
      { acceptable: false, blocking: ["unmapped_type", "errored_row"], unmapped_types: [{ shown: "<text, 9 chars>", rows: 2 }], unmapped_rows: 2, errored: { bad_date: 1 } },
      ["example_super_activity"],
    ),
  });
  await renderAppAt("/settings/import-profiles/7");
  const alert = await screen.findByText("It cannot be activated yet:");
  expect(alert.closest("[role=alert]")).toHaveTextContent("A Type in the file is not mapped or skipped.");
  expect(alert.closest("[role=alert]")).toHaveTextContent("A row could not be read.");
  expect(screen.getByRole("list", { name: "Unmapped types" })).toHaveTextContent("<text, 9 chars> (2 rows)");
  expect(screen.getByTestId("double-claim")).toHaveTextContent("example_super_activity");
  expect(screen.getByRole("button", { name: "Activate profile" })).toBeDisabled();
});

test("a refusal on Activate is shown beside it", async () => {
  backend({ activateError: { errors: [{ field: "profile", message: "This profile no longer reads its test file, so it was not activated." }] } });
  await renderAppAt("/settings/import-profiles/7");
  const activate = await screen.findByRole("button", { name: "Activate profile" });
  await waitFor(() => expect(activate).toBeEnabled());
  fireEvent.click(activate);
  expect(await screen.findByText(/no longer reads its test file/)).toBeInTheDocument();
});

test("retiring asks first and then marks the profile retired", async () => {
  const calls = backend();
  await renderAppAt("/settings/import-profiles/7");
  fireEvent.keyDown(await screen.findByRole("button", { name: "More actions" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Retire profile" }));
  const dialog = await screen.findByRole("alertdialog");
  expect(dialog).toHaveTextContent("Retire Sample super export, third invented layout v1?");
  fireEvent.click(within(dialog).getByRole("button", { name: "Retire profile" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/import-profiles/7/retire")).toBe(true));
});

test("a profile that failed to load is shown as such and says what to do", async () => {
  backend();
  await renderAppAt("/settings/import-profiles/9");
  expect(await screen.findByText(/Failed to load: The profile names an unknown target 'gone'\./)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Activate profile" })).not.toBeInTheDocument();
});

test("the headline says what a profile reads, and says so plainly when the header is missing", () => {
  expect(reportHeadline(report() as ImportProfileReport, "Super transactions")).toBe(
    "Reads 12 of 15 rows as Super transactions, covering 5 Jul 2026 to 5 Oct 2026; 3 skipped.",
  );
  expect(reportHeadline(report({ header_found: false, read: 0, kinds: [], coverage_from: null, coverage_to: null }) as ImportProfileReport, "Super transactions")).toMatch(
    /does not have the header/,
  );
});
