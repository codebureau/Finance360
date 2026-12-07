import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
import { ShareChart } from "@/components/share-chart";
import { Badge } from "@/components/ui/badge";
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
import type { ExposureDimension, Rollup } from "@/lib/exposure";
import { concentrationHeadline, concentrationRows, setConcentrationThreshold } from "@/lib/target-allocation";

function ThresholdForm({ current, isDefault, onDone }: { current: string; isDefault: boolean; onDone: () => void }) {
  const dirty = useDirtyFormProps();
  const [text, setText] = useState(isDefault ? "" : current);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () => setConcentrationThreshold(text),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["look-through-rollup"] });
      onDone();
    },
  });
  return (
    <form
      {...dirty}
      aria-label="Concentration line"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        Highlight above (% of the analysed value)
        <input
          className={`${inputClass} text-right`}
          inputMode="decimal"
          autoComplete="off"
          placeholder={isDefault ? current : undefined}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <FieldMessage error={save.error} field="percent" />
      </label>
      <p className="text-sm text-muted-foreground">Leave it blank to use the default.</p>
      <GeneralError error={save.error} />
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="ghost">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
      </DialogFooter>
    </form>
  );
}

/**
 * The Household's largest exposures in the chosen Dimension (ADR-0030 section 9): a headline and
 * ranked bars in each label's own colour lead, the ones above the concentration line are called out
 * beside the chart, and the exact figures are behind Show figures.
 */
export function ConcentrationCard({ rollup, vocab }: { rollup: Rollup; vocab: ExposureDimension[] }) {
  const [editing, setEditing] = useState(false);
  const c = rollup.concentration;
  const above = c.top.filter((x) => x.above);
  const name = rollup.dimension_name.toLowerCase();
  const headline = concentrationHeadline(c, rollup.dimension_name);
  const dialog = (
    <Dialog open={editing} onOpenChange={setEditing}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Concentration line</DialogTitle>
          <DialogDescription>
            An exposure above this share of the analysed value is highlighted, in every Dimension.
          </DialogDescription>
        </DialogHeader>
        {editing && (
          <ThresholdForm current={c.threshold_percent} isDefault={c.threshold_is_default} onDone={() => setEditing(false)} />
        )}
      </DialogContent>
    </Dialog>
  );
  const toolbar = (
    <Button variant="outline" onClick={() => setEditing(true)}>
      Change the line ({c.threshold_percent}%{c.threshold_is_default ? ", default" : ""})
    </Button>
  );
  if (c.top.length === 0) {
    return (
      <section aria-label={`Top exposures by ${name}`} className="rounded-lg border border-border p-4 text-sm text-muted-foreground">
        {headline}
      </section>
    );
  }
  return (
    <>
      <ShareChart
        viewKey="exposure.top"
        title={`Top exposures by ${name}`}
        headline={headline}
        rows={concentrationRows(c, rollup.dimension_key, vocab)}
        offered={["bars"]}
        toolbar={toolbar}
        chartLabel={`The largest ${name} exposures, as a share of the analysed value.`}
        after={
          above.length > 0 ? (
            <ul aria-label="Above the concentration line" className="flex flex-wrap gap-2">
              {above.map((x) => (
                <li key={x.key}>
                  <Badge variant="flagged">
                    {x.name} {x.percent}% is above {c.threshold_percent}%
                  </Badge>
                </li>
              ))}
            </ul>
          ) : undefined
        }
        figures={
          <Table aria-label={`Top exposures by ${name}`}>
            <TableHeader>
              <TableRow>
                <TableHead>{rollup.dimension_name}</TableHead>
                <TableHead className="text-right">Share</TableHead>
                <TableHead className="text-right">Value</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {c.top.map((x) => (
                <TableRow key={x.key} data-above={x.above || undefined}>
                  <TableCell className="break-words">
                    {x.name}
                    {x.above && (
                      <Badge variant="flagged" className="ml-2">
                        Above {c.threshold_percent}%
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{x.percent}%</TableCell>
                  <TableCell className="text-right">
                    <Money amount={x.amount.amount} currency={x.amount.currency} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        }
      />
      {dialog}
    </>
  );
}
