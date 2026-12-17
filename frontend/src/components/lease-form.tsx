import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
import { useLeaseReader } from "@/components/lease-reader";
import { PrefillLayout } from "@/components/prefill-layout";
import { Button } from "@/components/ui/button";
import { useDirtyFormProps } from "@/components/ui/dismiss-guard";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { addAndLink } from "@/lib/library";
import type { LeaseFieldKey } from "@/lib/lease-fill";
import {
  createLease,
  FREQUENCIES,
  LEASE_KIND,
  periodNoun,
  updateLease,
  type Lease,
  type LeaseInput,
  type LeaseKind,
} from "@/lib/leases";

function AmountField({
  label,
  hint,
  value,
  onChange,
  field,
  error,
  note,
}: {
  label: string;
  hint: string;
  value: string;
  onChange: (value: string) => void;
  field: string;
  error: unknown;
  /** What says the figure was read from the PDF, under the input. */
  note?: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <input className={inputClass} inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} />
      <span className="text-xs text-muted-foreground">{hint}</span>
      {note}
      <FieldMessage error={error} field={field} />
    </label>
  );
}

function LeaseForm({
  initial,
  streamId,
  kind,
  onSaved,
}: {
  initial?: Lease;
  streamId: number;
  kind: LeaseKind;
  onSaved: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [frequency, setFrequency] = useState(initial?.frequency ?? "fortnightly");
  const [payment, setPayment] = useState(initial?.payment ?? "");
  const [preTax, setPreTax] = useState(initial?.pre_tax_portion ?? "");
  const [postTax, setPostTax] = useState(initial?.post_tax_portion ?? "");
  const [running, setRunning] = useState(initial?.running_costs ?? "");
  const [residual, setResidual] = useState(initial?.residual ?? "");
  const [taxable, setTaxable] = useState(initial?.taxable_value ?? "");
  const [startOn, setStartOn] = useState(initial?.start_on ?? "");
  const [endOn, setEndOn] = useState(initial?.end_on ?? "");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const noun = periodNoun(frequency);
  const queryClient = useQueryClient();

  // Reading a PDF fills the figures for the owner to check (ADR-0024): a pre-fill, never a save. A
  // figure the PDF did not give is left as it was, unless an earlier reading had filled it.
  const setters: Record<LeaseFieldKey, (v: string) => void> = {
    frequency: setFrequency,
    payment: setPayment,
    pre_tax_portion: setPreTax,
    post_tax_portion: setPostTax,
    running_costs: setRunning,
    residual: setResidual,
    taxable_value: setTaxable,
    start_on: setStartOn,
    end_on: setEndOn,
  };
  const reader = useLeaseReader({
    noun: kind === "quote" ? "quote" : "lease",
    apply: (fill, previous) => {
      for (const k of previous) if (!(k in fill.values)) setters[k]("");
      for (const [k, v] of Object.entries(fill.values)) setters[k as LeaseFieldKey](v);
      // A pay period word the form does not know is never guessed: it is left for the owner to choose.
      if (!("frequency" in fill.values) && fill.frequencyWord !== null) setFrequency("");
    },
  });
  const typed = (key: LeaseFieldKey, set: (v: string) => void) => (v: string) => {
    set(v);
    reader.edited(key);
  };

  // The Lease or quote saved, when its PDF is still to be filed in the Library and linked (or that failed).
  const [savedId, setSavedId] = useState<number | null>(null);
  const attach = useMutation({
    mutationFn: (id: number) => addAndLink(reader.file as File, LEASE_KIND, id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["library-links"] });
      void queryClient.invalidateQueries({ queryKey: ["library-documents"] });
      onSaved();
    },
  });
  const save = useMutation({
    mutationFn: () => {
      const input: LeaseInput = {
        name,
        income_stream_id: streamId,
        frequency,
        payment: payment.trim(),
        pre_tax_portion: preTax.trim(),
        post_tax_portion: postTax.trim(),
        running_costs: running.trim() === "" ? null : running.trim(),
        residual: residual.trim(),
        taxable_value: taxable.trim() === "" ? null : taxable.trim(),
        start_on: startOn || null,
        end_on: endOn || null,
        notes: notes.trim() === "" ? null : notes.trim(),
      };
      return initial ? updateLease(initial.id, input, kind) : createLease(input, kind);
    },
    onSuccess: (saved) => {
      if (reader.file) {
        setSavedId(saved.id);
        attach.mutate(saved.id);
      } else {
        onSaved();
      }
    },
  });
  const dirtyProps = useDirtyFormProps();

  const form = (
    <form
      {...dirtyProps}
      aria-label={initial ? `Edit ${initial.name}` : kind === "quote" ? "New lease quote" : "New lease"}
      className="flex flex-col gap-4 pb-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {reader.panel}
      <label className="flex flex-col gap-1 text-sm">
        Name
        <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        <FieldMessage error={save.error} field="name" />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Pay period
        <select
          className={inputClass}
          value={frequency}
          onChange={(e) => typed("frequency", setFrequency)(e.target.value)}
        >
          {frequency === "" && (
            <option value="" disabled>
              Choose a pay period
            </option>
          )}
          {FREQUENCIES.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
        <span className="text-xs text-muted-foreground">How often the lease comes out of pay.</span>
        {reader.mark("frequency")}
        <FieldMessage error={save.error} field="frequency" />
      </label>
      <AmountField
        label={`Lease payment a ${noun} ($)`}
        hint="The whole payment: the pre-tax and post-tax portions together."
        value={payment}
        onChange={typed("payment", setPayment)}
        field="payment"
        error={save.error}
        note={reader.mark("payment")}
      />
      <AmountField
        label={`Pre-tax portion a ${noun} ($)`}
        hint="Comes out of gross pay before tax."
        value={preTax}
        onChange={typed("pre_tax_portion", setPreTax)}
        field="pre_tax_portion"
        error={save.error}
        note={reader.mark("pre_tax_portion")}
      />
      <AmountField
        label={`Post-tax portion a ${noun} ($)`}
        hint="Comes out of net pay."
        value={postTax}
        onChange={typed("post_tax_portion", setPostTax)}
        field="post_tax_portion"
        error={save.error}
        note={reader.mark("post_tax_portion")}
      />
      <AmountField
        label={`Running costs a ${noun} ($, optional)`}
        hint="Already included in the payment: shown, never added again."
        value={running}
        onChange={typed("running_costs", setRunning)}
        field="running_costs"
        error={save.error}
        note={reader.mark("running_costs")}
      />
      <AmountField
        label="Residual ($)"
        hint="Due on the end date. Not part of the payments."
        value={residual}
        onChange={typed("residual", setResidual)}
        field="residual"
        error={save.error}
        note={reader.mark("residual")}
      />
      <AmountField
        label="Taxable value a year ($, optional)"
        hint="From your employer's or the lessor's figures. Not used in any calculation yet."
        value={taxable}
        onChange={typed("taxable_value", setTaxable)}
        field="taxable_value"
        error={save.error}
        note={reader.mark("taxable_value")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">
          Starts
          <input
            className={inputClass}
            type="date"
            value={startOn}
            onChange={(e) => typed("start_on", setStartOn)(e.target.value)}
          />
          {reader.mark("start_on")}
          <FieldMessage error={save.error} field="start_on" />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Ends
          <input
            className={inputClass}
            type="date"
            value={endOn}
            onChange={(e) => typed("end_on", setEndOn)(e.target.value)}
          />
          {reader.mark("end_on")}
          <FieldMessage error={save.error} field="end_on" />
        </label>
      </div>
      <label className="flex flex-col gap-1 text-sm">
        Notes
        <textarea className={`${inputClass} py-2`} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        <FieldMessage error={save.error} field="notes" />
      </label>
      <FieldMessage error={save.error} field="income_stream_id" />
      <GeneralError error={save.error} />
      {savedId !== null && attach.isError ? (
        <div role="alert" className="flex flex-col gap-2 rounded-md border border-warning bg-warning/10 p-3 text-sm">
          <p>
            The {kind === "quote" ? "quote" : "lease"} was saved, but the PDF could not be kept as a document:{" "}
            {attach.error.message} You can try again, or close and add it from the Library.
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onSaved}>
              Close
            </Button>
            <Button type="button" disabled={attach.isPending} onClick={() => attach.mutate(savedId)}>
              Try again
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex justify-end gap-2">
          <SheetClose asChild>
            <Button variant="ghost">Cancel</Button>
          </SheetClose>
          <Button type="submit" disabled={save.isPending || attach.isPending}>
            {initial ? "Save" : kind === "quote" ? "Create quote" : "Create lease"}
          </Button>
        </div>
      )}
    </form>
  );
  // With a PDF chosen it sits beside the form (tabs on a phone): ADR-0026 section 5.
  return <PrefillLayout form={form} document={reader.documentPane} jump={reader.jump} />;
}

