import { formatMoney } from "@/lib/money";
import type { FringeBenefit } from "@/lib/tax";

/** The source in words, for the badge (ADR-0037 sections 3 and 4). */
export const FRINGE_SOURCE: Record<FringeBenefit["source"], string> = {
  record: "From the income statement",
  lease_derived: "Lease-derived",
  not_captured: "Not worked out",
};

/** The one thing to notice, in plain words. Pure over the API response. */
export function fringeHeadline(item: FringeBenefit, firstName: string, year: string): string {
  const predicted = item.prediction;
  if (item.source === "record") {
    const lease = predicted ? ` The lease works out to ${formatMoney(predicted.amount)}.` : "";
    return `${firstName}'s income statement states ${formatMoney(item.amount ?? "0.00")} of reportable fringe benefits for FY ${year}, and it is used.${lease}`;
  }
  if (item.source === "not_captured" || predicted === null) {
    return `${firstName} has a novated lease in force, but the FBT figures for FY ${year} are not captured, so nothing is worked out.`;
  }
  if (predicted.below_threshold) {
    return `${firstName}'s lease leaves ${formatMoney(predicted.taxable_after_contribution)} of taxable value after the contribution, which is not above the reporting threshold, so nothing is reported.`;
  }
  return `${firstName}'s lease works out to ${formatMoney(predicted.amount)} of reportable fringe benefits for FY ${year}.`;
}
