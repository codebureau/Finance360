import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { renderAppAt } from "@/test-utils";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const active = {
  id: 1,
  label: "Sample laptop",
  prefix: "f360_AbCd",
  scopes: ["mcp:profiles"],
  status: "active",
  created_at: "2026-11-30T00:00:00Z",
  expires_at: "2027-02-28T00:00:00Z",
  revoked_at: null as string | null,
  last_used_at: "2026-11-30T03:05:00Z" as string | null,
};
const unused = { ...active, id: 2, label: "Spare machine", prefix: "f360_WxYz", last_used_at: null };
const revoked = { ...active, id: 3, label: "Old desktop", status: "revoked", revoked_at: "2026-11-20T00:00:00Z" };
// An invented placeholder, never a real credential.
const NEW_TOKEN = "f360_synthetic-token-for-the-test-only";

type Call = { method: string; path: string; body?: unknown };

function backend(opts: { createError?: object } = {}) {
  const calls: Call[] = [];
  let tokens = [active, unused, revoked];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      const text = request.method === "POST" ? await request.text() : "";
      calls.push({ method: request.method, path, body: text ? JSON.parse(text) : undefined });
      if (path === "/api/household") return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [] });
      if (path === "/health") return json({ status: "ok" });
      if (path === "/api/auth/security") return json({ totp_enabled: false });
      if (path === "/api/access-tokens" && request.method === "GET") return json(tokens);
      if (path === "/api/access-tokens" && request.method === "POST") {
        if (opts.createError) return json(opts.createError, 422);
        const created = { ...active, id: 4, label: "New one", prefix: NEW_TOKEN.slice(0, 9), last_used_at: null };
        tokens = [created, ...tokens];
        return json({ ...created, token: NEW_TOKEN }, 201);
      }
      if (path === "/api/access-tokens/1/revoke") {
        tokens = tokens.map((t) => (t.id === 1 ? { ...t, status: "revoked", revoked_at: "2026-11-30T05:00:00Z" } : t));
        return json(tokens[0]);
      }
      return json({ message: `unexpected ${path}` }, 404);
    }),
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

test("Settings links to Access tokens, which lists each token with its status, expiry and last use", async () => {
  backend();
  await renderAppAt("/settings");
  fireEvent.click(await screen.findByRole("link", { name: "Open Access tokens" }));
  const table = await screen.findByRole("table", { name: "Access tokens" });
  const rows = within(table).getAllByRole("row");
  expect(rows).toHaveLength(4); // header and three tokens
  expect(within(rows[1]).getByText("Sample laptop")).toBeInTheDocument();
  expect(within(rows[1]).getByText("Active")).toBeInTheDocument();
  expect(within(rows[1]).getByText(/Expires 28 Feb 2027/)).toBeInTheDocument();
  expect(within(rows[1]).getByText(/Last used 30 Nov 2026/)).toBeInTheDocument();
  expect(within(rows[2]).getByText(/Never used/)).toBeInTheDocument();
  expect(within(rows[3]).getByText("Revoked")).toBeInTheDocument();
  expect(within(rows[3]).getByText(/Revoked 20 Nov 2026/)).toBeInTheDocument();
  expect(within(rows[3]).queryByRole("button")).toBeNull(); // nothing more to do to a revoked token
});

test("Creating a token shows it once, then never again", async () => {
  const calls = backend();
  await renderAppAt("/settings/access-tokens");
  fireEvent.click(await screen.findByRole("button", { name: "Create Access token" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("What is it for?"), { target: { value: "New one" } });
  expect(within(dialog).getByLabelText(/Expires after/)).toHaveValue("90");
  fireEvent.click(within(dialog).getByRole("button", { name: "Create Access token" }));
  expect(await screen.findByText("Copy your Access token now")).toBeInTheDocument();
  expect(screen.getByTestId("new-token")).toHaveTextContent(NEW_TOKEN);
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ label: "New one", days: 90 });
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText(NEW_TOKEN)).toBeNull(); // gone with the dialog
  expect(await screen.findByText("New one")).toBeInTheDocument(); // the list has it, by prefix only
  expect(document.body).not.toHaveTextContent(NEW_TOKEN);
});

test("A bad request keeps the dialog open and shows the message beside the field", async () => {
  backend({ createError: { errors: [{ field: "days", message: "Choose between 1 and 365 days." }] } });
  await renderAppAt("/settings/access-tokens");
  fireEvent.click(await screen.findByRole("button", { name: "Create Access token" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("What is it for?"), { target: { value: "x" } });
  fireEvent.change(within(dialog).getByLabelText(/Expires after/), { target: { value: "999" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Create Access token" }));
  expect(await within(dialog).findByText("Choose between 1 and 365 days.")).toBeInTheDocument();
  expect(screen.queryByTestId("new-token")).toBeNull();
});

test("Revoking asks first, names the token and sends the revoke when confirmed", async () => {
  const calls = backend();
  await renderAppAt("/settings/access-tokens");
  fireEvent.keyDown(await screen.findByRole("button", { name: "Actions for Sample laptop" }), {
    key: "Enter",
  });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Revoke Access token" }));
  const confirm = await screen.findByRole("alertdialog");
  expect(within(confirm).getByText(/Revoke Access token .Sample laptop.\?/)).toBeInTheDocument();
  expect(calls.some((c) => c.path.endsWith("/revoke"))).toBe(false); // nothing sent yet
  fireEvent.click(within(confirm).getByRole("button", { name: "Revoke Access token" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/access-tokens/1/revoke")).toBe(true));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
});

test("With no tokens the page says the connection is off", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/access-tokens") return json([]);
      if (path === "/api/household") return json({ name: "The Sample Household", time_zone: "Australia/Melbourne", members: [] });
      return json({ message: "unexpected" }, 404);
    }),
  );
  await renderAppAt("/settings/access-tokens");
  expect(await screen.findByText(/connection is off/)).toBeInTheDocument();
});
