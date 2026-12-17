import { expect, test } from "vitest";

import { buildSeriesOption } from "@/lib/charts/series";
import { gapNotes, hasFigures, partYearNotes, yearsHeadline, yearsModel, type LeaseYears } from "@/lib/lease-years";

const point = (key: string, name: string, amount: string | null, days: number, part: boolean, reason = "") => ({
  key,
  name,
  kind: key === "current" ? "current" : "quote",
  quote_id: key === "current" ? null : 7,
  take_home_given_up: amount,
  gap_reason: reason,
  lease_days: days,
  part_year: part,
});
const row = (fy: number, days: number, points: ReturnType<typeof point>[]) => ({
  financial_year: fy,
  label: `${fy - 1}-${String(fy).slice(2)}`,
  year_days: days,
  points,
});

// Invented figures. FY 2026-27 has no tax tables; FY 2027-28 is a part-year at the start, FY 2029-30 at the end.
const years: LeaseYears = {
  income_stream_id: 1,
  income_stream_name: "Alex salary",
  member_name: "Alex Sample",
  years: [
    row(2027, 365, [point("current", "Keep current", null, 365, false, "No tax tables for FY 2026-27."), point("quote-7", "Quote A", null, 150, true, "No tax tables for FY 2026-27.")]),
    row(2028, 366, [point("current", "Keep current", "8500.00", 366, false), point("quote-7", "Quote A", "6880.00", 366, false)]),
    row(2029, 365, [point("current", "Keep current", null, 0, false, "Keep current is not in force in FY 2028-29."), point("quote-7", "Quote A", null, 365, false, "No tax tables for FY 2028-29.")]),
    row(2030, 365, [point("current", "Keep current", null, 0, false, "Keep current is not in force in FY 2029-30."), point("quote-7", "Quote A", "3100.50", 31, true)]),
  ],
};

test("one line per option, a null for a year with no figure and a hollow marker for a part-year", () => {
  const model = yearsModel(years);
  expect(model.labels).toEqual(["2026-27", "2027-28", "2028-29", "2029-30"]);
  expect(model.lines.map((l) => [l.name, l.values, l.incomplete])).toEqual([
    ["Keep current", [null, "8500.00", null, null], [false, false, false, false]],
    ["Quote A", [null, "6880.00", null, "3100.50"], [true, false, false, true]],
  ]);
  expect(model.notes?.[0]).toEqual(["Quote A: part-year, in force 150 of 365 days"]);
  // drawn as a break: the null is kept in the middle of the line, never filled
  const option = buildSeriesOption(model, { text: "#000", muted: "#000", grid: "#000", card: "#fff", lines: ["#111", "#222", "#333", "#444", "#555", "#666"] } as never);
  const quote = option.series[1].data.map((d: { value: number | null }) => d.value);
  expect(quote).toEqual([null, 6880, null, 3100.5]);
  expect(option.series[1].data[3].incomplete).toBe(true);
});

test("a gap is stated once per year and reason, with the options it applies to", () => {
  expect(gapNotes(years)).toEqual([
    { year: "2026-27", names: ["Keep current", "Quote A"], reason: "No tax tables for FY 2026-27." },
    { year: "2028-29", names: ["Keep current"], reason: "Keep current is not in force in FY 2028-29." },
    { year: "2028-29", names: ["Quote A"], reason: "No tax tables for FY 2028-29." },
    { year: "2029-30", names: ["Keep current"], reason: "Keep current is not in force in FY 2029-30." },
  ]);
  expect(partYearNotes(years)).toEqual([
    "Quote A, FY 2029-30: in force 31 of 365 days, so the figure is for those days.",
  ]);
});

test("the headline names the latest year with figures; with none it says nothing is compared", () => {
  expect(yearsHeadline(years)).toBe(
    "FY 2026-27 to FY 2029-30: 2 of 4 years have figures. In FY 2029-30, the latest year with figures, Quote A gives up 3,100.50 of take-home against no lease.",
  );
  expect(hasFigures(years)).toBe(true);
  const none = { ...years, years: [years.years[0]] };
  expect(hasFigures(none)).toBe(false);
  expect(yearsHeadline(none)).toMatch(/No year from FY 2026-27 has figures yet, so nothing is compared/);
});
