import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import type { BuildUpModel } from "@/lib/charts/build-up";
import { longDate } from "@/lib/due-cards";
import { toApiError } from "@/lib/household";
import { formatMoney, fromMinor, toMinor } from "@/lib/money";

export type Lease = components["schemas"]["LeaseOut"];
export type LeaseInput = components["schemas"]["LeaseIn"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

/** Existing leases (quotes are never listed), optionally those packaged from one Salary. */
export async function fetchLeases(incomeStreamId?: number): Promise<Lease[]> {
  const { data, error, response } = await client.GET("/api/leases", {
    params: { query: incomeStreamId === undefined ? {} : { income_stream_id: incomeStreamId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** The Library Link kind a Lease or a Lease quote has its documents under (ADR-0026 section 3). */
export const LEASE_KIND = "obligation";

/** Which of the two a form, card or request is for: a Lease in force, or a Lease quote (a candidate). */
export type LeaseKind = "lease" | "quote";

/** Lease quotes on a Salary, never part of a household figure. */
export async function fetchLeaseQuotes(incomeStreamId?: number): Promise<Lease[]> {
  const { data, error, response } = await client.GET("/api/lease-quotes", {
    params: { query: incomeStreamId === undefined ? {} : { income_stream_id: incomeStreamId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function createLease(input: LeaseInput, kind: LeaseKind = "lease"): Promise<Lease> {
  const { data, error, response } =
    kind === "quote"
      ? await client.POST("/api/lease-quotes", { body: input })
      : await client.POST("/api/leases", { body: input });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function updateLease(id: number, input: LeaseInput, kind: LeaseKind = "lease"): Promise<Lease> {
  const { data, error, response } =
    kind === "quote"
      ? await client.PUT("/api/lease-quotes/{quote_id}", { params: { path: { quote_id: id } }, body: input })
      : await client.PUT("/api/leases/{lease_id}", { params: { path: { lease_id: id } }, body: input });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function deleteLease(id: number, kind: LeaseKind = "lease"): Promise<void> {
  const { error, response } =
    kind === "quote"
      ? await client.DELETE("/api/lease-quotes/{quote_id}", { params: { path: { quote_id: id } } })
      : await client.DELETE("/api/leases/{lease_id}", { params: { path: { lease_id: id } } });
  if (!response.ok) throw toApiError(error, response.status);
}

export type AcceptanceWarning = components["schemas"]["AcceptanceWarningOut"];

/** What accepting the quote would warn about (an overlapping Lease, no start date); writes nothing. */
export async function fetchAcceptance(quoteId: number): Promise<AcceptanceWarning[]> {
  const { data, error, response } = await client.GET("/api/lease-quotes/{quote_id}/acceptance", {
    params: { path: { quote_id: quoteId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data.warnings;
}

/** Make the quote a Lease: its status changes, nothing else does. */
export async function acceptLeaseQuote(quoteId: number): Promise<Lease> {
  const { data, error, response } = await client.POST("/api/lease-quotes/{quote_id}/accept", {
    params: { path: { quote_id: quoteId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data.lease;
}

export const FREQUENCIES = [
  { key: "weekly", label: "Weekly", noun: "week" },
  { key: "fortnightly", label: "Fortnightly", noun: "fortnight" },
  { key: "monthly", label: "Monthly", noun: "month" },
] as const;

/** "fortnight" for "fortnightly": the pay period in a sentence. */
export const periodNoun = (frequency: string): string =>
  FREQUENCIES.find((f) => f.key === frequency)?.noun ?? frequency;

const negate = (amount: string): string => fromMinor(-(toMinor(amount) ?? 0n));

/**
 * One pay period as a `build-up` (ADR-0031, view `lease.pay-flow`): pay before packaging, less the
 * pre-tax portion, tax and other deductions (the balance), and the post-tax portion, down to
 * take-home. Every figure is the API's exact string; the balance is derived on the server so the
 * steps add up to the cent (`reconciles` holds by construction).
 */
export function payFlowModel(lease: Pick<Lease, "flow">): BuildUpModel {
  const f = lease.flow;
  return {
    steps: [
      { key: "gross", name: "Pay before packaging", kind: "start", amount: f.gross },
      { key: "pre_tax", name: "Pre-tax packaging", kind: "delta", amount: negate(f.pre_tax) },
      { key: "tax", name: "Tax and other", kind: "delta", amount: negate(f.tax_and_other) },
      { key: "post_tax", name: "Post-tax lease", kind: "delta", amount: negate(f.post_tax) },
      { key: "take_home", name: "Take-home", kind: "end", amount: f.take_home },
    ],
  };
}

/** The one thing to notice, in plain words (and exact figures). */
export function payFlowHeadline(lease: Pick<Lease, "flow" | "frequency" | "member_name">): string {
  const f = lease.flow;
  const noun = periodNoun(lease.frequency);
  const first = lease.member_name.split(" ")[0];
  return `Of ${first}'s ${formatMoney(f.gross)} a ${noun} before packaging, ${formatMoney(f.pre_tax)} comes out before tax and ${formatMoney(f.post_tax)} after it, leaving ${formatMoney(f.take_home)} take-home.`;
}

/** The remaining term in words, from the dates entered (never from a payslip). */
export function termText(lease: Pick<Lease, "term" | "frequency" | "end_on">): string {
  const { state, payments_left: left } = lease.term;
  const noun = periodNoun(lease.frequency);
  if (state === "ended") return `Ended on ${longDate(lease.end_on)}`;
  if (state === "undated" || left === null) return "No dates entered";
  const count = `${left} ${noun}${left === 1 ? "" : "s"}`;
  return state === "not_started" ? `Not started: ${count} in all` : `About ${count} left`;
}

/** The residuals due, as one exact total (integer cents) for the Position's commitment note. */
export function residualTotal(leases: Pick<Lease, "residual">[]): string {
  return fromMinor(leases.reduce((sum, l) => sum + (toMinor(l.residual) ?? 0n), 0n));
}
