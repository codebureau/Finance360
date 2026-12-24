import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import { toApiError } from "@/lib/household";
import { OUTFLOW_FIELDS, RECEIVED_FIELDS, ROLL_FIELDS } from "@/lib/super-statements";
import { STATEMENT_GROUPS } from "@/lib/tax";

export type ProfileSummary = components["schemas"]["ProfileSummaryOut"];
export type ProfileDetail = components["schemas"]["ProfileDetailOut"];
export type ProfileTest = components["schemas"]["ProfileTestOut"];
export type ProfileActivated = components["schemas"]["ProfileActivatedOut"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

export const PROFILES_KEY = ["document-profiles"] as const;

export async function fetchProfiles(): Promise<ProfileSummary[]> {
  const { data, error, response } = await client.GET("/api/document-profiles");
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function fetchProfile(id: number): Promise<ProfileDetail> {
  const { data, error, response } = await client.GET("/api/document-profiles/{profile_id}", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function fetchShippedProfile(key: string): Promise<ProfileDetail> {
  const { data, error, response } = await client.GET("/api/document-profiles/shipped/{key}", {
    params: { path: { key } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** A saved profile re-run, live, over the document it was tested on. Nothing is stored. */
export async function reviewProfile(id: number): Promise<ProfileTest> {
  const { data, error, response } = await client.GET("/api/document-profiles/{profile_id}/review", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** Validate a pasted draft and read a Library document with it. Nothing is stored. */
export async function testProfile(profileJson: string, documentId: number): Promise<ProfileTest> {
  const { data, error, response } = await client.POST("/api/document-profiles/test", {
    body: { profile_json: profileJson, document_id: documentId },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** Save a pasted draft as a Proposed profile (it is tested again on the server). */
export async function saveProfile(profileJson: string, documentId: number): Promise<ProfileDetail> {
  const { data, error, response } = await client.POST("/api/document-profiles", {
    body: { profile_json: profileJson, document_id: documentId },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function activateProfile(id: number): Promise<ProfileActivated> {
  const { data, error, response } = await client.POST("/api/document-profiles/{profile_id}/activate", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function retireProfile(id: number): Promise<ProfileDetail> {
  const { data, error, response } = await client.POST("/api/document-profiles/{profile_id}/retire", {
    params: { path: { profile_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** How the screen names a status, and the Badge variant that goes with it (same state, same badge). */
export const STATUS: Record<string, { label: string; variant: "ok" | "info" | "flagged" | "closed" }> = {
  shipped: { label: "Shipped", variant: "info" },
  proposed: { label: "Proposed", variant: "flagged" },
  active: { label: "Active", variant: "ok" },
  retired: { label: "Retired", variant: "closed" },
  failed_to_load: { label: "Failed to load", variant: "flagged" },
  draft: { label: "Draft", variant: "info" },
};

export const SOURCE_TEXT: Record<string, string> = {
  shipped: "Shipped with Finance360",
  pasted: "Pasted in Settings",
  mcp: "Proposed over MCP",
  ai: "Proposed by the AI",
};

/** Why a figure was not found, in words. */
export const NOT_FOUND_TEXT: Record<string, string> = {
  label_not_found: "its label is not in the document",
  ambiguous: "its label matches more than once",
  no_value: "the label has no value beside it",
  section_not_found: "its section is not in the document",
  not_an_amount: "what is beside it is not an amount",
  not_a_year: "what is beside it is not a year",
  negative: "it is negative and the profile does not allow that",
  not_negative: "it is printed positive, but the profile expects it printed negative",
  too_few_figures: "the line has fewer figures than the profile asks for",
  too_long: "the text beside it is too long",
  not_a_date: "what is beside it is not a full date",
  // A table, or one of its cells.
  header_not_found: "its header line is not in the document",
  no_positions: "pasted text has no page positions, which a table needs",
  no_rows: "no row sits beneath its header",
  too_many_rows: "it has more rows than are read",
  empty: "the cell is empty",
  not_a_number: "it is not a number",
  not_a_percent: "it is not a percentage",
  too_precise: "it has more decimal places than the form takes, and is not rounded",
  out_of_range: "it is above 100%",
  unmapped_label: "the profile does not map this wording",
};

const TAX_NAMES: Record<string, string> = {
  period: "Period",
  ...Object.fromEntries(STATEMENT_GROUPS.flatMap((g) => g.fields).map((f) => [f.key, f.name])),
};

const SUPER_NAMES: Record<string, string> = {
  period: "Period",
  ...Object.fromEntries([...ROLL_FIELDS, ...OUTFLOW_FIELDS, ...RECEIVED_FIELDS].map((f) => [f.key, f.label])),
};

/** The form's name for a field of a Fill target; the key itself where the form is not known here. */
const LEASE_NAMES: Record<string, string> = {
  frequency: "Pay period",
  payment: "Payment",
  pre_tax_portion: "Pre-tax portion",
  post_tax_portion: "Post-tax portion",
  running_costs: "Running costs",
  residual: "Residual",
  taxable_value: "Taxable value",
  start_on: "Starts",
  end_on: "Ends",
};

const SALARY_NAMES: Record<string, string> = {
  frequency: "Pay frequency",
  gross_pay: "Gross pay for the period",
  pre_tax_packaging: "Pre-tax packaging",
  taxable_pay: "Taxable pay",
  post_tax_lease: "Post-tax lease deduction",
  ytd_gross: "Gross pay, year to date",
  ytd_tax_withheld: "Tax withheld, year to date",
};

export function fieldName(target: string, key: string): string {
  if (target === "position.super_statement") return SUPER_NAMES[key] ?? key;
  if (target === "projection.lease") return LEASE_NAMES[key] ?? key;
  if (target === "projection.salary") return SALARY_NAMES[key] ?? key;
  if (target === "reference.exposure_profile") return key === "as_at" ? "As at" : key;
  return target === "tax.income_statement" ? (TAX_NAMES[key] ?? key) : key;
}

/** The name of a row group (what a table fills) and of its columns, for the screen. */
const GROUP_NAMES: Record<string, string> = {
  options: "Investment options",
  asset_class: "Asset class weights",
  region: "Region weights",
  sector: "Sector weights",
  exposure_currency: "Exposure currency weights",
};
const COLUMN_NAMES: Record<string, string> = {
  name: "Name",
  units: "Units",
  unit_price: "Unit price",
  value: "Value",
  published_return: "Published return",
  label: "Label",
  weight: "Weight",
};
export const groupName = (key: string) => GROUP_NAMES[key] ?? key;
export const columnName = (key: string) => COLUMN_NAMES[key] ?? key;

/**
 * A row check's integer (minor units or parts per million) as signed text, by integer arithmetic
 * only: never a float. Minor units are shown to two places (the form's currency), ppm as a percent.
 */
export function residualText(value: number, unit: string | null | undefined): string {
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);
  if (unit === "ppm") {
    const frac = String(abs % 10000).padStart(4, "0").replace(/0+$/, "");
    return `${sign}${Math.floor(abs / 10000)}${frac ? `.${frac}` : ""}%`;
  }
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

/** Whether a reading is good enough to save or activate. */
export const usable = (outcome: string) => outcome === "ok" || outcome === "warnings";
