import { useMutation } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { DocumentFrame } from "@/components/document-frame";
import { FiguresDisclosure } from "@/components/figures-disclosure";
import { FieldMessage, GeneralError } from "@/components/form-fields";
import { PageMark } from "@/components/page-mark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Money } from "@/components/ui/money";
import { fieldName, residualText } from "@/lib/document-profiles";
import { readDocument, SUPER_STATEMENT_TARGET, type Reading } from "@/lib/documents";
import {
  fillOf,
  headlineOf,
  leftToType,
  type CheckName,
  type SuperFill,
} from "@/lib/super-statement-fill";
import { AMOUNT_FIELDS, CHECK_LABELS, type AmountKey } from "@/lib/super-statements";
import { financialYearLabel } from "@/lib/tax";

const field = (key: string) => fieldName(SUPER_STATEMENT_TARGET, key);
const names = (list: CheckName[]) => list.map((n) => CHECK_LABELS[n].toLowerCase()).join(" and ");

/** One Investment option of the Reading, as it sits behind the summary. */
function OptionLine({ fill, index }: { fill: SuperFill; index: number }) {
  const o = fill.options[index];
  return (
    <li className="flex flex-wrap items-baseline gap-x-2">
      <span className="font-medium">{o.name || `Option ${index + 1}`}</span>
      <span className="text-muted-foreground">
        {o.units && `${o.units} units`}
        {o.units && o.unit_price && " x "}
        {o.unit_price && `$${o.unit_price}`}
      </span>
      {o.value && <Money amount={o.value} />}
      {o.published_return && (
        <span className="text-muted-foreground">published return {o.published_return}%</span>
      )}
      <span className="text-xs text-muted-foreground">page {fill.optionPages[index]}</span>
    </li>
  );
}

/**
 * The Reading summary (ADR-0034 section 10): a headline in plain words leads, then what failed and
 * what is left to type, and the exact figures one step behind it ("Show figures").
 */
