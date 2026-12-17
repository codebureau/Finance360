import { useMutation } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { DocumentFrame } from "@/components/document-frame";
import { FiguresDisclosure } from "@/components/figures-disclosure";
import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
import { PageMark } from "@/components/page-mark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Money } from "@/components/ui/money";
import { readDocument, type Reading } from "@/lib/documents";
import type { Lease } from "@/lib/leases";
import {
  FREQUENCY_LABEL,
  fillOf,
  grossFrom,
  leaseChecks,
  PERIOD_UNIT,
  PERIODS_PER_YEAR,
  SALARY_TARGET,
  type LeaseCheck,
  type PayFrequency,
  type PayslipFill,
} from "@/lib/payslip-fill";

const CHECK_NAME: Record<LeaseCheck["key"], string> = {
  pre_tax_packaging: "Pre-tax packaging",
  post_tax_lease: "Post-tax lease deduction",
};

/** Whether the payslip's own sum disagrees: the person must tick before saving. */
const sumDisagrees = (reading: Reading | null) => !!reading?.checks.some((c) => c.status === "disagree");

/** The Lease checks, each with both figures; they never change the Lease (ADR-0037). */
function LeaseChecks({ checks }: { checks: LeaseCheck[] }) {
  return (
    <ul aria-label="Checks against the Lease" className="flex flex-col gap-1">
      {checks.map((c) => (
        <li key={c.key} className="flex flex-wrap items-center gap-x-2" data-testid={`lease-check-${c.key}`}>
          <Badge variant={c.status === "matches" ? "ok" : "flagged"}>
            {c.status === "matches" ? "Matches" : "Differs"}
          </Badge>
          <span>
            {CHECK_NAME[c.key]}: payslip <Money amount={c.payslip} />, Lease <Money amount={c.lease} />
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * "Read from a payslip" on the Salary form (issue #173, ADR-0026 section 4): a pre-fill, not an
 * Import and never a Tax record. The PDF is read on the server with nothing stored; the gross pay
 * for the period is annualised by the pay frequency into the form's gross pay a year for the person
 * to check, the PDF sits beside the form, and on save the form files it in the Library, linked to
 * the Salary. The payslip's packaging and lease deduction are only compared with the Salary's Lease
 * (`leases`; `undefined` while the Salary is not yet saved), and year-to-date figures are shown for
 * information.
 */
export function usePayslipReader(opts: {
  leases: readonly Lease[] | undefined;
  /** Fill the form's gross pay a year. */
  apply: (grossAnnual: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [fill, setFill] = useState<PayslipFill | null>(null);
  // The chosen PDF is always shown beside the form; only one a profile claimed is filed on save.
  const [shown, setShown] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [frequency, setFrequency] = useState<PayFrequency | "">("");
  const [filled, setFilled] = useState(false);
  const [checked, setChecked] = useState(false);
  const [page, setPage] = useState<number | null>(null);
  const [jump, setJump] = useState(0);
  const preview = useMemo(() => (shown ? URL.createObjectURL(shown) : null), [shown]);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );

  const fillGross = (next: PayslipFill, chosen: PayFrequency | "") => {
    const gross = grossFrom(next, chosen || null);
    if (gross !== null) opts.apply(gross);
    setFilled(gross !== null);
  };

  const read = useMutation({
    mutationFn: (chosen: File) => readDocument(chosen, SALARY_TARGET, null),
    onSuccess: (result, chosen) => {
      const next = fillOf(result);
      const claimed = result.outcome !== "unrecognised";
      setReading(result);
      setFill(next);
      setChecked(false);
      setPage(null);
      setShown(chosen);
      setFile(claimed ? chosen : null);
      setFrequency(next.frequency ?? "");
      if (claimed) fillGross(next, next.frequency ?? "");
      else setFilled(false);
    },
  });

  const claimed = !!shown && !!reading && reading.outcome !== "unrecognised";
  const checks = fill && claimed && opts.leases ? leaseChecks(fill, frequency || null, opts.leases) : null;
  // A comparison of two nothings says nothing: only show it when either side has a figure.
  const worthShowing = checks?.some((c) => c.payslip !== "0.00" || c.lease !== "0.00") ?? false;
  const needsTick = claimed && sumDisagrees(reading);
  const annual = fill ? grossFrom(fill, frequency || null) : null;
  const unit = frequency ? PERIOD_UNIT[frequency] : "";

  const headline = (): string | null => {
    if (!fill || !claimed) return null;
    if (fill.gross === null) return "The gross pay could not be read: copy it from the payslip beside the form.";
    if (!frequency) {
      return fill.frequencyWord
        ? `Read the gross pay, but "${fill.frequencyWord}" is not a pay frequency this form knows. Choose it below to fill the gross pay a year.`
        : "Read the gross pay, but the pay frequency was not found. Choose it below to fill the gross pay a year.";
    }
    return `Read the gross pay for one ${unit}. The gross pay a year is filled in from it for you to check.`;
  };

  const panel: ReactNode = (
    <section aria-label="Read from a payslip" className="flex flex-col gap-2 rounded-md border p-3">
      <p className="text-sm font-medium">Read from a payslip</p>
      <p className="text-xs text-muted-foreground">
        Choose a payslip PDF. It is read on this server and the gross pay a year is filled in below for you to check,
        with the PDF beside the form. Nothing is sent anywhere or stored until you save; a payslip that was read is then
        kept in the Library, linked to this Salary. A payslip is one pay period: it is never saved as a Tax record.
      </p>
      <div>
        <Button type="button" variant="outline" disabled={read.isPending} onClick={() => input.current?.click()}>
          <FileUp size={16} aria-hidden />
          {read.isPending ? "Reading…" : shown ? "Read a different PDF" : "Choose the payslip PDF"}
        </Button>
        <input
          ref={input}
          type="file"
          className="hidden"
          aria-label="Choose the payslip PDF"
          accept=".pdf,application/pdf"
          onChange={(e) => {
            const chosen = e.target.files?.[0];
            e.target.value = ""; // so choosing the same file again still fires
            if (chosen) read.mutate(chosen);
          }}
        />
      </div>
      <FieldMessage error={read.error} field="file" />
      <GeneralError error={read.error} />
      {reading?.outcome === "unrecognised" && (
        <p role="status" className="text-sm">
          No Document profile reads this PDF, so the form is as it was. The PDF is beside the form: copy the gross pay
          from it.
        </p>
      )}
      {claimed && fill && (
        <div role="status" data-testid="reading-summary" className="flex flex-col gap-2 text-sm">
          <p className="font-medium">{headline()}</p>
          <label className="flex flex-col gap-1">
            Pay frequency
            <select
              className={inputClass}
              value={frequency}
              onChange={(e) => {
                const chosen = e.target.value as PayFrequency | "";
                setFrequency(chosen);
                fillGross(fill, chosen);
              }}
            >
              <option value="">Choose…</option>
              {(Object.keys(PERIODS_PER_YEAR) as PayFrequency[]).map((f) => (
                <option key={f} value={f}>
                  {FREQUENCY_LABEL[f]}
                </option>
              ))}
            </select>
          </label>
          {reading?.outcome === "needs_repair" && (
            <p className="text-warning">Some figures could not be read: copy them from the payslip beside the form.</p>
          )}
          {needsTick && (
            <p className="text-warning" data-testid="reading-warning">
              On the payslip, the gross pay is not the taxable pay plus the pre-tax packaging. The Salary&apos;s gross
              is before packaging, so check which figure this is.
            </p>
          )}
          {opts.leases === undefined ? (
            <p className="text-muted-foreground">
              The payslip&apos;s packaging and lease deduction are compared with the Lease once the Salary is saved:
              edit it again then.
            </p>
          ) : (
            checks &&
            worthShowing && (
              <div className="flex flex-col gap-1">
                <p className="font-medium">Checked against this Salary&apos;s Lease</p>
                <LeaseChecks checks={checks} />
                <p className="text-xs text-muted-foreground">
                  Only a check: the Lease is not changed. Edit it from the Salary&apos;s page if the payslip is right.
                </p>
              </div>
            )
          )}
          <FiguresDisclosure label="figures" name="read from the payslip">
            <ul aria-label="Figures read" className="flex flex-col gap-1">
              {fill.gross !== null && (
                <li className="flex justify-between gap-2">
                  <span>Gross pay (before packaging)</span>
                  <Money amount={fill.gross} />
                </li>
              )}
              {fill.packaging !== null && (
                <li className="flex justify-between gap-2">
                  <span>Pre-tax packaging</span>
                  <Money amount={fill.packaging} />
                </li>
              )}
              {fill.postTax !== null && (
                <li className="flex justify-between gap-2">
                  <span>Post-tax lease deduction</span>
                  <Money amount={fill.postTax} />
                </li>
              )}
            </ul>
            {(fill.ytdGross !== null || fill.ytdTax !== null) && (
              <>
                <p className="mt-2 text-xs text-muted-foreground">
                  Year to date, for information only. It is not saved, and a payslip never stands in for the yearly
                  income statement.
                </p>
                <ul aria-label="Year to date" className="flex flex-col gap-1">
                  {fill.ytdGross !== null && (
                    <li className="flex justify-between gap-2">
                      <span>Gross pay so far this year</span>
                      <Money amount={fill.ytdGross} />
                    </li>
                  )}
                  {fill.ytdTax !== null && (
                    <li className="flex justify-between gap-2">
                      <span>Tax withheld so far this year</span>
                      <Money amount={fill.ytdTax} />
                    </li>
                  )}
                </ul>
              </>
            )}
          </FiguresDisclosure>
        </div>
      )}
      {needsTick && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
          />
          <span>I have checked the gross pay against the payslip.</span>
        </label>
      )}
    </section>
  );

  return {
    panel,
    /** The PDF to file in the Library and link on save, once a profile has read it. */
    file,
    /** The PDF beside the form (ADR-0026 section 5), for every PDF chosen, even an unread one. */
    documentPane: preview ? (
      <DocumentFrame src={preview} title="The payslip PDF" page={page} jump={jump} />
    ) : null,
    jump,
    /** True while a payslip whose own sum disagrees is not yet ticked. */
    blocksSave: needsTick && !checked,
    /** The note under the gross pay a year while it is the figure filled from the payslip. */
    mark(): ReactNode {
      if (!filled || !fill || fill.gross === null || annual === null || !frequency) return null;
      return (
        <span className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">
            <Money amount={fill.gross} /> a {unit} x {PERIODS_PER_YEAR[frequency]} = <Money amount={annual} />
          </span>
          <Badge variant="info">Read from the PDF</Badge>
          <PageMark
            page={fill.grossPage}
            onShow={(p) => {
              setPage(p);
              setJump((n) => n + 1);
            }}
          />
        </span>
      );
    },
    /** The gross pay was typed over: it is no longer "read". */
    edited() {
      setFilled(false);
    },
  };
}
