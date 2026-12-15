import { useMutation } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
import { Button } from "@/components/ui/button";
import { useDirtyFormProps } from "@/components/ui/dismiss-guard";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import {
  createLease,
  FREQUENCIES,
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
}: {
  label: string;
  hint: string;
  value: string;
  onChange: (value: string) => void;
  field: string;
  error: unknown;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <input className={inputClass} inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} />
      <span className="text-xs text-muted-foreground">{hint}</span>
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
    onSuccess: onSaved,
  });
  const dirtyProps = useDirtyFormProps();

  return (
    <form
      {...dirtyProps}
      aria-label={initial ? `Edit ${initial.name}` : kind === "quote" ? "New lease quote" : "New lease"}
      className="flex flex-col gap-4 overflow-y-auto pb-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        Name
        <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        <FieldMessage error={save.error} field="name" />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Pay period
        <select className={inputClass} value={frequency} onChange={(e) => setFrequency(e.target.value)}>
          {FREQUENCIES.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
        <span className="text-xs text-muted-foreground">How often the lease comes out of pay.</span>
        <FieldMessage error={save.error} field="frequency" />
      </label>
      <AmountField
        label={`Lease payment a ${noun} ($)`}
        hint="The whole payment: the pre-tax and post-tax portions together."
        value={payment}
        onChange={setPayment}
        field="payment"
        error={save.error}
      />
      <AmountField
        label={`Pre-tax portion a ${noun} ($)`}
        hint="Comes out of gross pay before tax."
        value={preTax}
        onChange={setPreTax}
        field="pre_tax_portion"
        error={save.error}
      />
      <AmountField
        label={`Post-tax portion a ${noun} ($)`}
        hint="Comes out of net pay."
        value={postTax}
        onChange={setPostTax}
        field="post_tax_portion"
        error={save.error}
      />
      <AmountField
        label={`Running costs a ${noun} ($, optional)`}
        hint="Already included in the payment: shown, never added again."
        value={running}
        onChange={setRunning}
        field="running_costs"
        error={save.error}
      />
      <AmountField
        label="Residual ($)"
        hint="Due on the end date. Not part of the payments."
        value={residual}
        onChange={setResidual}
        field="residual"
        error={save.error}
      />
      <AmountField
        label="Taxable value a year ($, optional)"
        hint="From your employer's or the lessor's figures. Not used in any calculation yet."
        value={taxable}
        onChange={setTaxable}
        field="taxable_value"
        error={save.error}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">
          Starts
          <input className={inputClass} type="date" value={startOn} onChange={(e) => setStartOn(e.target.value)} />
          <FieldMessage error={save.error} field="start_on" />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Ends
          <input className={inputClass} type="date" value={endOn} onChange={(e) => setEndOn(e.target.value)} />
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
      <div className="flex justify-end gap-2">
        <SheetClose asChild>
          <Button variant="ghost">Cancel</Button>
        </SheetClose>
        <Button type="submit" disabled={save.isPending}>
          {initial ? "Save" : kind === "quote" ? "Create quote" : "Create lease"}
        </Button>
      </div>
    </form>
  );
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
      <SheetContent className="sm:max-w-md">
        <SheetTitle className="text-lg font-semibold">{lease ? `Edit ${lease.name}` : isQuote ? "New lease quote" : "New novated lease"}</SheetTitle>
        <SheetDescription className="text-sm text-muted-foreground">
          {lease
            ? `Changes apply to this ${isQuote ? "quote" : "lease"} only. The Audit trail keeps what it said before.`
            : isQuote
              ? "State the quote as the lessor or your employer gave it. It is not part of any of your figures."
              : "State the lease as it appears on your payslip or the lessor's statement. Nothing here changes your tax or take-home yet."}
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
