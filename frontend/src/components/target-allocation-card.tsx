import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ComparisonChart } from "@/components/comparison-chart";
import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useDirtyFormProps } from "@/components/ui/dismiss-guard";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import { ppmToPercent, type ExposureDimension } from "@/lib/exposure";
import {
  fetchTargetAllocation,
  fetchTargetGap,
  gapHeadline,
  gapModel,
  judgeTarget,
  leftOutNote,
  setTargetAllocation,
  signedPoints,
  type Gap,
  type TargetAllocation,
} from "@/lib/target-allocation";

const ASSET_CLASS = "asset_class";

/** The entry form: one percent per asset class, and the running total as the owner types. */
function TargetForm({
  labels,
  current,
  onDone,
}: {
  labels: ExposureDimension["labels"];
  current: TargetAllocation;
  onDone: () => void;
}) {
  const dirty = useDirtyFormProps();
  const [texts, setTexts] = useState<Record<string, string>>(() =>
    Object.fromEntries(labels.map((l) => [l.key, current.weights.find((w) => w.label_key === l.key)?.percent ?? ""])),
  );
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () => setTargetAllocation(texts),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["target-allocation"] });
      void queryClient.invalidateQueries({ queryKey: ["target-gap"] });
      onDone();
    },
  });
  const total = judgeTarget(Object.values(texts));
  const note =
    total.state === "empty"
      ? "Leave every box blank to remove the target."
      : total.state === "invalid"
        ? "Enter percentages such as 12.5."
        : total.state === "exact"
          ? "Total 100%."
          : `Total ${ppmToPercent(total.totalPpm)}%: ${ppmToPercent(Math.abs(total.differencePpm))}% ${total.state === "short" ? "still to give" : "too much"}.`;
  return (
    <form
      {...dirty}
      aria-label="Target allocation"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="flex flex-col gap-2">
        {labels.map((l) => (
          <label key={l.key} className="grid grid-cols-[minmax(0,1fr)_7rem] items-center gap-2 text-sm">
            <span className="min-w-0 break-words">{l.name} (%)</span>
            <input
              className={`${inputClass} text-right`}
              inputMode="decimal"
              autoComplete="off"
              value={texts[l.key] ?? ""}
              onChange={(e) => setTexts({ ...texts, [l.key]: e.target.value })}
            />
            <span className="col-span-2 empty:hidden">
              <FieldMessage error={save.error} field={`weights.${l.key}`} />
            </span>
          </label>
        ))}
      </div>
      <p aria-live="polite" className={`text-sm ${total.state === "exact" ? "text-success" : "text-muted-foreground"}`}>
        {note}
      </p>
      <FieldMessage error={save.error} field="weights" />
      <GeneralError error={save.error} />
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="ghost">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" disabled={save.isPending}>
          Save target
        </Button>
      </DialogFooter>
    </form>
  );
}

function TargetDialog({
  open,
  onClose,
  labels,
  current,
}: {
  open: boolean;
  onClose: () => void;
  labels: ExposureDimension["labels"];
  current: TargetAllocation;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Target allocation</DialogTitle>
          <DialogDescription>
            How you would like the analysed value split by asset class. It must total exactly 100%. It applies to the whole
            Household.
          </DialogDescription>
        </DialogHeader>
        {open && <TargetForm labels={labels} current={current} onDone={onClose} />}
      </DialogContent>
    </Dialog>
  );
}

/** One row of the figures: actual, target and gap; a line with no target says so. */
function GapFigureRow({ r }: { r: Gap["rows"][number] }) {
  return (
    <TableRow data-kind={r.kind} className={r.kind === "label" ? undefined : "text-muted-foreground"}>
      <TableCell className="break-words">{r.name}</TableCell>
      <TableCell className="text-right">
        <div className="font-mono tabular-nums">{r.actual_percent === null ? "" : `${r.actual_percent}%`}</div>
        <Money amount={r.actual.amount} currency={r.actual.currency} className="text-xs text-muted-foreground" />
      </TableCell>
      <TableCell className="text-right">
        {r.target && r.target_percent !== null ? (
          <>
            <div className="font-mono tabular-nums">{r.target_percent}%</div>
            <Money amount={r.target.amount} currency={r.target.currency} className="text-xs text-muted-foreground" />
          </>
        ) : (
          <span className="text-xs">No target</span>
        )}
      </TableCell>
      <TableCell className="text-right">
        {r.gap && (
          <>
            <div className="font-mono tabular-nums">{signedPoints(r.gap_points)} pts</div>
            <Money amount={r.gap.amount} currency={r.gap.currency} className="text-xs" />
          </>
        )}
      </TableCell>
    </TableRow>
  );
}

