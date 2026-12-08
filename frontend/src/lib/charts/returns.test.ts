import { expect, test } from "vitest";

import { ratePercent, ratesByYear, returnsHeadline, shapeReturns } from "@/lib/charts/returns";
import type { ScenarioProjection } from "@/lib/scenarios";

const span = (from_year: number, until_year: number, rate: string) => ({ from_year, until_year, rate });

const line = (member_id: number, category_key: string, start: string, spans: ReturnType<typeof span>[]) => ({
  member_id,
  category_key,
  start,
  detailed: true,
  category_rate: "7",
  spans,
  classes: [],
  fallback: [],
  fallback_weight: "0",
  profiles: [],
  band_changes: [],
});

// Invented: three years, one lifecycle line that steps down, one steady line, one with no money.
const run = (basis = "asset_class"): ScenarioProjection =>
  ({
    members: [
      { id: 1, name: "Alex Sample" },
      { id: 2, name: "Jordan Sample" },
    ],
    categories: [
      { key: "superannuation", name: "Superannuation" },
      { key: "cash", name: "Cash" },
    ],
    rows: [{ starts_on: "2026-01-01" }, { starts_on: "2027-01-01" }, { starts_on: "2028-01-01" }],
    returns: {
      basis,
      basis_layer: "household",
      lines: [
        line(1, "superannuation", "100.00", [span(0, 1, "8"), span(1, 3, "6.5")]),
        line(2, "superannuation", "100.00", [span(0, 2, "8"), span(2, 3, "7")]),
        line(1, "cash", "50.00", [span(0, 3, "3.5")]),
        line(2, "cash", "0.00", [span(0, 3, "3")]),
      ],
    },
  }) as unknown as ScenarioProjection;

test("spans become one exact rate for each year, with the same text the server sent", () => {
  expect(ratesByYear([span(0, 1, "8"), span(1, 3, "6.5")], 3)).toEqual(["8", "6.5", "6.5"]);
});

test("lines that change are drawn, the second Member's dashed; steady lines are text; no money is left out", () => {
  const model = shapeReturns(run());
  expect(model?.labels).toEqual(["2026", "2027", "2028"]);
  expect(model?.lines.map((l) => [l.name, l.dash, l.rates])).toEqual([
    ["Alex Sample: Superannuation", "solid", ["8", "6.5", "6.5"]],
    ["Jordan Sample: Superannuation", "dashed", ["8", "8", "7"]],
  ]);
  expect(model?.constant).toEqual([{ key: "1-cash", name: "Alex Sample: Cash", rate: "3.5" }]);
});

test("the headline names the basis and what moves; an old run and the Category basis say so", () => {
  const p = run();
  expect(returnsHeadline(p, shapeReturns(p))).toBe(
    "Returns weighted by what each Account holds. Alex Sample: Superannuation (and 1 more) moves from 8.00% to 6.50% a year as its option de-risks with age.",
  );
  const steady = run();
  steady.returns!.lines = steady.returns!.lines.filter((l) => l.spans.length === 1);
  expect(returnsHeadline(steady, shapeReturns(steady))).toContain("No line changes its return");
  const category = run("category");
  expect(returnsHeadline(category, shapeReturns(category))).toMatch(/^Returns by Category/);
  const old = { ...run(), returns: null } as ScenarioProjection;
  expect(shapeReturns(old)).toBeNull();
  expect(returnsHeadline(old, null)).toMatch(/saved before returns were weighted/);
});

test("a rate is shown to two decimal places", () => {
  expect(ratePercent("7.2709")).toBe("7.27");
  expect(ratePercent("10.875")).toBe("10.88");
  expect(ratePercent("3")).toBe("3.00");
});
