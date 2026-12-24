import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import { toApiError } from "@/lib/household";
import { financialYearLabel } from "@/lib/tax";

export type SuperReturns = components["schemas"]["SuperReturnsOut"];
export type YearReturn = components["schemas"]["YearReturnOut"];
export type PlanReturn = components["schemas"]["PlanReturnOut"];
export type ReturnFigure = components["schemas"]["ReturnOut"];
export type OptionMixReturn = components["schemas"]["OptionMixReturnOut"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

export async function fetchSuperReturns(accountId: number): Promise<SuperReturns> {
  const { data, error, response } = await client.GET("/api/accounts/{account_id}/super-returns", {
    params: { path: { account_id: accountId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** A rate in ppm as a percent to two places, by integer arithmetic (display only; half away from zero). */
export function percentText(ppm: number): string {
  const hundredths = Math.floor((Math.abs(ppm) + 50) / 100);
  const sign = ppm < 0 && hundredths > 0 ? "-" : "";
  return `${sign}${Math.floor(hundredths / 100)}.${String(hundredths % 100).padStart(2, "0")}%`;
}

/** Why a figure was not worked out, in words (the API sends codes). */
const REASONS: Record<string, string> = {
  no_opening: "Not calculated: no opening balance",
  denominator_not_positive: "Not calculated: the money out was larger than the base",
  out_of_range: "Not meaningful",
};

export function reasonText(reason: string): string {
  return REASONS[reason] ?? "Not calculated";
}

/** The figure as text, or the reason there is none. */
export function figureText(figure: ReturnFigure): string {
  return figure.ppm === null ? reasonText(figure.reason ?? "") : percentText(figure.ppm);
}

/** What the Plan return could not be, in words (`status` other than `ok`). */
export function planStatusText(plan: PlanReturn): string {
  switch (plan.status) {
    case "no_statement":
      return "There is no Super statement yet, so there is no mix to read the plan's assumption from.";
    case "no_likely_scenario":
      return "There is no Likely Scenario, so there is no plan assumption to show.";
    case "assumptions_missing":
      return `The plan's Assumptions are incomplete: ${plan.problems.join(" ")}`;
    default:
      return "";
  }
}

/** The Option-mix return as text, or the reason there is none (the API sends codes). */
export function optionMixText(mix: OptionMixReturn): string {
  if (mix.ppm !== null) return percentText(mix.ppm);
  switch (mix.reason) {
    case "no_options":
      return "No option mix on this statement";
    case "no_option_value":
      return "Not calculated: no option value";
    case "incomplete":
      return `Incomplete: enter the published return for ${mix.missing.join(", ")}`;
    default:
      return "Not calculated";
  }
}

/** A gap in ppm as percentage points to two places, unsigned (display only). */
export const pointsText = (ppm: number) => `${percentText(Math.abs(ppm)).replace("%", "")} percentage points`;

/** The message for a flagged gap, naming the usual causes (the API sends the list); else `null`. */
export function gapMessage(y: YearReturn): string | null {
  const { gap, own_return: own, option_mix_return: mix } = y;
  if (!gap.flagged || gap.ppm === null || own.ppm === null || mix.ppm === null) return null;
  const side = gap.ppm > 0 ? "above" : "below";
  return (
    `In ${yearName(y.financial_year)} the Own return (${percentText(own.ppm)}) is ${pointsText(gap.ppm)} ${side} ` +
    `the Option-mix return (${percentText(mix.ppm)}). Usual causes: ${gap.causes.join("; ")}. ` +
    "The fund's published return is net of its own fees and tax, and the simple method is not date-weighted."
  );
}

export const yearName = (year: number) => financialYearLabel(year);

/** The one thing to notice, for the latest year that has an Own return. */
export function superReturnsHeadline(data: SuperReturns): string {
  if (data.years.length === 0) return "No Super statement yet, so there is no return to show.";
  const latest = data.years[0];
  const plan = data.plan_return.status === "ok" ? data.plan_return.rate : null;
  const own = latest.own_return;
  const label = yearName(latest.financial_year);
  if (own.ppm === null) {
    const why = reasonText(own.reason ?? "").toLowerCase();
    return plan?.ppm != null
      ? `${label}: ${why}. The plan assumes about ${percentText(plan.ppm)}.`
      : `${label}: ${why}.`;
  }
  return plan?.ppm != null
    ? `In ${label} your super earned about ${percentText(own.ppm)}; the plan assumes about ${percentText(plan.ppm)}.`
    : `In ${label} your super earned about ${percentText(own.ppm)}.`;
}
