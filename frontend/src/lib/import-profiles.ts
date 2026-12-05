import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import { toApiError } from "@/lib/household";

export type ImportProfileSummary = components["schemas"]["ImportProfileSummaryOut"];
export type ImportProfileDetail = components["schemas"]["ImportProfileDetailOut"];
export type ImportProfileReview = components["schemas"]["ImportProfileReviewOut"];
export type ImportProfileReport = components["schemas"]["ImportProfileReportOut"];
export type ImportProfileActivated = components["schemas"]["ImportProfileActivatedOut"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

export const IMPORT_PROFILES_KEY = ["import-profiles"] as const;

export async function fetchImportProfiles(): Promise<ImportProfileSummary[]> {
  const { data, error, response } = await client.GET("/api/import-profiles");
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function fetchImportProfile(id: number): Promise<ImportProfileDetail> {
  const { data, error, response } = await client.GET("/api/import-profiles/{profile_id}", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function fetchShippedImportProfile(key: string): Promise<ImportProfileDetail> {
  const { data, error, response } = await client.GET("/api/import-profiles/shipped/{key}", {
    params: { path: { key } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** A saved profile re-run, live, over the Library file it was tested on. Nothing is stored. */
export async function reviewImportProfile(id: number): Promise<ImportProfileReview> {
  const { data, error, response } = await client.GET("/api/import-profiles/{profile_id}/review", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function activateImportProfile(id: number): Promise<ImportProfileActivated> {
  const { data, error, response } = await client.POST("/api/import-profiles/{profile_id}/activate", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function retireImportProfile(id: number): Promise<ImportProfileDetail> {
  const { data, error, response } = await client.POST("/api/import-profiles/{profile_id}/retire", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** The kinds a target holds, in the owner's words. */
export const KIND_TEXT: Record<string, string> = {
  concessional_contribution: "Concessional contributions",
  non_concessional_contribution: "Non-concessional contributions",
  division_293_release: "Division 293 releases",
  roll_in: "Roll ins",
  roll_out: "Roll outs",
  fee: "Fees",
};

/** Skipped-row reasons, as the staged Import page says them. */
export const SKIP_TEXT: Record<string, string> = {
  blank: "blank lines",
  undated: "rows with no date",
  zero_amount: "zero-amount rows",
  skipped_type: "rows of an ignored type",
};

/** Errored-row reasons, in words that never include a cell. */
export const ERROR_TEXT: Record<string, string> = {
  bad_date: "a date the profile does not list",
  bad_amount: "an amount that is not a number",
  too_many_decimals: "more decimal places than the currency",
  both_or_neither: "debit and credit columns that do not hold exactly one figure",
  sign_unexpected: "a sign that does not suit its type",
  amount_too_large: "an amount too large to hold",
};

/** What stops a profile being activated, in words. */
export const BLOCKING_TEXT: Record<string, string> = {
  header_not_found: "The file no longer has the header the profile recognises.",
  errored_row: "A row could not be read.",
  unmapped_type: "A Type in the file is not mapped or skipped.",
  nothing_read: "No row was read.",
  no_dated_row: "No row has a date, so there is no Coverage.",
};

export const WARNING_TEXT: Record<string, string> = {
  skipped_rows: "Some rows were skipped (counted below).",
  mixed_date_order: "The rows are in no date order (neither oldest nor newest first).",
  short_coverage: "The file covers under a month, so it may be an export that is too short.",
  also_claimed: "Another active profile also recognises this file.",
};

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "5 Jul 2026" from an ISO date: no locale and no time zone, so it reads the same everywhere. */
export function shortDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** The one plain sentence a review leads with: what the profile reads from its file. */
export function reportHeadline(report: ImportProfileReport, targetTitle: string): string {
  if (!report.header_found) return "The file does not have the header this profile recognises, so it reads nothing.";
  const total = report.read + report.unmapped_rows + sumOf(report.errored) + sumOf(report.skipped);
  const parts = [`Reads ${report.read} of ${plural(total, "row", "rows")} as ${targetTitle}`];
  if (report.coverage_from && report.coverage_to) {
    parts.push(`covering ${shortDate(report.coverage_from)} to ${shortDate(report.coverage_to)}`);
  }
  const skipped = sumOf(report.skipped);
  const errored = sumOf(report.errored);
  const extra = [];
  if (skipped) extra.push(`${skipped} skipped`);
  if (errored) extra.push(`${errored} could not be read`);
  if (report.unmapped_rows) extra.push(`${report.unmapped_rows} of a Type it does not map`);
  return `${parts.join(", ")}${extra.length ? `; ${extra.join(", ")}` : ""}.`;
}

export const sumOf = (counts: Record<string, number>): number => Object.values(counts).reduce((a, b) => a + b, 0);
