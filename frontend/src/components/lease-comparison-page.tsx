import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { AlertTriangle, ArrowLeft } from "lucide-react";

import { ComparisonChart } from "@/components/comparison-chart";
import { FinancialYearSelect } from "@/components/financial-year-select";
import { buttonVariants } from "@/components/ui/button";
import { Money } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import {
  comparisonHeadline,
  comparisonModel,
  compared,
  fetchLeaseComparison,
  FIGURE_ROWS,
  gapText,
  partYearNotes,
  SOURCE_TEXT,
  type ComparedFigure,
  type ComparedOption,
  type LeaseComparison,
} from "@/lib/lease-comparison";
import { financialYearLabel } from "@/lib/tax";

function Note({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm break-words">
      <AlertTriangle size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
      <span>{children}</span>
    </p>
  );
}

const figureOf = (o: ComparedOption, key: keyof ComparedOption): ComparedFigure | null =>
  (o[key] as ComparedFigure | null) ?? null;

/** A figure's amount, or a dash where it cannot be worked out (the "Where it comes from" column says why). */
function Amount({ figure }: { figure: ComparedFigure | null }) {
  return figure ? <Money amount={figure.amount} /> : <span className="text-muted-foreground">Not applicable</span>;
}

/** The exact figures, one column per option, then each figure's inputs and source. */
function Figures({ comparison }: { comparison: LeaseComparison }) {
  const options = comparison.options;
  return (
    <div className="flex flex-col gap-4">
      <Table aria-label="Figures for each option">
        <TableHeader>
          <TableRow>
            <TableHead>Figure</TableHead>
            {options.map((o) => (
              <TableHead key={o.key} className="text-right">
                {o.name}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {FIGURE_ROWS.map((row) => (
            <TableRow key={row.key}>
              <TableCell>{row.label}</TableCell>
              {options.map((o) => (
                <TableCell key={o.key} className="text-right">
                  <Amount figure={figureOf(o, row.key)} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {options.map((o) => (
        <Table key={o.key} aria-label={`Where the figures for ${o.name} come from`}>
          <TableHeader>
            <TableRow>
              <TableHead>{o.name}</TableHead>
              <TableHead>How it was reached</TableHead>
              <TableHead>Source</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {FIGURE_ROWS.map((row) => {
              const figure = figureOf(o, row.key);
              if (!figure) return null;
              return (
                <TableRow key={row.key}>
                  <TableCell>{row.label}</TableCell>
                  <TableCell className="text-xs text-muted-foreground whitespace-normal break-words">{figure.inputs}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">{SOURCE_TEXT[figure.source] ?? figure.source}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      ))}
    </div>
  );
}

function Comparison({
  comparison,
  year,
  onYear,
}: {
  comparison: LeaseComparison;
  year: number | undefined;
  onYear: (year: number | undefined) => void;
}) {
  const label = financialYearLabel(comparison.financial_year);
  const headline = comparisonHeadline(comparison);
  const gap = gapText(comparison);
  const drawn = compared(comparison);
  const chartable = comparison.tax_available && comparison.salary_days > 0 && drawn.length > 0;
  const usingDefault = year === undefined || year === comparison.default_year;
  return (
    <div className="flex flex-col gap-4">
      <label className="flex w-full max-w-xs flex-col gap-1 text-sm">
        Financial year
        <FinancialYearSelect
          value={comparison.financial_year}
          onChange={onYear}
          years={comparison.years.map((y) => y.financial_year)}
        />
      </label>
      {usingDefault && comparison.default_note && <Note>{comparison.default_note}</Note>}
      {usingDefault && !comparison.default_note && (
        <p className="text-sm text-muted-foreground">
          Shown for FY {label}, the first financial year in which every quote is in force for the whole year.
        </p>
      )}
      {!comparison.tax_available && comparison.salary_days > 0 && <Note>{comparison.tax_note}</Note>}
      {partYearNotes(comparison).map((t) => (
        <p key={t} className="text-sm text-muted-foreground">
          {t}
        </p>
      ))}
      <ViewCard
        title={`Take-home pay and tax in FY ${label}`}
        headline={headline}
        figures={comparison.salary_days > 0 ? <Figures comparison={comparison} /> : undefined}
        figuresName="for the comparison"
      >
        {chartable ? (
          <ComparisonChart model={comparisonModel(comparison)} headline={headline} testId="lease-comparison-chart" />
        ) : null}
        {chartable && (
          <p className="text-sm text-muted-foreground">
            Each bar is the difference from <strong>No lease</strong>: the take-home pay given up, and the tax cut. A quote
            replaces the current lease in its own column; it is not added to it.
          </p>
        )}
        {gap && comparison.tax_available && <p className="text-sm text-muted-foreground">{gap}</p>}
        <p className="text-sm text-muted-foreground">
          Modelled on the Salary alone for the year: pay less pre-tax packaging, taxed by the engine on that alone (no
          deductions, offsets, HELP or other income), less the post-tax lease. No lease also means no car, so quotes compare
          with each other more reliably than with No lease. Nothing here is saved, and no quote changes any figure of
          yours. Super and reportable fringe benefits are not included yet, so the Medicare levy surcharge tier is set
          on the taxable salary alone: a quote's fringe benefits could move you back up a tier and take back part of
          its tax cut.
        </p>
      </ViewCard>
    </div>
  );
}

/** `/income-streams/$streamId/compare-quotes?year=`: a child of the Salary, no sidebar entry. */
export function LeaseComparisonPage({
  streamId,
  year,
  onYear,
}: {
  streamId: string;
  year: number | undefined;
  onYear: (year: number | undefined) => void;
}) {
  const id = Number(streamId);
  const valid = Number.isInteger(id) && id > 0;
  const query = useQuery({
    queryKey: ["leases", "comparison", { stream: id, year: year ?? null }],
    queryFn: () => fetchLeaseComparison(id, year),
    enabled: valid,
    retry: false,
    placeholderData: (previous) => previous,
  });
  const back = (
    <Link
      to="/income-streams/$streamId"
      params={{ streamId }}
      className={buttonVariants({ variant: "ghost" }) + " -ml-3 w-fit"}
    >
      <ArrowLeft size={16} aria-hidden />
      Back to the Salary
    </Link>
  );
  if (!valid || query.error) {
    return (
      <div className="flex flex-col gap-3">
        <PageHeader title="Comparison not found" description="There is no Salary at this address." />
        <div>{back}</div>
      </div>
    );
  }
  const comparison = query.data;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        {back}
        <PageHeader
          title="Compare quotes"
          description={
            comparison ? (
              <>
                {comparison.income_stream_name} · {comparison.member_name}
              </>
            ) : undefined
          }
        />
      </div>
      {comparison ? (
        <Comparison comparison={comparison} year={year} onYear={onYear} />
      ) : (
        <p className="text-muted-foreground">Loading…</p>
      )}
    </div>
  );
}
