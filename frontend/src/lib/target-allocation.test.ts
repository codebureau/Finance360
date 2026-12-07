import { expect, test } from "vitest";

import {
  concentrationHeadline,
  gapHeadline,
  gapModel,
  judgeTarget,
  signedPoints,
  type Concentration,
  type Gap,
} from "@/lib/target-allocation";

const money = (minor: number) => ({ amount: (minor / 100).toFixed(2), amount_minor: minor, currency: "AUD" });
const row = (key: string, name: string, actual: number, target: number | null, points: string | null) => ({
  kind: "label" as const,
  key,
  name,
  actual: money(actual),
  actual_percent: "0",
  target_percent: target === null ? null : "0",
  target: target === null ? null : money(target),
  gap: target === null ? null : money(actual - target),
  gap_points: points,
});
const gap = (rows: ReturnType<typeof row>[], set = true): Gap => ({
  as_at: "2026-09-30",
  target_set: set,
  analysed: money(100000),
  compared: money(100000),
  left_out_percent: "0.00",
  rows,
});

test("the running total is exact integers: 100% is exact, a hair under is short, anything else is named", () => {
  expect(judgeTarget(["60", "40"])).toMatchObject({ state: "exact", totalPpm: 1_000_000 });
  expect(judgeTarget(["60", "39.9999"])).toMatchObject({ state: "short", differencePpm: -1 });
  expect(judgeTarget(["60.0001", "40"])).toMatchObject({ state: "over", differencePpm: 1 });
  expect(judgeTarget(["", " "]).state).toBe("empty");
  expect(judgeTarget(["12.5", "abc"]).state).toBe("invalid");
  expect(judgeTarget(["33.3333", "33.3333", "33.3334"]).state).toBe("exact");
});

test("the headline names the asset class furthest from its target, in points and money", () => {
  const view = gap([
    row("australian_shares", "Australian shares", 45000, 30000, "15.00"),
    row("cash", "Cash", 24999, 30000, "-5.00"),
  ]);
  expect(gapHeadline(view)).toBe("Australian shares is 15.00 points above your target (150.00), the furthest of any asset class.");
  expect(gapHeadline(gap([row("cash", "Cash", 100, 100, "0.00")]))).toBe("Your mix matches your target exactly.");
  expect(gapHeadline(gap([], false))).toBe("No target allocation is set.");
  expect(gapHeadline(gap([]))).toMatch(/Nothing is analysed yet/);
});

test("the chart compares actual and target money for each asset class, in its own colour", () => {
  const model = gapModel(gap([row("australian_shares", "Australian shares", 45000, 30000, "15.00"), row("cash", "Cash", 5000, null, null)]));
  expect(model.measures.map((m) => [m.name, m.values])).toEqual([
    ["Actual", ["450.00", "50.00"]],
    ["Target", ["300.00", null]],
  ]);
  expect(model.items.map((i) => i.name)).toEqual(["Australian shares", "Cash"]);
  expect(model.items[0].tone).not.toBe("muted");
});

test("points carry an explicit sign", () => {
  expect(signedPoints("6.03")).toBe("+6.03");
  expect(signedPoints("-6.03")).toBe("-6.03");
  expect(signedPoints("0.00")).toBe("0.00");
  expect(signedPoints(null)).toBe("");
});

test("the concentration headline names what is above the line, or the largest when none is", () => {
  const x = (key: string, name: string, percent: string, above: boolean) => ({ key, name, amount: money(1), percent, above });
  const c = (top: ReturnType<typeof x>[]): Concentration => ({ threshold_percent: "20", threshold_is_default: false, top });
  expect(concentrationHeadline(c([x("a", "Alpha", "30", true), x("b", "Beta", "25", true), x("c", "Gamma", "10", false)]), "Asset class")).toBe(
    "Alpha and Beta are above your 20% line, the largest at 30% of the analysed value.",
  );
  expect(concentrationHeadline(c([x("a", "Alpha", "30", true)]), "Asset class")).toBe("Alpha is above your 20% line, at 30% of the analysed value.");
  expect(concentrationHeadline(c([x("a", "Alpha", "15", false)]), "Asset class")).toBe(
    "The largest is Alpha at 15% of the analysed value, below your 20% line.",
  );
  expect(concentrationHeadline(c([]), "Region")).toMatch(/Nothing is analysed by region yet/);
});
