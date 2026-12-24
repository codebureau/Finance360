import { expect, test } from "vitest";

import { categoricalPaletteFromTokens } from "@/lib/chart-palette";
import { buildSuperReturnsOption, chronological, OPTION_MIX_NAME, OWN_NAME, PLAN_NAME } from "@/lib/charts/super-returns";
import { gapMessage, optionMixText, percentText, superReturnsHeadline, type OptionMixReturn, type ReturnFigure, type SuperReturns } from "@/lib/super-returns";

const pal = categoricalPaletteFromTokens("light");

const noMix: OptionMixReturn = { ppm: null, percent: null, reason: "no_options", missing: [] };
const gapOf = (ppm: number | null, flagged = false) => ({
  ppm,
  percent: ppm === null ? null : String(ppm / 10_000),
  flagged,
  tolerance_ppm: 10_000,
  causes: ["a large lump sum paid in or out", "an option switch part-way through the year"],
});

const year = (
  fy: number,
  ppm: number | null,
  reason: ReturnFigure["reason"] = null,
  mix: OptionMixReturn = noMix,
  gap = gapOf(null),
) => ({
  financial_year: fy,
  statement_id: fy,
  period_start: `${fy - 1}-07-01`,
  period_end: `${fy}-06-30`,
  currency: "AUD",
  inputs: { opening: "1000.00", contributions_in: "0.00", withdrawals: "0.00", investment_returns: "0.00" },
  own_return: { ppm, percent: null, reason },
  option_mix_return: mix,
  options: [],
  gap,
});

// Invented: newest first, as the API sends it; the oldest year has no opening balance.
const data = {
  account_id: 1,
  account_name: "Sample Super",
  years: [
    year(2026, 38_220, null, { ppm: 40_131, percent: "4.0131", reason: null, missing: [] }, gapOf(-1_911)),
    year(2025, -12_345, null, { ppm: 25_000, percent: "2.5", reason: null, missing: [] }, gapOf(-37_345, true)),
    year(2024, null, "no_opening", { ppm: null, percent: null, reason: "incomplete", missing: ["Growth", "Cash"] }),
  ],
  plan_return: {
    status: "ok",
    rate: { ppm: 72_673, percent: "7.2673", reason: null },
    basis: "asset_class",
    basis_layer: "household",
    scenario_name: "Likely",
    category_rate_percent: "7",
    as_at: "2026-06-30",
    classes: [],
    fallback: [],
    fallback_weight_ppm: 0,
    profiles: [],
    problems: [],
  },
} as SuperReturns;

test("a rate prints to two places by integer arithmetic, and a small negative keeps its sign", () => {
  expect(percentText(38_220)).toBe("3.82%");
  expect(percentText(72_673)).toBe("7.27%");
  expect(percentText(-12_345)).toBe("-1.23%");
  expect(percentText(-40)).toBe("0.00%");
  expect(percentText(0)).toBe("0.00%");
});

test("years run oldest first, the Own return is a circle and the Plan return a diamond with a dashed line", () => {
  expect(chronological(data).map((y) => y.financial_year)).toEqual([2024, 2025, 2026]);
  const o = buildSuperReturnsOption(data, pal);
  expect(o.xAxis.data).toEqual(["2023-24", "2024-25", "2025-26"]);
  const [own, mix, plan] = o.series;
  expect([own.name, mix.name, plan.name]).toEqual([OWN_NAME, OPTION_MIX_NAME, PLAN_NAME]);
  // Identity is by shape and legend, not only by colour: three shapes, three colours.
  expect([own.symbol, mix.symbol, plan.symbol]).toEqual(["circle", "triangle", "diamond"]);
  expect(o.legend.show).toBe(true);
  expect(new Set([own.itemStyle.color, mix.itemStyle.color, plan.itemStyle.color]).size).toBe(3);
  // A year with no Option-mix return (incomplete) has no triangle.
  expect(mix.data).toEqual([null, 2.5, 4.0131]);
  expect(mix.label?.formatter({ dataIndex: 2 })).toBe("4.01%");
  // A year with no Own return has no dot; the Plan return is the same figure every year.
  expect(own.data).toEqual([null, -1.2345, 3.822]);
  expect(plan.data).toEqual([7.2673, 7.2673, 7.2673]);
  expect(plan.markLine?.lineStyle.type).toBe("dashed");
  expect(plan.markLine?.data).toEqual([{ yAxis: 7.2673 }]);
  expect(own.label?.formatter({ dataIndex: 2 })).toBe("3.82%");
  expect(own.label?.formatter({ dataIndex: 0 })).toBe("");
});

test("with no plan return there is no plan dot or line, only the Own return", () => {
  const o = buildSuperReturnsOption({ ...data, plan_return: { ...data.plan_return, status: "no_likely_scenario", rate: null } }, pal);
  expect(o.series[2].data).toEqual([null, null, null]);
  expect(o.series[2].markLine).toBeUndefined();
});

test("the headline names the latest year, both figures, or why there is no own figure", () => {
  expect(superReturnsHeadline(data)).toBe("In 2025-26 your super earned about 3.82%; the plan assumes about 7.27%.");
  expect(superReturnsHeadline({ ...data, years: [year(2024, null, "no_opening")] })).toBe(
    "2023-24: not calculated: no opening balance. The plan assumes about 7.27%.",
  );
  expect(superReturnsHeadline({ ...data, years: [] })).toBe("No Super statement yet, so there is no return to show.");
});

test("the Option-mix return says why it is missing, naming the options, and the gap message names the causes", () => {
  const [latest, earlier, oldest] = data.years;
  expect(optionMixText(latest.option_mix_return)).toBe("4.01%");
  expect(optionMixText(oldest.option_mix_return)).toBe("Incomplete: enter the published return for Growth, Cash");
  expect(optionMixText(noMix)).toBe("No option mix on this statement");
  expect(optionMixText({ ...noMix, reason: "no_option_value" })).toBe("Not calculated: no option value");
  // Within tolerance there is no message; beyond it the message names both figures and the causes.
  expect(gapMessage(latest)).toBeNull();
  const message = gapMessage(earlier)!;
  expect(message).toContain("In 2024-25 the Own return (-1.23%) is 3.73 percentage points below the Option-mix return (2.50%)");
  expect(message).toContain("a large lump sum paid in or out; an option switch part-way through the year");
  expect(gapMessage(oldest)).toBeNull();
});
