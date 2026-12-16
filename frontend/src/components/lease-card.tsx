import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { AlertTriangle, GitCompare, MoreHorizontal, Plus } from "lucide-react";
import { useRef, useState } from "react";

import { BuildUpChart } from "@/components/build-up-chart";
import { GeneralError } from "@/components/form-fields";
import { LeaseSheet } from "@/components/lease-form";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import { longDate } from "@/lib/due-cards";
import {
  acceptLeaseQuote,
  deleteLease,
  fetchAcceptance,
  fetchLeaseQuotes,
  fetchLeases,
  payFlowHeadline,
  payFlowModel,
  periodNoun,
  termText,
  type Lease,
  type LeaseKind,
} from "@/lib/leases";
import type { IncomeStream } from "@/lib/income-streams";
import { useRefreshLeases } from "@/lib/use-refresh-leases";

const PERIODS: Record<string, number> = { weekly: 52, fortnightly: 26, monthly: 12 };

type FigureRow = { label: string; amount?: string | null; text?: string; source: string };

/** Every figure with where it came from: entered on the lease, taken from the Salary, or worked out. */
export function leaseFigures(lease: Lease, stream: Pick<IncomeStream, "name">): FigureRow[] {
  const noun = periodNoun(lease.frequency);
  const periods = PERIODS[lease.frequency] ?? 0;
  const entered = lease.status === "quote" ? "Entered on this quote" : "Entered on this lease";
  const fromSalary = `${stream.name}: the figure a year divided by ${periods}`;
  const f = lease.flow;
  const total = lease.term.payments_total;
  return [
    { label: `Pay before packaging a ${noun}`, amount: f.gross, source: `${fromSalary} (gross pay)` },
    { label: "Pre-tax packaging", amount: lease.pre_tax_portion, source: entered },
    {
      label: "Tax and other deductions",
      amount: f.tax_and_other,
      source: "Worked out: what is left of pay after the other lines. Not a tax calculation",
    },
    { label: "Post-tax lease", amount: lease.post_tax_portion, source: entered },
    { label: `Take-home a ${noun}`, amount: f.take_home, source: `${fromSalary} (take-home pay)` },
    { label: `Lease payment a ${noun}`, amount: lease.payment, source: `${entered}. The two portions should add up to it` },
    {
      label: "Running costs (included in the payment)",
      amount: lease.running_costs,
      text: lease.running_costs === null ? "Not entered" : undefined,
      source: entered,
    },
    {
      label: "Taxable value a year",
      amount: lease.taxable_value,
      text: lease.taxable_value === null ? "Not entered" : undefined,
      source: `${entered}. Not used in any calculation yet`,
    },
    { label: "Starts", text: longDate(lease.start_on), source: entered },
    { label: "Ends", text: longDate(lease.end_on), source: entered },
    {
      label: "Payments left",
      text: termText(lease) + (total === null ? "" : ` of ${total}`),
      source: `Worked out from the dates, as at ${longDate(lease.term.as_at)}`,
    },
    {
      label: `Residual due ${longDate(lease.end_on)}`,
      amount: lease.residual,
      source: `${entered}. Not part of the payments`,
    },
  ];
}