export function ReadingSummary({
  fill,
  reading,
  periodOff,
}: {
  fill: SuperFill;
  reading: Reading;
  periodOff: boolean;
}) {
  const left = leftToType(fill);
  const read = AMOUNT_FIELDS.filter((f) => f.key in fill.amounts);
  const rowChecks = reading.checks.filter((c) => c.kind === "rows" && c.residual !== null);
  return (
    <div role="status" data-testid="reading-summary" className="flex flex-col gap-2 text-sm">
      <p className="font-medium">{headlineOf(fill)}</p>
      {fill.failed.length > 0 && (
        <p className="text-warning" data-testid="reading-warning">
          On the statement, the {names(fill.failed)} {fill.failed.length === 1 ? "does" : "do"} not
          add up. It is shown beside its figures below, and needs a tick before you save.
        </p>
      )}
      {fill.skipped.length > 0 && (
        <p className="text-muted-foreground">
          Could not check the {names(fill.skipped)} against the PDF: a figure it needs was not read.
        </p>
      )}
      {left.length > 0 && <p>Left to type: {left.join(", ")}.</p>}
      {fill.optionsNote && <p className="text-muted-foreground">{fill.optionsNote}</p>}
      {periodOff && fill.year !== null && (
        <p className="text-warning">
          This statement is for {financialYearLabel(fill.year)}, which the form cannot take (it may
          already have a statement, or the year is not over). The form keeps its own year.
        </p>
      )}
      <FiguresDisclosure label="figures" name="read from the PDF">
        <div className="flex flex-col gap-3">
          <ul aria-label="Figures read" className="flex flex-col gap-1">
            {fill.year !== null && (
              <li className="flex justify-between gap-2">
                <span>Year</span>
                <span>
                  {financialYearLabel(fill.year)}{" "}
                  <span className="text-xs text-muted-foreground">page {fill.yearPage}</span>
                </span>
              </li>
            )}
            {read.map((f) => (
              <li key={f.key} className="flex justify-between gap-2">
                <span>{field(f.key)}</span>
                <span>
                  <Money amount={fill.amounts[f.key as AmountKey] ?? ""} />{" "}
                  <span className="text-xs text-muted-foreground">
                    page {fill.pages[f.key as AmountKey]}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          {fill.options.length > 0 && (
            <ul aria-label="Investment options read" className="flex flex-col gap-1">
              {fill.options.map((_, i) => (
                <OptionLine key={i} fill={fill} index={i} />
              ))}
            </ul>
          )}
          {rowChecks.map((c) => (
            <p key={c.message} className="text-xs text-muted-foreground">
              Difference from closing: {residualText(c.residual ?? 0, c.unit)}, allowed{" "}
              {residualText(c.tolerance ?? 0, c.unit)}.
            </p>
          ))}
        </div>
      </FiguresDisclosure>
    </div>
  );
}

/**
 * "Read from the fund's PDF" on the Super statement form (ADR-0034 section 9): a pre-fill, not an
 * Import. The PDF is read on the server with nothing stored; what the Document profile found is
 * handed to `apply` for the owner to check, the PDF sits beside the form, and on save the form
 * files it in the Library and links it to the statement. The form's own checks and ticks are
 * unchanged: once filled, a figure that does not add up shows its check beside it, as when typed.
 */
export function useSuperStatementReader(opts: {
  /** The form's year, and the years it can take: a statement for another year is not filled in. */
  years: readonly number[];
  apply: (fill: SuperFill, previous: AmountKey[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [fill, setFill] = useState<SuperFill | null>(null);
  // The chosen PDF is always shown beside the form, even when nothing could be read from it; only
  // a PDF a profile claimed is filed on save.
  const [shown, setShown] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [filled, setFilled] = useState<AmountKey[]>([]);
  const [filledRows, setFilledRows] = useState<number[]>([]);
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

  const read = useMutation({
    mutationFn: (chosen: File) => readDocument(chosen, SUPER_STATEMENT_TARGET, null),
    onSuccess: (result, chosen) => {
      const next = fillOf(result);
      setReading(result);
      setFill(next);
      setChecked(false);
      setPage(null);
      setShown(chosen);
      const claimed = result.outcome !== "unrecognised";
      setFile(claimed ? chosen : null);
      if (claimed) {
        opts.apply(next, filled);
        setFilled(Object.keys(next.amounts) as AmountKey[]);
        if (next.options.length > 0) setFilledRows(next.options.map((_, i) => i));
      }
    },
  });

  const periodOff =
    !!fill && fill.year !== null && !!reading && reading.outcome !== "unrecognised"
      ? !opts.years.includes(fill.year)
      : false;
  const show = (p: number) => {
    setPage(p);
    setJump((n) => n + 1);
  };

  const panel: ReactNode = (
    <section
      aria-label="Read from the fund's PDF"
      className="flex flex-col gap-2 rounded-md border p-3"
    >
      <p className="text-sm font-medium">Read from the fund&apos;s PDF</p>
      <p className="text-xs text-muted-foreground">
        Choose the annual statement PDF from the fund. It is read on this server and filled in below
        for you to check, with the PDF beside the form. Nothing is sent anywhere or stored until you
        save; a PDF that was read is then kept in the Library, linked to the statement.
      </p>
      <div>
        <Button
          type="button"
          variant="outline"
          disabled={read.isPending}
          onClick={() => input.current?.click()}
        >
          <FileUp size={16} aria-hidden />
          {read.isPending ? "Reading…" : shown ? "Read a different PDF" : "Choose the PDF"}
        </Button>
        <input
          ref={input}
          type="file"
          className="hidden"
          aria-label="Choose the Super statement PDF"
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
          No Document profile reads this PDF, so the form is as it was. The PDF is beside the form:
          copy the figures from it.
        </p>
      )}
      {shown && reading && fill && reading.outcome !== "unrecognised" && (
        <ReadingSummary fill={fill} reading={reading} periodOff={periodOff} />
      )}
      {periodOff && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
          />
          <span>I have checked that this statement is for the year the form is saving.</span>
        </label>
      )}
    </section>
  );

  const note = (page: number | undefined): ReactNode => (
    <span className="flex flex-wrap items-center gap-2">
      <Badge variant="info">Read from the PDF</Badge>
      {page ? <PageMark page={page} onShow={show} /> : null}
    </span>
  );

  return {
    panel,
    /** The PDF to file in the Library and link on save, once a profile has read it. */
    file,
    /** The PDF beside the form (ADR-0026 section 5), for every PDF chosen, even an unread one. */
    documentPane: preview ? (
      <DocumentFrame src={preview} title="The Super statement PDF" page={page} jump={jump} />
    ) : null,
    jump,
    /** True while a statement for a year the form cannot take is not yet ticked. */
    blocksSave: periodOff && !checked,
    /** The note under a figure filled from the PDF; `null` for any other. */
    mark(key: AmountKey): ReactNode {
      return filled.includes(key) ? note(fill?.pages[key]) : null;
    },
    /** The note under an Investment option row filled from the PDF. */
    markOption(index: number): ReactNode {
      return filledRows.includes(index) ? note(fill?.optionPages[index]) : null;
    },
    /** A figure was typed over: it is no longer "read". */
    edited(key: AmountKey) {
      setFilled((was) => was.filter((k) => k !== key));
    },
    /** An option row was typed over: it is no longer "read". */
    optionEdited(index: number) {
      setFilledRows((was) => was.filter((i) => i !== index));
    },
    /** A row was added or removed: the rows no longer line up with the PDF's, so none is marked. */
    optionsChanged() {
      setFilledRows([]);
    },
  };
}
