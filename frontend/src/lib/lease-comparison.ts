import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import type { ComparisonModel } from "@/lib/charts/comparison";
import { toneOf } from "@/lib/entity-colour";
import { toApiError } from "@/lib/household";
import { formatMoney, fromMinor, toMinor } from "@/lib/money";
import { financialYearLabel } from "@/lib/tax";

export type LeaseComparison = components["schemas"]["LeaseComparisonOut"];
export type ComparedOption = components["schemas"]["ComparedOptionOut"];
export type ComparedFigure = components["schemas"]["ComparedFigureOut"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

/** One Salary's quotes against No lease and the current Lease, for a year (the default when omitted). */
export async function fetchLeaseComparison(incomeStreamId: number, financialYear?: number): Promise<LeaseComparison> {
  const { data, error, response } = await client.GET("/api/lease-quotes/comparison", {
    params: {
      query: {
        income_stream_id: incomeStreamId,
        ...(financialYear === undefined ? {} : { financial_year: financialYear }),
      },
    },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** The options a comparison draws as bars: everything but the No lease baseline (zero by definition). */
export const compared = (c: LeaseComparison): ComparedOption[] => c.options.filter((o) => o.kind !== "no_lease");

const absText = (amount: string): string => {
  const minor = toMinor(amount);
  return minor === null ? amount : formatMoney(fromMinor(minor < 0n ? -minor : minor));
};
const sign = (amount: string): number => {
  const minor = toMinor(amount);
  return minor === null || minor === 0n ? 0 : minor < 0n ? -1 : 1;
};

/** "leaves about 5,000.00 a year less in your pocket than no lease, and cuts tax by 1,200.00". */
function effect(o: ComparedOption, per: string): string | null {
  const given = o.take_home_given_up?.amount;
  const saved = o.tax_saved?.amount;
  if (given === null || given === undefined || saved === null || saved === undefined) return null;
  const pocket = sign(given) >= 0 ? "less" : "more";
  const tax = sign(saved) >= 0 ? "cuts tax by" : "raises tax by";
  return per
    ? `leaves about ${absText(given)} ${pocket} in your pocket than no lease ${per}, and ${tax} ${absText(saved)}`
    : `leaves about ${absText(given)} a year ${pocket} in your pocket than no lease, and ${tax} ${absText(saved)}`;
}

const subject = (o: ComparedOption): string => (o.kind === "current" ? "Keeping the current lease" : o.name);

/**
 * The one thing to notice, in plain words (and exact figures): the quote that leaves the most in
 * your pocket leads, then every other option in brief. Says so plainly where there is nothing to
 * compare (no tax tables, no quotes, no Salary in force).
 */
export function comparisonHeadline(c: LeaseComparison): string {
  if (c.salary_days === 0) return `The Salary is not in force in FY ${financialYearLabel(c.financial_year)}, so there is nothing to compare.`;
  if (!c.tax_available)
    return `FY ${financialYearLabel(c.financial_year)} has no tax tables yet, so take-home and tax are not compared. The packaging that needs none is below.`;
  const quotes = c.options.filter((o) => o.kind === "quote");
  if (quotes.length === 0) return "There are no quotes on this Salary to compare. Add one on the Salary.";
  const ranked = [...quotes].sort((a, b) => (toMinor(a.take_home_given_up?.amount ?? "0") ?? 0n) < (toMinor(b.take_home_given_up?.amount ?? "0") ?? 0n) ? -1 : 1);
  const best = ranked[0];
  const lead = effect(best, best.lease_days < c.year_days ? `in FY ${financialYearLabel(c.financial_year)} (part of the year)` : "");
  if (lead === null) return "Take-home and tax are not available for this year.";
  const rest = c.options
    .filter((o) => o.kind !== "no_lease" && o.key !== best.key)
    .map((o) => {
      const given = o.take_home_given_up?.amount;
      const saved = o.tax_saved?.amount;
      if (given === null || given === undefined || saved === null || saved === undefined) return null;
      return `${subject(o)}: ${absText(given)} ${sign(given) >= 0 ? "less" : "more"}, tax ${sign(saved) >= 0 ? "cut" : "raised"} by ${absText(saved)}.`;
    })
    .filter((t): t is string => t !== null);
  return [`${best.name} ${lead}.`, ...rest].join(" ");
}

/** What is drawn: per option (not No lease), take-home given up and tax cut, both against No lease. */
export function comparisonModel(c: LeaseComparison): ComparisonModel {
  const rows = compared(c);
  return {
    items: rows.map((o, i) => ({ key: o.key, name: o.name, tone: toneOf("scenario", o.key, i) })),
    measures: [
      { key: "given_up", name: "Take-home given up", values: rows.map((o) => o.take_home_given_up?.amount ?? null) },
      { key: "tax_saved", name: "Tax cut", values: rows.map((o) => o.tax_saved?.amount ?? null) },
    ],
  };
}

/** The common gap, once: the Salary's entered take-home against the modelled one, stated in words. */
export function gapText(c: LeaseComparison): string | null {
  const gap = c.common_gap;
  if (!gap) return null;
  const direction = sign(gap.gap) === 0 ? "the same as" : sign(gap.gap) > 0 ? `${absText(gap.gap)} more than` : `${absText(gap.gap)} less than`;
  return `The take-home you entered for the Salary is ${direction} the modelled take-home for ${gap.baseline_name} (entered ${formatMoney(gap.entered_take_home)}, modelled ${formatMoney(gap.modelled_take_home)}). That gap is the same in every column, so it is stated once here and not in each: the model leaves out deductions, offsets, HELP and other income.`;
}

/** A sentence for each option whose lease is in force for only part of the year (not annualised). */
export function partYearNotes(c: LeaseComparison): string[] {
  return c.options
    .filter((o) => o.kind !== "no_lease" && o.lease_days > 0 && o.lease_days < c.year_days)
    .map((o) => `${o.name} is in force for ${o.lease_days} of ${c.year_days} days of this year, so its figures are for those days, not a full year.`);
}

/** The figures an option shows, in table order. */
export const FIGURE_ROWS: { key: keyof ComparedOption; label: string }[] = [
  { key: "pay_before_packaging", label: "Pay before packaging" },
  { key: "pre_tax_packaging", label: "Pre-tax packaging" },
  { key: "taxable_salary", label: "Taxable salary" },
  { key: "tax", label: "Tax" },
  { key: "post_tax_lease", label: "Post-tax lease" },
  { key: "take_home", label: "Modelled take-home" },
  { key: "take_home_given_up", label: "Take-home given up (against no lease)" },
  { key: "tax_saved", label: "Tax cut (against no lease)" },
];

export const SOURCE_TEXT: Record<string, string> = {
  entered: "Entered on the Salary",
  lease_derived: "Worked out from the lease",
  rule_figure: "From the Rule pack's figures",
  calculated: "Calculated from the lines above",
};