/**
 * Create (no `lease`) or edit a novated lease (or, with `kind="quote"`, a Lease quote) packaged from the Salary `streamId`, in a Sheet opened
 * from `trigger`. A split that disagrees with the payment is saved and warned about on the card, never
 * refused here.
 */
export function LeaseSheet({
  lease,
  streamId,
  trigger,
  onSaved,
  kind = "lease",
}: {
  lease?: Lease;
  streamId: number;
  trigger: ReactNode;
  onSaved: () => void;
  kind?: LeaseKind;
}) {
  const [open, setOpen] = useState(false);
  const isQuote = kind === "quote";
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>{trigger}</SheetTrigger>
      <SheetContent expandable className="sm:max-w-md">
        <SheetTitle className="text-lg font-semibold">{lease ? `Edit ${lease.name}` : isQuote ? "New lease quote" : "New novated lease"}</SheetTitle>
        <SheetDescription className="text-sm text-muted-foreground">
          {lease
            ? `Changes apply to this ${isQuote ? "quote" : "lease"} only. The Audit trail keeps what it said before.`
            : isQuote
              ? "State the quote as the lessor or your employer gave it, or choose its PDF to fill it in for you to check. It is not part of any of your figures."
              : "State the lease as it appears on your payslip or the lessor's statement, or choose its PDF to fill it in for you to check. Nothing here changes your tax or take-home yet."}
        </SheetDescription>
        <LeaseForm
          initial={lease}
          streamId={streamId}
          kind={kind}
          onSaved={() => {
            setOpen(false);
            onSaved();
          }}
        />
      </SheetContent>
    </Sheet>
  );
}
