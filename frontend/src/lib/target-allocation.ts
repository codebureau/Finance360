import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import type { ShareRow } from "@/lib/charts/share";
import type { ComparisonModel } from "@/lib/charts/comparison";
import { toneOf } from "@/lib/entity-colour";
import { labelTone } from "@/lib/exposure-chart";
import { percentToPpm, type ExposureDimension, type Rollup } from "@/lib/exposure";
import { toApiError } from "@/lib/household";
import { formatMoney } from "@/lib/money";

/**
 * The Household target allocation, the gap against it and the concentration highlight (ADR-0030
 * section 9). Pure helpers are unit-tested without a canvas. Money rule: every amount shown is the
 * API's exact string through `formatMoney`; the entry form's running total is integer ppm.
 */

export type TargetAllocation = components["schemas"]["TargetAllocationOut"];
export type Gap = components["schemas"]["GapOut"];
export type GapRow = components["schemas"]["GapRowOut"];
export type Concentration = Rollup["concentration"];

const PPM = 1_000_000;

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

export async function fetchTargetAllocation(): Promise<TargetAllocation> {
  const { data, error, response } = await client.GET("/api/target-allocation");
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** Replace the whole target; a blank entry is none, and no entries clears it. */
export async function setTargetAllocation(entries: Record<string, string>): Promise<TargetAllocation> {
  const weights = Object.entries(entries).map(([label_key, percent]) => ({ label_key, percent }));
  const { data, error, response } = await client.PUT("/api/target-allocation", { body: { weights } });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function setConcentrationThreshold(percent: string): Promise<void> {
  const { data, error, response } = await client.PUT("/api/concentration-threshold", { body: { percent } });
  if (!data) throw toApiError(error, response.status);
}

export async function fetchTargetGap(asAt: string | undefined): Promise<Gap> {
  const { data, error, response } = await client.GET("/api/look-through/gap", {
    params: { query: asAt ? { on: asAt } : {} },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

// --- the entry form's running total --------------------------------------------------------------

/** What the entered percents total and how the server will judge it: exactly 100%, or not. */
export function judgeTarget(texts: string[]): {
  totalPpm: number;
  state: "empty" | "exact" | "short" | "over" | "invalid";
  differencePpm: number;
} {
  const entered = texts.map((t) => t.trim()).filter((t) => t !== "");
  if (entered.length === 0) return { totalPpm: 0, state: "empty", differencePpm: -PPM };
  const parsed = entered.map((t) => percentToPpm(t));
  if (parsed.some((p) => p === null)) return { totalPpm: 0, state: "invalid", differencePpm: 0 };
  const totalPpm = parsed.reduce<number>((sum, p) => sum + (p ?? 0), 0);
  const differencePpm = totalPpm - PPM;
  const state = differencePpm === 0 ? "exact" : differencePpm < 0 ? "short" : "over";
  return { totalPpm, state, differencePpm };
}

// --- the gap card ----------------------------------------------------------------------------------

const isLabel = (r: GapRow) => r.kind === "label";

/** Plain words for what to notice: the asset class furthest from its target, in points and money. */
export function gapHeadline(gap: Gap): string {
  const labels = gap.rows.filter(isLabel);
  if (!gap.target_set) return "No target allocation is set.";
  if (labels.length === 0) return "Nothing is analysed yet, so there is nothing to compare with your target.";
  const far = labels.reduce((a, b) => (Math.abs(b.gap?.amount_minor ?? 0) > Math.abs(a.gap?.amount_minor ?? 0) ? b : a));
  const minor = far.gap?.amount_minor ?? 0;
  if (minor === 0) return "Your mix matches your target exactly.";
  const points = (far.gap_points ?? "0").replace(/^-/, "");
  const money = formatMoney((far.gap?.amount ?? "0").replace(/^-/, ""), far.gap?.currency);
  return `${far.name} is ${points} points ${minor > 0 ? "above" : "below"} your target (${money}), the furthest of any asset class.`;
}

/**
 * What the comparison leaves out: value with no profile, not classified or unallocated has no asset
 * class, so the mix and the target are shares of the rest. Null when nothing is left out.
 */
export function leftOutNote(gap: Gap): string | null {
  if (!gap.target_set || gap.rows.length === 0) return null;
  if (gap.compared.amount_minor >= gap.analysed.amount_minor || gap.left_out_percent === null) return null;
  return `${gap.left_out_percent}% of the analysed value has no asset class (no profile, not classified or unallocated), so it is not compared. The mix and the target are shares of the rest.`;
}

/** Actual and target, in money, for each asset class (the `comparison` shape, ADR-0031). */
export function gapModel(gap: Gap): ComparisonModel {
  const labels = gap.rows.filter(isLabel);
  return {
    items: labels.map((r) => ({ key: r.key ?? "", name: r.name, tone: toneOf("asset-class", r.key ?? "") })),
    measures: [
      { key: "actual", name: "Actual", values: labels.map((r) => r.actual.amount) },
      { key: "target", name: "Target", values: labels.map((r) => r.target?.amount ?? null) },
    ],
  };
}

/** A signed number of points for the table: an explicit plus on an excess. */
export function signedPoints(points: string | null): string {
  if (points === null) return "";
  return points.startsWith("-") || /^0(\.0+)?$/.test(points) ? points : `+${points}`;
}

// --- the concentration card ----------------------------------------------------------------------

const joinNames = (names: string[]) =>
  names.length <= 2 ? names.join(" and ") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;

export function concentrationHeadline(c: Concentration, dimensionName: string): string {
  if (c.top.length === 0) return `Nothing is analysed by ${dimensionName.toLowerCase()} yet, so there is no exposure to rank.`;
  const above = c.top.filter((x) => x.above);
  const line = `${c.threshold_percent}%`;
  if (above.length === 0)
    return `The largest is ${c.top[0].name} at ${c.top[0].percent}% of the analysed value, below your ${line} line.`;
  return `${joinNames(above.map((x) => x.name))} ${above.length === 1 ? "is" : "are"} above your ${line} line, ${above.length === 1 ? "at" : "the largest at"} ${above[0].percent}% of the analysed value.`;
}

/** The top exposures as chart rows (the Dimension's own label colours). */
export function concentrationRows(c: Concentration, dimensionKey: string, vocab: ExposureDimension[]): ShareRow[] {
  return c.top.map((x) => ({
    key: x.key,
    name: x.name,
    ppm: percentToPpm(x.percent ?? "0") ?? 0,
    percentText: `${x.percent}%`,
    amountText: formatMoney(x.amount.amount, x.amount.currency),
    tone: labelTone(dimensionKey, x.key, vocab),
  }));
}
