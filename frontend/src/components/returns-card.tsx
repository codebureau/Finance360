import { lazy, Suspense, useMemo } from "react";

import { Money } from "@/components/ui/money";
import { ViewCard } from "@/components/view-card";
import { categoricalPaletteFromTokens } from "@/lib/chart-palette";
import {
  buildReturnsOption,
  ratePercent,
  returnsChartLabel,
  returnsHeadline,
  shapeReturns,
  type ReturnLine,
} from "@/lib/charts/returns";
import type { ScenarioProjection } from "@/lib/scenarios";
import { useChartTheme } from "@/lib/use-chart-theme";

// ECharts is a large dependency, so it loads on demand.
const EChart = lazy(() => import("@/components/echart"));

/** One line's detail: what it holds by asset class, what took the Category return and why. */
function LineDetail({ line, name }: { line: ReturnLine; name: string }) {
  const first = line.spans[0]?.rate;
  return (
    <li className="flex flex-col gap-2 rounded-md border p-3" data-testid="returns-line">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-medium">{name}</span>
        <span className="text-sm text-muted-foreground">
          {line.spans.length > 1 ? "Changes with age" : `${ratePercent(first ?? "0")}% a year`}
        </span>
      </div>
      {line.detailed ? (
        <>
          <ul className="flex flex-col gap-1 text-sm">
            {line.classes.map((c) => (
              <li key={c.asset_class} className="flex flex-wrap justify-between gap-x-3">
                <span>
                  {c.name}: {ratePercent(c.weight)}% at {ratePercent(c.rate)}%
                </span>
                <Money amount={c.amount} />
              </li>
            ))}
            {line.fallback.map((f, i) => (
              <li key={i} className="flex flex-wrap justify-between gap-x-3 text-muted-foreground">
                <span>
                  {f.reason_text}
                  {f.account ? `: ${f.account}` : f.detail ? `: ${f.detail}` : ""} (at the Category return,{" "}
                  {line.category_rate === null ? "" : `${ratePercent(line.category_rate)}%`})
                </span>
                <Money amount={f.amount} />
              </li>
            ))}
          </ul>
          {line.profiles.length > 0 && (
            <ul className="flex flex-col gap-0.5 text-xs text-muted-foreground">
              {line.profiles.map((p) => (
                <li key={`${p.account}-${p.instrument}`}>
                  {p.instrument} in {p.account}: profile as at {p.as_at}
                  {p.dated_after ? " (dated after the start)" : ""}
                  {p.band ? `, ${p.band}` : ""}
                </li>
              ))}
            </ul>
          )}
          {line.band_changes.length > 0 && (
            <ul className="flex flex-col gap-0.5 text-xs" aria-label="Glide path changes">
              {line.band_changes.map((b) => (
                <li key={`${b.year}-${b.account}-${b.instrument}`}>
                  Year {b.year}, age {b.age}: {b.instrument} in {b.account} moves to {b.band}
                </li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Takes the Category return.</p>
      )}
    </li>
  );
}

/**
 * "Returns" (ADR-0030 section 10): how each Member's money in each Category earns its return, and
 * where that changes. The step chart draws only the lines that move (a lifecycle option de-risking
 * with age); the rest are stated as text. The detail behind it is under "Show figures".
 */
export function ReturnsCard({ p }: { p: ScenarioProjection }) {
  const theme = useChartTheme();
  const model = useMemo(() => shapeReturns(p), [p]);
  const palette = useMemo(() => categoricalPaletteFromTokens(theme), [theme]);
  const option = useMemo(() => (model && model.lines.length > 0 ? buildReturnsOption(model, palette) : null), [model, palette]);
  const headline = useMemo(() => returnsHeadline(p, model), [p, model]);
  const used = p.returns;
  const members = new Map(p.members.map((m) => [m.id, m.name]));
  const categories = new Map(p.categories.map((c) => [c.key, c.name]));
  const shown = (used?.lines ?? []).filter((l) => l.start !== "0.00");

  return (
    <ViewCard
      title="Returns"
      headline={headline}
      figures={
        used && used.basis === "asset_class" && shown.length > 0 ? (
          <ul className="flex flex-col gap-3" data-testid="returns-figures">
            {shown.map((l) => (
              <LineDetail
                key={`${l.member_id}-${l.category_key}`}
                line={l}
                name={`${members.get(l.member_id) ?? "Member"}: ${categories.get(l.category_key) ?? l.category_key}`}
              />
            ))}
          </ul>
        ) : undefined
      }
      figuresName="returns"
    >
      {option && model ? (
        <div className="w-full min-w-0" data-testid="returns-chart">
          <Suspense fallback={<p className="text-sm text-muted-foreground">Loading chart</p>}>
            <EChart option={option} label={returnsChartLabel(model, headline)} className="w-full" height={240} />
          </Suspense>
        </div>
      ) : null}
      {model && model.constant.length > 0 && (
        <ul aria-label="Steady returns" className="flex flex-col gap-1 text-sm" data-testid="returns-constant">
          {model.constant.map((c) => (
            <li key={c.key} className="flex flex-wrap justify-between gap-x-3">
              <span>{c.name}</span>
              <span className="font-mono tabular-nums">{ratePercent(c.rate)}% a year</span>
            </li>
          ))}
        </ul>
      )}
    </ViewCard>
  );
}
