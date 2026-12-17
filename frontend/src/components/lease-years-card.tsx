import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";

import { SeriesChart } from "@/components/series-chart";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import {
  fetchLeaseYears,
  gapNotes,
  hasFigures,
  partYearNotes,
  yearsHeadline,
  yearsModel,
  type LeaseYears,
} from "@/lib/lease-years";

/** The exact figure for each financial year and option; a gap says why in the notes under the chart. */
function YearFigures({ years }: { years: LeaseYears }) {
  const model = yearsModel(years);
  return (
    <Table aria-label="Take-home given up for each financial year">
      <TableHeader>
        <TableRow>
          <TableHead>Financial year</TableHead>
          {model.lines.map((l) => (
            <TableHead key={l.key} className="text-right">
              {l.name}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {years.years.map((row, r) => (
          <TableRow key={row.financial_year}>
            <TableCell>FY {row.label}</TableCell>
            {model.lines.map((l) => {
              const point = row.points.find((p) => p.key === l.key);
              return (
                <TableCell key={l.key} className="text-right">
                  {l.values[r] === null ? (
                    <span className="text-muted-foreground">No figure</span>
                  ) : (
                    <Money amount={l.values[r]} />
                  )}
                  {point?.part_year && (
                    <span className="block text-xs text-muted-foreground">
                      {point.lease_days} of {row.year_days} days
                    </span>
                  )}
                </TableCell>
              );
            })}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** "Year by year": a line of take-home given up per financial year, one line per option (#184). */
export function LeaseYearsCard({ streamId }: { streamId: number }) {
  const query = useQuery({
    queryKey: ["leases", "comparison-years", { stream: streamId }],
    queryFn: () => fetchLeaseYears(streamId),
    retry: false,
  });
  if (query.error) return <p role="alert" className="text-sm text-destructive">The year-by-year view could not be loaded.</p>;
  const years = query.data;
  if (!years) return <p className="text-muted-foreground">Loading…</p>;
  const headline = yearsHeadline(years);
  const gaps = gapNotes(years);
  const parts = partYearNotes(years);
  return (
    <ViewCard
      title="Take-home given up, year by year"
      headline={headline}
      figures={years.years.length > 0 ? <YearFigures years={years} /> : undefined}
      figuresName="for each year"
    >
      {hasFigures(years) && (
        <SeriesChart model={yearsModel(years)} what="take-home given up each financial year against no lease" headline={headline} testId="lease-years-chart" />
      )}
      {parts.length > 0 && (
        <div className="text-sm text-muted-foreground" data-testid="lease-years-parts">
          <p>
            A <strong>hollow marker</strong> is a part-year: the lease is in force for only some days of that year, and its
            figure is for those days, not scaled up to a year.
          </p>
          <ul className="list-disc pl-5">
            {parts.map((p) => (
              <li key={p} className="break-words">
                {p}
              </li>
            ))}
          </ul>
        </div>
      )}
      {gaps.length > 0 && (
        <div className="flex flex-col gap-2" data-testid="lease-years-gaps">
          <p className="text-sm text-muted-foreground">
            A break in a line is a year with no figure. It is never filled in from another year.
          </p>
          {gaps.map((g) => (
            <p key={`${g.year}-${g.reason}`} role="note" className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm break-words">
              <AlertTriangle size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
              <span>
                <strong>FY {g.year}</strong>
                {g.names.length > 0 && <> ({g.names.join(", ")})</>}: {g.reason}
              </span>
            </p>
          ))}
        </div>
      )}
      <p className="text-sm text-muted-foreground">
        Each point is the take-home pay given up against <strong>No lease</strong> in that financial year, from the same
        figures as the one-year view. Pay is not indexed and no tax tables are projected, so a year the Rule pack has no
        figures for is left as a gap. Nothing here is saved.
      </p>
    </ViewCard>
  );
}
