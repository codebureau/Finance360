import { expect, test } from "vitest";

import { categoricalPaletteFromTokens } from "@/lib/chart-palette";
import { buildCostTermOption, costChartLabel, costTotal, stackable, type CostTermItem } from "@/lib/charts/cost-term";

const pal = categoricalPaletteFromTokens("light");

// Invented: two quotes, the second's name carries markup.
const items: CostTermItem[] = [
  { key: "a", name: "Quote A", givenUp: "51644.95", residual: "18000.00" },
  { key: "b", name: "Quote <b>B", givenUp: "29490.10", residual: "26500.00" },
];

test("the total is the exact sum of the two parts, not a float", () => {
  expect(costTotal(items[0])).toBe("69644.95");
  expect(costTotal({ key: "x", name: "x", givenUp: "0.10", residual: "0.20" })).toBe("0.30");
});

test("two stacked parts in two different tokens, a legend, the total labelled at the end of each bar", () => {
  const o = buildCostTermOption(items, pal);
  expect(o.legend.show).toBe(true);
  expect(o.series.map((s) => s.name)).toEqual(["Take-home given up", "Residual (a stated figure)"]);
  expect(o.series[0].stack).toBe(o.series[1].stack);
  expect(o.series[0].itemStyle.color).not.toBe(o.series[1].itemStyle.color);
  expect(o.series[0].data).toEqual([51644.95, 29490.1]);
  expect(o.series[1].data).toEqual([18000, 26500]);
  expect(o.series[0].label.show).toBe(false);
  expect(o.series[1].label.show).toBe(true);
  expect(o.series[1].label.formatter({ dataIndex: 1 })).toBe("55,990.10");
});

test("the tooltip names each part and the total with exact figures, and escapes names", () => {
  const html = buildCostTermOption(items, pal).tooltip.formatter([{ dataIndex: 1 }]);
  expect(html).toContain("Quote &#60;b&#62;B");
  expect(html).not.toContain("<b>B");
  expect(html).toContain("Take-home given up: 29,490.10");
  expect(html).toContain("Residual (a stated figure): 26,500.00");
  expect(html).toContain("Cost over the term: 55,990.10");
});

test("a part below zero cannot be a stacked segment", () => {
  expect(stackable(items)).toBe(true);
  expect(stackable([{ key: "n", name: "n", givenUp: "-100.00", residual: "10.00" }])).toBe(false);
  expect(stackable([])).toBe(false);
});

test("the accessible label names the quotes, the parts and the headline", () => {
  const label = costChartLabel(items, "Quote A costs the least.");
  expect(label).toContain("Quote A, Quote <b>B");
  expect(label).toContain("take-home given up and the residual");
  expect(label).toContain("Quote A costs the least.");
});
