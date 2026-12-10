import type { BuildUpModel } from "@/lib/charts/build-up";
import { formatMoney, fromMinor, toMinor } from "@/lib/money";
import type { ModelledPay } from "@/lib/tax";

/**
 * The take-home a leased Salary works out to (Income reconciliation, view `tax.modelled-pay`, shape
 * `build-up`, form `waterfall`, no switch). Pure over the API response: every figure is the API's
 * exact string and the running total is worked out in integer cents.
 */

const negate = (amount: string): string => fromMinor(-(toMinor(amount) ?? 0n));

/** Total pay before packaging, less the pre-tax part, tax and the post-tax part, down to take-home.
 * `null` when the tax could not be estimated for the year (there is nothing to draw to). */
export function modelledPayModel(m: ModelledPay): BuildUpModel | null {
  if (m.tax === null || m.take_home === null) return null;
  return {
    steps: [
      { key: "total", name: "Pay before packaging", kind: "start", amount: m.total_pay },
      { key: "pre_tax", name: "Pre-tax packaging", kind: "delta", amount: negate(m.pre_tax_packaging) },
      { key: "tax", name: "Tax (modelled)", kind: "delta", amount: negate(m.tax) },
      { key: "post_tax", name: "Post-tax lease", kind: "delta", amount: negate(m.post_tax_lease) },
      { key: "take_home", name: "Modelled take-home", kind: "end", amount: m.take_home },
    ],
  };
}

/** The sign in words: "more than" or "less than" the modelled figure, or "the same as". */
function against(diff: string): string {
  const cents = toMinor(diff) ?? 0n;
  if (cents === 0n) return "the same as";
  return cents > 0n ? "more than" : "less than";
}

/** The one thing to notice, in plain words. */
export function modelledPayHeadline(m: ModelledPay, firstName: string): string {
  if (m.take_home === null) {
    return `${firstName}'s pay before packaging is ${formatMoney(m.total_pay)}; tax could not be worked out for this year, so take-home is not modelled.`;
  }
  const lead = `${firstName}'s lease model works out take-home of ${formatMoney(m.take_home)} a year.`;
  const parts: string[] = [];
  if (m.unreconciled_vs_received !== null && m.net_pay_received !== null) {
    parts.push(
      `The income statement's net pay of ${formatMoney(m.net_pay_received)} is ${against(m.unreconciled_vs_received)} that`,
    );
  }
  if (m.unreconciled_vs_entered !== null && m.entered_take_home !== null) {
    parts.push(
      `the entered take-home of ${formatMoney(m.entered_take_home)} is ${against(m.unreconciled_vs_entered)} that`,
    );
  }
  if (parts.length === 0) return `${lead} Nothing to compare it with: no net pay or take-home is entered.`;
  const joined = parts.join("; ");
  return `${lead} ${joined.charAt(0).toUpperCase()}${joined.slice(1)}.`;
}
