import type { CategoricalPalette } from "@/lib/chart-palette";
import { colourOf } from "@/lib/charts/share";
import { toneOf, type Tone } from "@/lib/entity-colour";
import { escapeHtml } from "@/lib/history-chart";
import type { ScenarioProjection } from "@/lib/scenarios";

/**
 * "Returns" (ADR-0030 section 10): the return each line (a Member's money in a Category) earns in
 * each projection year, as a step line, for the lines that change over the horizon (a lifecycle
 * option de-risking as its Member ages). Lines that never change are stated as text. Pure, so it is
 * unit-tested without a canvas. Money rule: no money here; every rate shown is the API's percent
 * string, and `Number()` only gives ECharts a coordinate to plot.
 */

export type Returns = NonNullable<ScenarioProjection["returns"]>;
export type ReturnLine = Returns["lines"][number];

export type StepLine = {
  key: string;
  name: string;
  tone: Tone;
  dash: "solid" | "dashed";
  /** One exact percent string for each year. */
  rates: string[];
};

export type ReturnsModel = {
  /** The calendar year each projection year starts in. */
  labels: string[];
  lines: StepLine[];
  /** Lines with one rate for the whole horizon, as `name: rate`. */
  constant: { key: string; name: string; rate: string }[];
};

/** A rate as the API sends it (`"7.2709"`), shown to two decimal places ("7.27"). Display only. */
export function ratePercent(rate: string): string {
  return (Math.round(Number(rate) * 100) / 100).toFixed(2);
}

/** A line's return in each year, from its merged spans. */
export function ratesByYear(spans: ReturnLine["spans"], years: number): string[] {
  const out: string[] = [];
  for (let t = 0; t < years; t++) {
    const span = spans.find((s) => s.from_year <= t && t < s.until_year);
    out.push(span ? span.rate : (out[out.length - 1] ?? "0"));
  }
  return out;
}

const hasMoney = (line: ReturnLine) => line.start !== "0.00" && line.start !== "0";

/**
 * The model: lines that change are drawn (one per Member and Category, in the Category's colour,
 * the second Member's dashed), the rest listed as text. Lines with no starting balance are left
 * out: they earn nothing to explain.
 */
export function shapeReturns(p: ScenarioProjection): ReturnsModel | null {
  if (!p.returns) return null;
  const members = new Map(p.members.map((m, i) => [m.id, { name: m.name, order: i }]));
  const categories = new Map(p.categories.map((c) => [c.key, c.name]));
  const labels = p.rows.map((r) => r.starts_on.slice(0, 4));
  const lines: StepLine[] = [];
  const constant: ReturnsModel["constant"] = [];
  for (const line of p.returns.lines) {
    if (!hasMoney(line)) continue;
    const member = members.get(line.member_id);
    const name = `${member?.name ?? "Member"}: ${categories.get(line.category_key) ?? line.category_key}`;
    const key = `${line.member_id}-${line.category_key}`;
    if (line.spans.length > 1) {
      lines.push({
        key,
        name,
        tone: toneOf("category", line.category_key),
        dash: (member?.order ?? 0) % 2 === 1 ? "dashed" : "solid",
        rates: ratesByYear(line.spans, labels.length),
      });
    } else {
      constant.push({ key, name, rate: line.spans[0]?.rate ?? "0" });
    }
  }
  return { labels, lines, constant };
}

/** The card's plain-language headline: the basis, and what moves. */
export function returnsHeadline(p: ScenarioProjection, model: ReturnsModel | null): string {
  const used = p.returns;
  if (!used) {
    return "This run was saved before returns were weighted by asset class, so each Category used one return.";
  }
  if (used.basis !== "asset_class") {
    return "Returns by Category: each Category earns one return, whatever its Accounts hold.";
  }
  const base = "Returns weighted by what each Account holds.";
  const moving = model?.lines[0];
  if (!moving) return `${base} No line changes its return over the horizon.`;
  const first = moving.rates[0];
  const last = moving.rates[moving.rates.length - 1];
  const more = model.lines.length > 1 ? ` (and ${model.lines.length - 1} more)` : "";
  return `${base} ${moving.name}${more} moves from ${ratePercent(first)}% to ${ratePercent(last)}% a year as its option de-risks with age.`;
}

export function returnsChartLabel(model: ReturnsModel, headline: string): string {
  return `Step chart of each line's return per year: ${model.lines.map((l) => l.name).join(", ")}. ${headline} The detail is under Show figures.`;
}

const LINE_WIDTH = 2.5;

export function buildReturnsOption(model: ReturnsModel, pal: CategoricalPalette) {
  const series = model.lines.map((l) => {
    const { color } = colourOf(l.tone, pal);
    return {
      name: l.name,
      type: "line" as const,
      // A year's return holds for the whole year: the line steps at the start of the next.
      step: "end" as const,
      showSymbol: false,
      lineStyle: { width: LINE_WIDTH, color, type: l.dash },
      itemStyle: { color },
      // Geometry only; the figure shown is the exact string.
      data: l.rates.map((r) => Number(r)),
      emphasis: { focus: "series" as const },
    };
  });
  return {
    animation: false,
    textStyle: { color: pal.text },
    grid: { left: 8, right: 16, top: 16 + Math.max(1, Math.ceil(model.lines.length / 2)) * 22, bottom: 8, containLabel: true },
    legend: { show: model.lines.length > 1, top: 0, textStyle: { color: pal.text }, itemWidth: 18 },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: pal.card,
      borderColor: pal.grid,
      textStyle: { color: pal.text },
      formatter: (params: unknown) => {
        const list = params as { dataIndex: number; seriesIndex: number; marker?: string }[];
        const i = list[0].dataIndex;
        return [
          `<strong>${escapeHtml(model.labels[i])}</strong>`,
          ...model.lines.map((l, k) => `${list.find((p) => p.seriesIndex === k)?.marker ?? ""}${escapeHtml(l.name)}: ${ratePercent(l.rates[i])}%`),
        ].join("<br/>");
      },
    },
    xAxis: {
      type: "category",
      data: model.labels,
      axisLabel: { color: pal.muted, hideOverlap: true },
      axisLine: { lineStyle: { color: pal.grid } },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: pal.muted, formatter: (v: number) => `${v}%` },
      splitLine: { lineStyle: { color: pal.grid } },
    },
    series,
  };
}
