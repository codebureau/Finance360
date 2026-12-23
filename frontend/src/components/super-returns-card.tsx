import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { SuperReturnsChart } from "@/components/super-returns-chart";
import { ViewCard } from "@/components/view-card";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  fetchSuperReturns,
  figureText,
  percentText,
  planStatusText,
  superReturnsHeadline,
  yearName,
  type PlanReturn,
  type SuperReturns,
} from "@/lib/super-returns";

/**
 * "What your super earned" on a super Account (ADR-0040, view key `super.returns`): a headline and
 * a dot chart of each year's Own return against the Plan return, with the working behind "Show
 * figures". The Option-mix return is coming later.
 */
export function SuperReturnsCard({ accountId }: { accountId: number }) {
  const query = useQuery({ queryKey: ["super-returns", accountId], queryFn: () => fetchSuperReturns(accountId) });
  if (query.isLoading) return <p className="text-sm text-muted-foreground">Loading returns</p>;
  if (!query.data) return null;
  const data = query.data;
  const headline = superReturnsHeadline(data);
  const plan = data.plan_return;
  return (
    <ViewCard
      title="What your super earned"
      headline={headline}
      figures={<Working data={data} />}
      figuresName="super returns"
    >
      {data.years.length > 0 && <SuperReturnsChart data={data} headline={headline} />}
      {plan.status !== "ok" && <p className="text-sm text-muted-foreground">{planStatusText(plan)}</p>}
      <p className="text-xs text-muted-foreground">
        Own return is the year&apos;s earnings over the opening balance plus half the money in less out, as if it
        arrived evenly through the year. The plan figure is what the Likely Scenario assumes for the Account&apos;s mix
        today, not what the plan assumed in each past year.
      </p>
    </ViewCard>
  );
}

function Working({ data }: { data: SuperReturns }) {
  return (
    <div className="flex flex-col gap-6">
      {data.years.length > 0 && <OwnWorking data={data} />}
      <PlanWorking plan={data.plan_return} />
    </div>
  );
}

function OwnWorking({ data }: { data: SuperReturns }) {
  return (
    <section aria-label="How each Own return was worked out" className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">How each Own return was worked out</h3>
      <p className="text-sm text-muted-foreground">
        Own return = investment returns / (opening + (contributions in - withdrawals) / 2). The withdrawals are the
        statement&apos;s, so they include contributions tax and fees taken from the account: that is why this can sit
        below the fund&apos;s own headline figure.
      </p>
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Year</TableHead>
              <TableHead className="text-right">Opening</TableHead>
              <TableHead className="text-right">Contributions in</TableHead>
              <TableHead className="text-right">Withdrawals</TableHead>
              <TableHead className="text-right">Investment returns</TableHead>
              <TableHead className="text-right">Own return</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.years.map((y) => (
              <TableRow key={y.statement_id}>
                <TableCell>
                  <Link
                    to="/accounts/$accountId/super-statements/$statementId"
                    params={{ accountId: String(data.account_id), statementId: String(y.statement_id) }}
                    className="font-medium whitespace-nowrap text-primary underline underline-offset-4"
                  >
                    FY {yearName(y.financial_year)}
                  </Link>
                </TableCell>
                {(["opening", "contributions_in", "withdrawals", "investment_returns"] as const).map((k) => (
                  <TableCell key={k} className="text-right">
                    <Money amount={y.inputs[k]} currency={y.currency} />
                  </TableCell>
                ))}
                <TableCell className="text-right">{figureText(y.own_return)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}

function PlanWorking({ plan }: { plan: PlanReturn }) {
  if (plan.status !== "ok" || !plan.rate || plan.rate.ppm === null) return null;
  const basis = plan.basis === "asset_class" ? "its asset-class mix" : "the superannuation Category return";
  return (
    <section aria-label="Where the plan return came from" className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">Where the plan return came from</h3>
      <p className="text-sm text-muted-foreground">
        {plan.scenario_name} Scenario, on {basis}
        {plan.as_at ? `, read from the Super statement of ${plan.as_at}` : ""}: {percentText(plan.rate.ppm)}. Money with
        no asset-class return takes the superannuation Category return
        {plan.category_rate_percent ? ` (${plan.category_rate_percent}%)` : ""}.
      </p>
      {plan.classes.length > 0 && (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Asset class</TableHead>
                <TableHead className="text-right">Held</TableHead>
                <TableHead className="text-right">Share</TableHead>
                <TableHead className="text-right">Return</TableHead>
                <TableHead>Stated by</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {plan.classes.map((c) => (
                <TableRow key={c.asset_class}>
                  <TableCell>{c.name}</TableCell>
                  <TableCell className="text-right">
                    <Money amount={c.amount} />
                  </TableCell>
                  <TableCell className="text-right">{percentText(c.weight_ppm)}</TableCell>
                  <TableCell className="text-right">{c.rate_percent}%</TableCell>
                  <TableCell>{c.layer === "scenario" ? plan.scenario_name : "Household defaults"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {plan.fallback.length > 0 && (
        <div className="flex flex-col gap-1">
          <p className="text-sm font-medium">At the Category return ({percentText(plan.fallback_weight_ppm)} of the mix)</p>
          <ul className="list-disc pl-5 text-sm text-muted-foreground">
            {plan.fallback.map((f, i) => (
              <li key={i}>
                {f.detail ?? f.reason_text}: <Money amount={f.amount} /> ({f.reason_text})
              </li>
            ))}
          </ul>
        </div>
      )}
      {plan.profiles.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-muted-foreground">
          {plan.profiles.map((p, i) => (
            <li key={i}>
              {p.instrument}: Exposure profile as at {p.as_at}
              {p.band ? `, ${p.band}` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
