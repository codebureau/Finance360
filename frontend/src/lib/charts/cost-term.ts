import type { CategoricalPalette } from "@/lib/chart-palette";
import { colourOf } from "@/lib/charts/share";
import { escapeHtml } from "@/lib/history-chart";
import { formatMoney, fromMinor, toMinor } from "@/lib/money";

/**
 * A stacked bar of each quote's cost over the term, split into the take-home pay given up and the
 * residual (ADR-0038 section 7). One bar per quote, two parts, named in a legend, so the two parts
 * wear two different chart tokens. Pure, so it is unit-tested without a canvas. Money rule: every
 * figure shown is the API's exact string through `formatMoney`; `Number()` only gives ECharts a
 * length. A part below zero cannot be a stacked segment, so no model is built then (the tiles and
 * the table still show the exact figures).
 */

export type CostTermItem = {
  key: string;
  name: string;
  /** Take-home given up over the term, an exact amount. */
  givenUp: string;
  /** The residual at its end date, an exact amount. */
  residual: string;
};

/** Room for the total beyond the longest bar. */
const LABEL_SPACE = 100;

export const GIVEN_UP_NAME = "Take-home given up";
export const RESIDUAL_NAME = "Residual (a stated figure)";

/** The total of the two parts, exact. */
export function costTotal(item: CostTermItem): string {
  const a = toMinor(item.givenUp);
  const b = toMinor(item.residual);
  return a === null || b === null ? "" : fromMinor(a + b);
}

/** True when every part can be a stacked segment (none below zero). */
export function stackable(items: CostTermItem[]): boolean {
  return (
    items.length > 0 &&
    items.every((i) => {
      const a = toMinor(i.givenUp);
      const b = toMinor(i.residual);
      return a !== null && b !== null && a >= 0n && b >= 0n;
    })
  );
}

/** Pixel height: a band per quote, room for the legend above. */
export const costChartHeight = (items: number) => 64 + items * 44;

export function buildCostTermOption(items: CostTermItem[], pal: CategoricalPalette) {
  const parts = [
    { name: GIVEN_UP_NAME, tone: { token: 0 }, last: false, value: (i: CostTermItem) => i.givenUp },
    { name: RESIDUAL_NAME, tone: { token: 1 }, last: true, value: (i: CostTermItem) => i.residual },
  ];
  return {
    animation: false,
    textStyle: { color: pal.text },
    grid: { left: 8, right: LABEL_SPACE, top: 32, bottom: 8, containLabel: true },
    legend: { show: true, top: 0, textStyle: { color: pal.text }, itemWidth: 18 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      confine: true,
      backgroundColor: pal.card,
      borderColor: pal.grid,
      textStyle: { color: pal.text },
      formatter: (params: unknown) => {
        const item = items[(params as { dataIndex: number }[])[0].dataIndex];
        return [
          `<strong>${escapeHtml(item.name)}</strong>`,
          `${escapeHtml(GIVEN_UP_NAME)}: ${escapeHtml(formatMoney(item.givenUp))}`,
          `${escapeHtml(RESIDUAL_NAME)}: ${escapeHtml(formatMoney(item.residual))}`,
          `Cost over the term: ${escapeHtml(formatMoney(costTotal(item)))}`,
        ].join("<br/>");
      },
    },
    // First quote at the top.
    yAxis: {
      type: "category" as const,
      inverse: true,
      data: items.map((i) => i.name),
      axisLabel: { color: pal.text, width: 96, overflow: "break" as const },
      axisLine: { lineStyle: { color: pal.grid } },
      axisTick: { show: false },
    },
    // No scale: every segment carries its exact value.
    xAxis: { type: "value" as const, show: false },
    series: parts.map((p) => {
      const { color, opacity } = colourOf(p.tone, pal);
      return {
        name: p.name,
        type: "bar" as const,
        stack: "cost",
        barMaxWidth: 28,
        itemStyle: { color, opacity },
        data: items.map((i) => Number(p.value(i))),
        // The total sits at the end of the last segment; each part's exact amount is in the
        // tooltip and the tiles, so no label has to sit on a coloured segment.
        label: {
          show: p.last,
          position: "right" as const,
          color: pal.text,
          fontSize: 11,
          formatter: (q: { dataIndex: number }) => formatMoney(costTotal(items[q.dataIndex])),
        },
      };
    }),
  };
}

export function costChartLabel(items: CostTermItem[], headline?: string | null): string {
  return `Stacked bar chart of the cost over the term of ${items.map((i) => i.name).join(", ")}, each split into ${GIVEN_UP_NAME.toLowerCase()} and the residual. ${headline ? `${headline} ` : ""}The figures are under Show figures.`;
}
