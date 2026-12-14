import { Link } from "@tanstack/react-router";

import { FiguresDisclosure } from "@/components/figures-disclosure";
import { StatTile } from "@/components/stat-tile";
import { FigureSource } from "@/components/tax-record-trace";
import { Badge } from "@/components/ui/badge";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { FRINGE_SOURCE, fringeHeadline } from "@/lib/fringe";
import { financialYearLabel, type FringeBenefit } from "@/lib/tax";

type Row = { label: string; amount: string; source: string };

function rowsOf(item: FringeBenefit): Row[] {
  const p = item.prediction;
  if (!p) return [];
  const rows: Row[] = [];
  for (const l of p.leases) {
    rows.push(
      {
        label: `Taxable value, ${l.name}`,
        amount: l.taxable_value,
        source:
          l.annual_taxable_value === null
            ? l.note
            : `${l.annual_taxable_value} a year (entered on the lease) for ${l.days} of ${l.year_days} days in force`,
      },
      {
        label: "Employee contribution",
        amount: l.contribution,
        source: "Lease: post-tax portion x pay periods in force",
      },
      { label: "Shortfall", amount: l.shortfall, source: "Taxable value less contribution, never below nil" },
    );
  }
  rows.push(
    {
      label: "Taxable value after contribution",
      amount: p.taxable_after_contribution,
      source: p.below_threshold
        ? "At or below the reporting threshold, so nothing is reported"
        : "Above the reporting threshold, so it is reported",
    },
    { label: "Reporting threshold", amount: p.threshold, source: "Rule figure, captured" },
    { label: "Gross-up rate", amount: "", source: `${p.gross_up_rate} (Rule figure, captured)` },
    {
      label: "Reportable fringe benefits",
      amount: p.amount,
      source: `Shortfall grossed up, for the FBT year ${p.fbt_year_start} to ${p.fbt_year_end}`,
    },
  );
  return rows;
}

/**
 * "Reportable fringe benefits" (view `tax.fringe-benefits`, shape `figure`: a stat tile), beside the
 * Income reconciliation. The figure in use is source-marked: the income statement's (Records win),
 * the lease's, or not worked out because the FBT figures are not captured. "Show why this figure"
 * lists the inputs, values and sources. A shortfall is a stated warning, never adjusted.
 */
export function FringeBenefitCard({ item, year }: { item: FringeBenefit; year: number }) {
  const first = item.name.split(" ")[0];
  const label = financialYearLabel(year);
  const p = item.prediction;
  return (
    <div data-testid="fringe-benefit">
      <StatTile
        label={`${item.name}: reportable fringe benefits`}
        hero={item.amount === null ? <span className="text-muted-foreground">Not worked out</span> : <Money amount={item.amount} />}
        headline={fringeHeadline(item, first, label)}
        supporting={[
          ...(item.source === "record" && p ? [{ label: "Lease works out to", value: <Money amount={p.amount} /> }] : []),
          ...(p && item.source !== "record" ? [{ label: "After contribution", value: <Money amount={p.taxable_after_contribution} /> }] : []),
        ]}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={item.source === "not_captured" ? "flagged" : "info"} data-testid="fringe-source">
            {FRINGE_SOURCE[item.source]}
          </Badge>
          {item.note && <span className="text-xs text-muted-foreground">{item.note}</span>}
          {item.source === "not_captured" && (
            <Link to="/rule-figures" search={{ fy: year }} className="text-sm text-primary underline underline-offset-4">
              Capture the FBT figures
            </Link>
          )}
        </div>
        {item.warnings.map((w) => (
          <p key={w} className="text-sm text-warning" role="status" data-testid="fringe-warning">
            {w}
          </p>
        ))}
        {p && (
          <FiguresDisclosure label="why this figure" name={`${item.name} reportable fringe benefits`}>
            <div className="flex flex-col gap-3">
              <Table aria-label={`Why ${item.name}'s reportable fringe benefits are this figure`}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Figure</TableHead>
                    <TableHead className="text-right">Amount</TableHead>
                    <TableHead>Where it comes from</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rowsOf(item).map((r, i) => (
                    <TableRow key={`${r.label}-${i}`}>
                      <TableCell>{r.label}</TableCell>
                      <TableCell className="text-right">{r.amount === "" ? "" : <Money amount={r.amount} />}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">{r.source}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <ul className="flex flex-col gap-2">
                {item.figures.map((f) => (
                  <FigureSource key={f.key} figure={f} />
                ))}
              </ul>
            </div>
          </FiguresDisclosure>
        )}
      </StatTile>
    </div>
  );
}
