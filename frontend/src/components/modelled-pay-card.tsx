import { BuildUpChart } from "@/components/build-up-chart";
import { StatTile } from "@/components/stat-tile";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import { modelledPayHeadline, modelledPayModel } from "@/lib/modelled-pay";
import type { ModelledPay } from "@/lib/tax";

type Row = { label: string; amount: string | null; source: string };

/** Every figure, with where it comes from, so the model can be traced (behind "Show figures"). */
function rowsOf(m: ModelledPay): Row[] {
  return [
    { label: "Pay before packaging", amount: m.total_pay, source: "The Salary's gross for the year (its days in force)" },
    { label: "Pre-tax packaging", amount: m.pre_tax_packaging, source: "Lease: pre-tax portion x pay periods, for the days in force" },
    { label: "Taxable salary", amount: m.taxable_salary, source: "Pay before packaging less pre-tax packaging" },
    {
      label: "Tax (modelled)",
      amount: m.tax,
      source: m.tax === null ? m.tax_note : "Tax engine on the taxable salary alone: no deductions, HELP or other income",
    },
    { label: "Post-tax lease", amount: m.post_tax_lease, source: "Lease: post-tax portion x pay periods, for the days in force" },
    { label: "Modelled take-home", amount: m.take_home, source: "Taxable salary less tax less the post-tax lease" },
    { label: "Net pay received", amount: m.net_pay_received, source: "The income statement for the year (not stated if blank)" },
    { label: "Entered take-home", amount: m.entered_take_home, source: "The Salary's take-home, for its days in force" },
  ];
}

function Comparison({ label, diff, received, modelled }: { label: string; diff: string | null; received: string | null; modelled: string | null }) {
  if (diff === null || received === null || modelled === null) {
    return (
      <StatTile
        label={label}
        flat
        hero={<span className="text-muted-foreground">Nothing to compare</span>}
        supporting={[]}
      />
    );
  }
  return (
    <StatTile
      label={label}
      flat
      hero={<Money amount={diff} />}
      supporting={[
        { label: "Entered or stated", value: <Money amount={received} /> },
        { label: "Modelled", value: <Money amount={modelled} /> },
      ]}
    />
  );
}

/**
 * "Take-home, modelled from the lease" (view `tax.modelled-pay`, shape `build-up`): a Salary's pay
 * before packaging down to the take-home the lease and the tax engine give, then two stat tiles with
 * each comparison's Unreconciled (the figure received or entered, less the modelled one; signed and
 * always shown). The exact figures sit behind "Show figures".
 */
export function ModelledPayCard({ item }: { item: ModelledPay }) {
  const first = item.name.split(" ")[0];
  const model = modelledPayModel(item);
  const headline = modelledPayHeadline(item, first);
  return (
    <div data-testid="modelled-pay">
      <ViewCard
        title={`${item.name}: take-home from the lease`}
        headline={headline}
        figures={
          <Table aria-label={`Figures behind ${item.name}'s modelled take-home`}>
            <TableHeader>
              <TableRow>
                <TableHead>Figure</TableHead>
                <TableHead className="text-right">Amount</TableHead>
                <TableHead>Where it comes from</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rowsOf(item).map((r) => (
                <TableRow key={r.label}>
                  <TableCell>{r.label}</TableCell>
                  <TableCell className="text-right">{r.amount === null ? "Not available" : <Money amount={r.amount} />}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">{r.source}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        }
        figuresName={`${item.name} modelled take-home`}
      >
        {model ? (
          <BuildUpChart model={model} what={`${item.name}'s pay for the year, down to modelled take-home`} headline={headline} testId="modelled-pay-chart" />
        ) : (
          <p className="text-sm" data-testid="modelled-pay-no-tax">
            {item.tax_note || "Tax could not be worked out for this year."} Nothing is drawn: a take-home without tax would
            mislead.
          </p>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <Comparison
            label="Unreconciled against net pay received"
            diff={item.unreconciled_vs_received}
            received={item.net_pay_received}
            modelled={item.take_home}
          />
          <Comparison
            label="Unreconciled against entered take-home"
            diff={item.unreconciled_vs_entered}
            received={item.entered_take_home}
            modelled={item.take_home}
          />
        </div>
        <p className="text-sm text-muted-foreground">
          A model, not a fact. Tax is worked out on the salary alone (no deductions, HELP or other income), so a
          difference is shown as Unreconciled and never hidden. Unreconciled is the figure received or entered less the
          modelled one.
        </p>
      </ViewCard>
    </div>
  );
}
