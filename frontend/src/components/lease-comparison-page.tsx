import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { AlertTriangle, ArrowLeft, CalendarDays, ChartLine } from "lucide-react";

import { ComparisonChart } from "@/components/comparison-chart";
import { CostTermChart } from "@/components/cost-term-chart";
import { FinancialYearSelect } from "@/components/financial-year-select";
import { LeaseYearsCard } from "@/components/lease-years-card";
import { buttonVariants } from "@/components/ui/button";
import { Money } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { SegmentedControl, type SegmentOption } from "@/components/ui/segmented-control";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatTile } from "@/components/stat-tile";
import { ViewCard } from "@/components/view-card";
import { stackable } from "@/lib/charts/cost-term";
import {
  costHeadline,
  costItems,
  costTiles,
  comparisonHeadline,
  comparisonModel,
  compared,
  fetchLeaseComparison,
  FIGURE_ROWS,
  gapText,
  missingNotes,
  needsFbtCapture,
  partYearNotes,
  quotesOf,
  SOURCE_TEXT,
  type ComparedFigure,
  type ComparedOption,
  type CostTile,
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

/** The quote's cost over the term as a tile: the figure, or what is missing. */
function CostTileView({ tile, year }: { tile: CostTile; year: string }) {
  return (
    <StatTile
      compact
      label={tile.name}
      hero={tile.cost === null ? <span className="text-base font-normal text-muted-foreground">Not available</span> : <Money amount={tile.cost} />}
      supporting={[
        { label: "Take-home given up", value: <Money amount={tile.givenUp} /> },
        { label: "Residual", value: <Money amount={tile.residual} /> },
      ]}
      flat
    >
      <p className="text-xs break-words text-muted-foreground">
        {tile.cost === null
          ? tile.why
          : `Cost over the term: ${tile.termDays} days at FY ${year}'s figures. The residual is a stated figure due ${tile.residualOn ?? "at the end"}, not a modelled cash flow.`}
      </p>
    </StatTile>
  );
}

/** Each quote's term, take-home given up over it, residual and cost, with how each was reached. */
function CostFigures({ comparison }: { comparison: LeaseComparison }) {
  const quotes = quotesOf(comparison);
  return (
    <div className="flex flex-col gap-4">
      <Table aria-label="Cost over the term for each quote">
        <TableHeader>
          <TableRow>
            <TableHead>Quote</TableHead>
            <TableHead className="text-right">Term (days)</TableHead>
            <TableHead className="text-right">Take-home given up over the term</TableHead>
            <TableHead className="text-right">Residual</TableHead>
            <TableHead>Residual due</TableHead>
            <TableHead className="text-right">Cost over the term</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {quotes.map((o) => (
            <TableRow key={o.key}>
              <TableCell>{o.name}</TableCell>
              <TableCell className="text-right tabular-nums">{o.term_days ?? "—"}</TableCell>
              <TableCell className="text-right">
                <Amount figure={o.term_take_home_given_up} />
              </TableCell>
              <TableCell className="text-right">
                <Amount figure={o.residual} />
              </TableCell>
              <TableCell className="tabular-nums">{o.residual_on ?? "—"}</TableCell>
              <TableCell className="text-right">
                <Amount figure={o.cost_over_term} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
        {quotes.map((o) => (
          <li key={o.key} className="break-words">
            <strong>{o.name}:</strong> {o.cost_over_term?.inputs}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Leads the screen: what each quote costs over its term, split into take-home given up and the residual. */
function CostCard({ comparison }: { comparison: LeaseComparison }) {
  const tiles = costTiles(comparison);
  const year = financialYearLabel(comparison.financial_year);
  const items = costItems(comparison);
  const headline = costHeadline(comparison);
  const warned = comparison.options.filter((o) => o.fringe_warnings.length > 0);
  const missing = missingNotes(comparison);
  if (comparison.salary_days === 0 || tiles.length === 0) return null;
  return (
    <ViewCard
      title="What each quote costs over its term"
      headline={headline}
      figures={<CostFigures comparison={comparison} />}
      figuresName="for the cost over the term"
    >
      <div className="grid gap-3 sm:grid-cols-2" data-testid="cost-tiles">
        {tiles.map((t) => (
          <CostTileView key={t.key} tile={t} year={year} />
        ))}
      </div>
      {items.length > 0 && stackable(items) && <CostTermChart items={items} headline={headline} testId="cost-term-chart" />}
      {warned.map((o) =>
        o.fringe_warnings.map((w) => (
          <Note key={`${o.key}-${w}`}>
            <strong>{o.name}:</strong> {w}
          </Note>
        )),
      )}
      {missing.map((m) => (
        <Note key={m}>
          {m}
          {needsFbtCapture(m) && (
            <>
              {" "}
              <Link to="/rule-figures" className="underline">
                Open Rule figures
              </Link>
              .
            </>
          )}
        </Note>
      ))}
      <p className="text-sm text-muted-foreground">
        The cost over the term is the take-home pay a quote gives up against no lease, held at FY {year}&apos;s figures for
        every day of its term, plus its residual. The residual is a <strong>stated figure</strong> at the quote&apos;s end
        date, not a modelled cash flow: how it is paid is not worked out. It is not a forecast. It leaves out:
      </p>
      <ul className="list-disc pl-5 text-sm text-muted-foreground" data-testid="cost-exclusions">
        {comparison.exclusions.map((e) => (
          <li key={e} className="break-words">
            {e}
          </li>
        ))}
      </ul>
    </ViewCard>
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
      <CostCard comparison={comparison} />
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
          with each other more reliably than with No lease. Each quote&apos;s reportable fringe benefits count towards the
          Medicare levy surcharge income (not taxable income), so a quote could move you back up a surcharge tier. Nothing
          here is saved, and no quote changes any figure of yours.
        </p>
      </ViewCard>
    </div>
  );
}

/** `/income-streams/$streamId/compare-quotes?year=`: a child of the Salary, no sidebar entry. */
export type ComparisonView = "year" | "years";
const VIEW_OPTIONS: SegmentOption<ComparisonView>[] = [
  { value: "year", label: "One year", icon: CalendarDays },
  { value: "years", label: "Year by year", icon: ChartLine },
];

export function LeaseComparisonPage({
  streamId,
  year,
  onYear,
  view = "year",
  onView,
}: {
  streamId: string;
  year: number | undefined;
  onYear: (year: number | undefined) => void;
  view?: ComparisonView;
  onView?: (view: ComparisonView) => void;
}) {
  const id = Number(streamId);
  const valid = Number.isInteger(id) && id > 0;
  const query = useQuery({
    queryKey: ["leases", "comparison", { stream: id, year: year ?? null }],
    queryFn: () => fetchLeaseComparison(id, year),
    enabled: valid && view === "year",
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
  const switcher = onView && (
    <SegmentedControl label="Compare over" name="lease-comparison-view" value={view} options={VIEW_OPTIONS} onChange={onView} />
  );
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
      {switcher && <div className="flex items-center gap-2 text-sm">{switcher}<span className="text-muted-foreground">{view === "year" ? "One year" : "Year by year"}</span></div>}
      {view === "years" ? (
        <LeaseYearsCard streamId={id} />
      ) : comparison ? (
        <Comparison comparison={comparison} year={year} onYear={onYear} />
      ) : (
        <p className="text-muted-foreground">Loading…</p>
      )}
    </div>
  );
}