function FiguresTable({ lease, stream }: { lease: Lease; stream: Pick<IncomeStream, "name"> }) {
  return (
    <Table aria-label={`Figures for ${lease.name}`}>
      <TableHeader>
        <TableRow>
          <TableHead>Figure</TableHead>
          <TableHead className="text-right">Amount</TableHead>
          <TableHead>Where it comes from</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {leaseFigures(lease, stream).map((r) => (
          <TableRow key={r.label}>
            <TableCell>{r.label}</TableCell>
            <TableCell className="text-right">
              {r.text ?? <Money amount={r.amount ?? null} />}
            </TableCell>
            <TableCell className="text-xs text-muted-foreground">{r.source}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** Delete lease, always confirmed: it names the lease and says what stays. */
function DeleteLeaseDialog({
  lease,
  kind,
  open,
  onOpenChange,
  onCloseAutoFocus,
}: {
  lease: Lease;
  kind: LeaseKind;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus: (e: Event) => void;
}) {
  const noun = kind === "quote" ? "quote" : "lease";
  const refresh = useRefreshLeases();
  const remove = useMutation({
    mutationFn: () => deleteLease(lease.id, kind),
    onSuccess: () => {
      onOpenChange(false);
      refresh();
    },
  });
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) remove.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete {lease.name}?</AlertDialogTitle>
          <AlertDialogDescription>
            The Salary stays as it is. The deletion is recorded in the Audit trail, which keeps what the {noun} said.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <GeneralError error={remove.error} />
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={remove.isPending}
            onClick={(e) => {
              e.preventDefault(); // stay open until the server accepts, so errors show here
              remove.mutate();
            }}
          >
            Delete {noun}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * Accept this quote, always confirmed: it lists what will change, with the warnings the server finds
 * (an overlap with a Lease on the Salary, a missing start date). Nothing is refused, and the current
 * Lease is never ended here: the link goes to it so its end date can be edited.
 */
function AcceptQuoteDialog({
  quote,
  open,
  onOpenChange,
}: {
  quote: Lease;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const refresh = useRefreshLeases();
  const preview = useQuery({
    queryKey: ["leases", "acceptance", quote.id],
    queryFn: () => fetchAcceptance(quote.id),
    enabled: open,
    gcTime: 0,
  });
  const accept = useMutation({
    mutationFn: () => acceptLeaseQuote(quote.id),
    onSuccess: () => {
      onOpenChange(false);
      refresh();
    },
  });
  const from = longDate(quote.start_on);
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) accept.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Accept {quote.name} as your lease?</AlertDialogTitle>
          <AlertDialogDescription>
            It moves from Lease quotes to the Leases on this Salary. From {from} it will count in:
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ul className="list-disc space-y-1 pl-5 text-sm">
          <li>the Tax estimate (the salary it fills in and the post-tax lease cost)</li>
          <li>the Income reconciliation (modelled take-home and reportable fringe benefits)</li>
          <li>the Position, where its residual of <Money amount={quote.residual} /> shows as a commitment</li>
          <li>the projection&apos;s super base, where the Salary counts it</li>
        </ul>
        <p className="text-sm text-muted-foreground">
          Your current lease is not changed or ended. Accepting is recorded in the Audit trail.
        </p>
        {preview.error && <p className="text-destructive text-sm">Could not check the dates: {preview.error.message}</p>}
        {(preview.data ?? []).map((w) => (
          <p
            key={w.message}
            role="alert"
            className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm break-words"
          >
            <AlertTriangle size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
            <span>
              {w.message}
              {w.lease_id !== null && (
                <>
                  {" "}
                  <Link
                    to="/income-streams/$streamId"
                    params={{ streamId: String(quote.income_stream_id) }}
                    className="underline"
                    onClick={() => {
                      onOpenChange(false);
                      setTimeout(() => document.getElementById(`lease-${w.lease_id}`)?.scrollIntoView(), 0);
                    }}
                  >
                    Edit that lease&apos;s end date
                  </Link>
                </>
              )}
            </span>
          </p>
        ))}
        <GeneralError error={accept.error} />
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            variant="default"
            disabled={accept.isPending}
            onClick={(e) => {
              e.preventDefault(); // stay open until the server accepts, so errors show here
              accept.mutate();
            }}
          >
            Accept quote
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * "One pay period" (view `lease.pay-flow`, shape `build-up`, form `waterfall`, no switch): where a
 * pay period's gross goes, from pay before packaging to take-home. The headline leads; the exact
 * figures (running costs, term, payments left, the residual) sit behind "Show figures", each with
 * where it came from. Warnings about figures that disagree are always visible, never a rejection.
 */
export function LeaseCard({
  lease,
  stream,
  kind = "lease",
}: {
  lease: Lease;
  stream: IncomeStream;
  kind?: LeaseKind;
}) {
  const refresh = useRefreshLeases();
  const [deleting, setDeleting] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);
  const noun = kind === "quote" ? "quote" : "lease";
  const headline = payFlowHeadline(lease);
  return (
    <>
      <ViewCard
        title={lease.name}
        headline={
          kind === "quote" ? (
            <>
              <Badge className="mr-2 align-middle">Quote</Badge>
              {headline}
            </>
          ) : (
            headline
          )
        }
        toolbar={
          <>
            {kind === "quote" && <Button onClick={() => setAccepting(true)}>Accept this quote</Button>}
            <LeaseSheet
              lease={lease}
              streamId={stream.id}
              kind={kind}
              onSaved={refresh}
              trigger={<Button variant="outline">Edit {noun}</Button>}
            />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button ref={menuRef} variant="outline" aria-label={`More actions for ${lease.name}`} className="px-2">
                  <MoreHorizontal size={16} aria-hidden />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                <DropdownMenuItem destructive onSelect={() => setDeleting(true)}>
                  Delete {noun}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </>
        }
        figures={<FiguresTable lease={lease} stream={stream} />}
        figuresName={lease.name}
      >
        {lease.warnings.map((w) => (
          <p
            key={w}
            role="alert"
            className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm break-words"
          >
            <AlertTriangle size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
            {w}
          </p>
        ))}
        {!lease.flow.consistent && (
          <p role="alert" className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
            <AlertTriangle size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
            Take-home pay is more than pay less the packaging, so the tax and other bar is drawn as a rise. Check the
            Salary&apos;s gross and take-home against this lease.
          </p>
        )}
        <BuildUpChart
          model={payFlowModel(lease)}
          what={`one ${periodNoun(lease.frequency)} of pay for ${lease.name}`}
          headline={headline}
          testId={kind === "quote" ? "lease-quote-pay-flow" : "lease-pay-flow"}
        />
        <p className="text-sm text-muted-foreground">
          One pay period of the Salary, as entered. Tax and other is the balance, not a tax calculation: the Income
          reconciliation works the real tax out.{" "}
          {kind === "quote"
            ? "A quote is not part of the Position, the Income reconciliation, the Tax estimate or the projection: it changes none of your figures."
            : "The lease lowers the Tax estimate's prefilled salary and, unless the Salary pays super on full pay, the pay the projection works employer super out on; it does not change take-home in the projection yet (coming later)."}
        </p>
      </ViewCard>
      {kind === "quote" && <AcceptQuoteDialog key={`accept-${lease.id}`} quote={lease} open={accepting} onOpenChange={setAccepting} />}
      <DeleteLeaseDialog
        key={lease.id}
        lease={lease}
        kind={kind}
        open={deleting}
        onOpenChange={setDeleting}
        onCloseAutoFocus={(e) => {
          e.preventDefault();
          menuRef.current?.focus();
        }}
      />
    </>
  );
}

/** The leases packaged from a Salary, each a card, with the way to state one. */
export function LeasesSection({ stream }: { stream: IncomeStream }) {
  const refresh = useRefreshLeases();
  const leases = useQuery({ queryKey: ["leases", { stream: stream.id }], queryFn: () => fetchLeases(stream.id) });
  const rows = leases.data ?? [];
  return (
    <section aria-label="Novated leases" className="flex flex-col gap-3">
      {leases.error && <p className="text-destructive">Could not load the leases: {leases.error.message}</p>}
      {rows.map((l) => (
        <div key={l.id} id={`lease-${l.id}`} className="scroll-mt-4">
          <LeaseCard lease={l} stream={stream} />
        </div>
      ))}
      {leases.data && rows.length === 0 && (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <p className="text-muted-foreground">
              No novated lease on this Salary. State one to see how a pay period splits.
            </p>
            <LeaseSheet
              streamId={stream.id}
              onSaved={refresh}
              trigger={
                <Button variant="outline">
                  <Plus size={16} aria-hidden />
                  Add novated lease
                </Button>
              }
            />
          </CardContent>
        </Card>
      )}
      {rows.length > 0 && (
        <div>
          <LeaseSheet
            streamId={stream.id}
            onSaved={refresh}
            trigger={
              <Button variant="ghost">
                <Plus size={16} aria-hidden />
                Add another lease
              </Button>
            }
          />
        </div>
      )}
    </section>
  );
}

/**
 * The Lease quotes on a Salary: offers being considered, each a card with its pay-flow chart (the
 * lease card's, one pay period) and its figures behind "Show figures". A quote is a candidate and
 * changes no figure of the household. "Compare quotes" opens the Lease comparison, a child screen.
 */
export function LeaseQuotesSection({ stream }: { stream: IncomeStream }) {
  const refresh = useRefreshLeases();
  const quotes = useQuery({
    queryKey: ["leases", "quotes", { stream: stream.id }],
    queryFn: () => fetchLeaseQuotes(stream.id),
  });
  const rows = quotes.data ?? [];
  return (
    <section aria-label="Lease quotes" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Lease quotes</h2>
        {rows.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <LeaseSheet
              streamId={stream.id}
              kind="quote"
              onSaved={refresh}
              trigger={
                <Button variant="outline">
                  <Plus size={16} aria-hidden />
                  Add a quote
                </Button>
              }
            />
            <Link
              to="/income-streams/$streamId/compare-quotes"
              params={{ streamId: String(stream.id) }}
              className={buttonVariants({ variant: "default" })}
            >
              <GitCompare size={16} aria-hidden />
              Compare quotes
            </Link>
          </div>
        )}
      </div>
      {quotes.error && <p className="text-destructive">Could not load the quotes: {quotes.error.message}</p>}
      {rows.map((q) => (
        <LeaseCard key={q.id} lease={q} stream={stream} kind="quote" />
      ))}
      {quotes.data && rows.length === 0 && (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <p className="text-muted-foreground">
              No quotes on this Salary. Add one when you are offered a lease to see how a pay period would split. A quote
              changes none of your figures.
            </p>
            <LeaseSheet
              streamId={stream.id}
              kind="quote"
              onSaved={refresh}
              trigger={
                <Button variant="outline">
                  <Plus size={16} aria-hidden />
                  Add a quote
                </Button>
              }
            />
          </CardContent>
        </Card>
      )}
    </section>
  );
}
