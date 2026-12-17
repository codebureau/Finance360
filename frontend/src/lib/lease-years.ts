import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import type { SeriesModel } from "@/lib/charts/series";
import { toneOf } from "@/lib/entity-colour";
import { toApiError } from "@/lib/household";
import { formatMoney, toMinor } from "@/lib/money";

export type LeaseYears = components["schemas"]["LeaseYearsOut"];
export type YearRow = components["schemas"]["YearRowOut"];
export type YearPoint = components["schemas"]["YearPointOut"];

const client = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

/** Take-home given up for each financial year across the longest term (#184). */
export async function fetchLeaseYears(incomeStreamId: number): Promise<LeaseYears> {
  const { data, error, response } = await client.GET("/api/lease-quotes/comparison/years", {
    params: { query: { income_stream_id: incomeStreamId } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** The options drawn, in order (the Salary's rows all list the same options). */
const optionsOf = (y: LeaseYears): { key: string; name: string }[] => {
  const seen = new Map<string, string>();
  for (const row of y.years) for (const p of row.points) if (!seen.has(p.key)) seen.set(p.key, p.name);
  return [...seen].map(([key, name]) => ({ key, name }));
};

const pointOf = (row: YearRow, key: string): YearPoint | undefined => row.points.find((p) => p.key === key);

/**
 * The line chart's data: one line per option, one label per financial year. A year with no figure
 * is a null (a break in the line, never filled); a part-year is a hollow marker (`incomplete`) and
 * the tooltip says how many days.
 */
export function yearsModel(y: LeaseYears): SeriesModel {
  const options = optionsOf(y);
  return {
    labels: y.years.map((r) => r.label),
    lines: options.map((o, i) => ({
      key: o.key,
      name: o.name,
      tone: toneOf("scenario", o.key, i),
      values: y.years.map((r) => pointOf(r, o.key)?.take_home_given_up ?? null),
      incomplete: y.years.map((r) => pointOf(r, o.key)?.part_year === true),
    })),
    notes: y.years.map((r) =>
      r.points
        .filter((p) => p.part_year)
        .map((p) => `${p.name}: part-year, in force ${p.lease_days} of ${r.year_days} days`),
    ),
  };
}

/** True when at least one year has a figure to draw. */
export const hasFigures = (y: LeaseYears): boolean =>
  y.years.some((r) => r.points.some((p) => p.take_home_given_up !== null));

/** The years with no figure, grouped by year and reason (the same reason for every option is said once). */
export function gapNotes(y: LeaseYears): { year: string; names: string[]; reason: string }[] {
  const notes: { year: string; names: string[]; reason: string }[] = [];
  for (const row of y.years) {
    if (row.points.length === 0) {
      notes.push({ year: row.label, names: [], reason: "The Salary is not in force." });
      continue;
    }
    for (const p of row.points.filter((q) => q.take_home_given_up === null)) {
      const found = notes.find((n) => n.year === row.label && n.reason === p.gap_reason);
      if (found) found.names.push(p.name);
      else notes.push({ year: row.label, names: [p.name], reason: p.gap_reason });
    }
  }
  return notes;
}

/** The part-year markers in words, one per option and year that has a figure to mark. */
export function partYearNotes(y: LeaseYears): string[] {
  return y.years.flatMap((r) =>
    r.points
      .filter((p) => p.part_year && p.take_home_given_up !== null)
      .map((p) => `${p.name}, FY ${r.label}: in force ${p.lease_days} of ${r.year_days} days, so the figure is for those days.`),
  );
}

/**
 * The one thing to notice, in plain words: how many years have figures, and in the latest year
 * that has any, who gives up the least and the most. Says plainly when nothing can be compared.
 */
export function yearsHeadline(y: LeaseYears): string {
  if (y.years.length === 0) return "There is no term to compare: no quote has a start or end date.";
  const first = y.years[0].label;
  const last = y.years[y.years.length - 1].label;
  const span = first === last ? `FY ${first}` : `FY ${first} to FY ${last}`;
  const drawn = y.years.filter((r) => r.points.some((p) => p.take_home_given_up !== null));
  if (drawn.length === 0)
    return `No year from ${span} has figures yet, so nothing is compared. The reasons are below the chart.`;
  const counted = `${drawn.length} of ${y.years.length} ${y.years.length === 1 ? "year" : "years"}`;
  const latest = drawn[drawn.length - 1];
  const ranked = latest.points
    .filter((p) => p.take_home_given_up !== null)
    .sort((a, b) => ((toMinor(a.take_home_given_up ?? "0") ?? 0n) < (toMinor(b.take_home_given_up ?? "0") ?? 0n) ? -1 : 1));
  const least = ranked[0];
  const most = ranked[ranked.length - 1];
  const where = `In FY ${latest.label}, the latest year with figures`;
  const tail =
    ranked.length === 1
      ? `${least.name} gives up ${formatMoney(least.take_home_given_up)} of take-home against no lease`
      : `${least.name} gives up the least take-home against no lease (${formatMoney(least.take_home_given_up)}) and ${most.name} the most (${formatMoney(most.take_home_given_up)})`;
  return `${span}: ${counted} have figures. ${where}, ${tail}.`;
}