/**
 * The exact figures: each asset class's actual and target, in points and money, over the compared
 * value; the Compared subtotal; then the lines with no target, and the analysed total.
 */
function GapFigures({ gap }: { gap: Gap }) {
  const key = (r: Gap["rows"][number]) => `${r.kind}-${r.key ?? ""}`;
  return (
    <Table aria-label="Asset mix against your target">
      <TableHeader>
        <TableRow>
          <TableHead>Asset class</TableHead>
          <TableHead className="text-right">Actual</TableHead>
          <TableHead className="text-right">Target</TableHead>
          <TableHead className="text-right">Gap</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {gap.rows
          .filter((r) => r.kind === "label")
          .map((r) => (
            <GapFigureRow key={key(r)} r={r} />
          ))}
        <TableRow className="font-medium">
          <TableCell>Compared (has an asset class)</TableCell>
          <TableCell className="text-right">
            <Money amount={gap.compared.amount} currency={gap.compared.currency} />
          </TableCell>
          <TableCell className="text-right">
            <Money amount={gap.compared.amount} currency={gap.compared.currency} />
          </TableCell>
          <TableCell />
        </TableRow>
        {gap.rows
          .filter((r) => r.kind !== "label")
          .map((r) => (
            <GapFigureRow key={key(r)} r={r} />
          ))}
        <TableRow className="font-medium">
          <TableCell>Analysed</TableCell>
          <TableCell className="text-right">
            <Money amount={gap.analysed.amount} currency={gap.analysed.currency} />
          </TableCell>
          <TableCell />
          <TableCell />
        </TableRow>
      </TableBody>
    </Table>
  );
}

/**
 * The actual asset-class mix against the Household's optional target (ADR-0030 section 9): a
 * headline and an actual-versus-target chart lead; the gap in points and AUD is behind Show figures.
 * With no target it says so and offers to set one, and shows nothing else.
 */
export function TargetAllocationCard({ asAt, vocab }: { asAt: string | undefined; vocab: ExposureDimension[] }) {
  const [editing, setEditing] = useState(false);
  const target = useQuery({ queryKey: ["target-allocation"], queryFn: fetchTargetAllocation });
  const gap = useQuery({ queryKey: ["target-gap", asAt ?? "latest"], queryFn: () => fetchTargetGap(asAt) });
  const labels = vocab.find((d) => d.key === ASSET_CLASS)?.labels ?? [];
  if (!target.data || !gap.data) {
    return (
      <p className="text-sm text-muted-foreground">
        {gap.error ? `Could not load the target: ${gap.error.message}` : "Loading the target"}
      </p>
    );
  }
  const dialog = <TargetDialog open={editing} onClose={() => setEditing(false)} labels={labels} current={target.data} />;
  if (!gap.data.target_set) {
    return (
      <ViewCard
        title="Asset mix against your target"
        headline="No target allocation is set. Set one to see how far each asset class is from where you want it."
      >
        <div>
          <Button onClick={() => setEditing(true)}>Set a target allocation</Button>
        </div>
        {dialog}
      </ViewCard>
    );
  }
  const view = gap.data;
  return (
    <ViewCard
      title="Asset mix against your target"
      headline={gapHeadline(view)}
      toolbar={
        <Button variant="outline" onClick={() => setEditing(true)}>
          Change target
        </Button>
      }
      figures={<GapFigures gap={view} />}
    >
      {view.rows.length > 0 && <ComparisonChart model={gapModel(view)} headline={gapHeadline(view)} testId="gap-chart" />}
      {leftOutNote(view) && <p className="text-sm text-muted-foreground">{leftOutNote(view)}</p>}
      {dialog}
    </ViewCard>
  );
}
