import { lazy, Suspense, useMemo } from "react";

import { categoricalPaletteFromTokens } from "@/lib/chart-palette";
import { buildSuperReturnsOption, superReturnsChartHeight, superReturnsChartLabel } from "@/lib/charts/super-returns";
import type { SuperReturns } from "@/lib/super-returns";
import { useChartTheme } from "@/lib/use-chart-theme";

// ECharts is a large dependency, so it loads on demand.
const EChart = lazy(() => import("@/components/echart"));

/** Own return (a circle), Option-mix return (a triangle) and Plan return (a diamond and a dashed line) per financial year (ADR-0040). */
export function SuperReturnsChart({
  data,
  headline,
  testId = "super-returns-chart",
}: {
  data: SuperReturns;
  headline?: string | null;
  testId?: string;
}) {
  const theme = useChartTheme();
  const option = useMemo(() => buildSuperReturnsOption(data, categoricalPaletteFromTokens(theme)), [data, theme]);
  return (
    <div className="w-full min-w-0" data-testid={testId}>
      <Suspense fallback={<p className="text-sm text-muted-foreground">Loading chart</p>}>
        <EChart option={option} label={superReturnsChartLabel(data, headline)} className="w-full" height={superReturnsChartHeight} />
      </Suspense>
    </div>
  );
}
