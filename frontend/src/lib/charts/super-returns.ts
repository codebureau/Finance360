import type { CategoricalPalette } from "@/lib/chart-palette";
import { colourOf } from "@/lib/charts/share";
import { escapeHtml } from "@/lib/history-chart";
import { optionMixText, percentText, yearName, type SuperReturns } from "@/lib/super-returns";

/**
 * A dot chart of a super Account's returns (ADR-0040 section 6): one column per financial year,
 * oldest on the left, on one percentage axis. The Own return is a circle, the Option-mix return a triangle, the Plan return a
 * diamond (so the two are told apart by shape and by the legend, never by colour alone), and the
 * Plan return is also a dashed reference line, since it is one figure for the Account (today's,
 * not each year's). A year with no Own return has no dot; the figures table says why. Pure, so it
 * is unit-tested without a canvas. Money rule: every figure shown is the API's integer ppm through
 * `percentText`; `Number()` only gives ECharts a position.
 */

export const OWN_NAME = "Own return";
export const OPTION_MIX_NAME = "Option-mix return";
export const PLAN_NAME = "Plan return";

/** Whole ppm to percent, for plotting only. */
const plot = (ppm: number) => ppm / 10_000;

/** Years oldest first (the API sends newest first). */
export const chronological = (data: SuperReturns) => [...data.years].reverse();

export const superReturnsChartHeight = 260;

export function buildSuperReturnsOption(data: SuperReturns, pal: CategoricalPalette) {
  const years = chronological(data);
  const planPpm = data.plan_return.status === "ok" ? (data.plan_return.rate?.ppm ?? null) : null;
  const own = colourOf({ token: 0 }, pal);
  const plan = colourOf({ token: 1 }, pal);
  const mix = colourOf({ token: 2 }, pal);
  return {
    animation: false,
    textStyle: { color: pal.text },
    grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
    legend: { show: true, top: 0, textStyle: { color: pal.text }, itemWidth: 18 },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: pal.card,
      borderColor: pal.grid,
      textStyle: { color: pal.text },
      formatter: (params: unknown) => {
        const y = years[(params as { dataIndex: number }[])[0].dataIndex];
        return [
          `<strong>${escapeHtml(yearName(y.financial_year))}</strong>`,
          `${OWN_NAME}: ${escapeHtml(y.own_return.ppm === null ? "not worked out" : percentText(y.own_return.ppm))}`,
          `${OPTION_MIX_NAME}: ${escapeHtml(optionMixText(y.option_mix_return))}`,
          ...(planPpm === null ? [] : [`${PLAN_NAME}: ${escapeHtml(percentText(planPpm))}`]),
        ].join("<br/>");
      },
    },
    xAxis: {
      type: "category" as const,
      data: years.map((y) => yearName(y.financial_year)),
      axisLabel: { color: pal.text },
      axisLine: { lineStyle: { color: pal.grid } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value" as const,
      scale: false,
      axisLabel: { color: pal.text, formatter: "{value}%" },
      splitLine: { lineStyle: { color: pal.grid } },
    },
    series: [
      {
        name: OWN_NAME,
        type: "line" as const,
        symbol: "circle",
        symbolSize: 12,
        lineStyle: { width: 0 },
        itemStyle: { color: own.color, opacity: own.opacity },
        data: years.map((y) => (y.own_return.ppm === null ? null : plot(y.own_return.ppm))),
        label: {
          show: true,
          position: "top" as const,
          color: pal.text,
          fontSize: 11,
          formatter: (p: { dataIndex: number }) => {
            const ppm = years[p.dataIndex].own_return.ppm;
            return ppm === null ? "" : percentText(ppm);
          },
        },
      },
      {
        name: OPTION_MIX_NAME,
        type: "line" as const,
        symbol: "triangle",
        symbolSize: 12,
        lineStyle: { width: 0 },
        itemStyle: { color: mix.color, opacity: mix.opacity },
        data: years.map((y) => (y.option_mix_return.ppm === null ? null : plot(y.option_mix_return.ppm))),
        label: {
          show: true,
          position: "bottom" as const,
          color: pal.text,
          fontSize: 11,
          formatter: (p: { dataIndex: number }) => {
            const ppm = years[p.dataIndex].option_mix_return.ppm;
            return ppm === null ? "" : percentText(ppm);
          },
        },
      },
      {
        name: PLAN_NAME,
        type: "line" as const,
        symbol: "diamond",
        symbolSize: 12,
        lineStyle: { width: 0 },
        itemStyle: { color: plan.color, opacity: plan.opacity },
        data: years.map(() => (planPpm === null ? null : plot(planPpm))),
        markLine:
          planPpm === null
            ? undefined
            : {
                silent: true,
                symbol: "none",
                lineStyle: { color: plan.color, type: "dashed" as const, width: 1 },
                label: { color: pal.text, fontSize: 11, position: "insideEndTop" as const, formatter: () => `Plan ${percentText(planPpm)}` },
                data: [{ yAxis: plot(planPpm) }],
              },
      },
    ],
  };
}

export function superReturnsChartLabel(data: SuperReturns, headline?: string | null): string {
  return `Dot chart of the Own return, the Option-mix return and the Plan return for ${data.account_name}, one column per financial year. ${headline ? `${headline} ` : ""}The figures are under Show figures.`;
}
