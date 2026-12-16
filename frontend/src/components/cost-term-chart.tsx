import { lazy, Suspense, useMemo } from "react";

import { categoricalPaletteFromTokens } from "@/lib/chart-palette";
import { buildCostTermOption, costChartHeight, costChartLabel, type CostTermItem } from "@/lib/charts/cost-term";
import { useChartTheme } from "@/lib/use-chart-theme";

// ECharts is a large dependency, so it loads on demand.
const EChart = lazy(() => import("@/components/echart"));

/** A stacked bar of each quote's cost over the term, in take-home given up and residual (ADR-0038). */
export function CostTermChart({
  items,
  headline,
  testId = "cost-term-chart",
}: {
  items: CostTermItem[];
  headline?: string | null;
  testId?: string;
}) {
  const theme = useChartTheme();
  const option = useMemo(() => buildCostTermOption(items, categoricalPaletteFromTokens(theme)), [items, theme]);
  return (
    <div className="w-full min-w-0" data-testid={testId}>
      <Suspense fallback={<p className="text-sm text-muted-foreground">Loading chart</p>}>
        <EChart option={option} label={costChartLabel(items, headline)} className="w-full" height={costChartHeight(items.length)} />
      </Suspense>
    </div>
  );
}
