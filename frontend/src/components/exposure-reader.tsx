import { useMutation } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { DocumentFrame } from "@/components/document-frame";
import { FiguresDisclosure } from "@/components/figures-disclosure";
import { FieldMessage, GeneralError } from "@/components/form-fields";
import { PageMark } from "@/components/page-mark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { residualText } from "@/lib/document-profiles";
import { EXPOSURE_TARGET, readDocument, type Reading } from "@/lib/documents";
import { type ExposureDimension } from "@/lib/exposure";
import {
  exposureFillOf,
  headlineOf,
  leftToType,
  offTotals,
  type ExposureFill,
} from "@/lib/exposure-fill";

const nameOf = (vocab: ExposureDimension[], dimension: string) =>
  vocab.find((d) => d.key === dimension)?.name ?? dimension;
const labelOf = (vocab: ExposureDimension[], dimension: string, label: string) =>
  vocab.find((d) => d.key === dimension)?.labels.find((l) => l.key === label)?.name ?? label;

/**
 * The Reading summary (ADR-0034 section 10): a headline in plain words leads, then what failed and
 * what is left to type, and the exact weights one step behind it ("Show figures"). The form's own
 * total bars show how each Dimension's total will be judged; this says what the factsheet printed.
 */
export function ExposureReadingSummary({
  fill,
  vocab,
}: {
  fill: ExposureFill;
  vocab: ExposureDimension[];
}) {
  const left = leftToType(fill, vocab);
  const off = offTotals(fill);
  return (
    <div role="status" data-testid="reading-summary" className="flex flex-col gap-2 text-sm">
      <p className="font-medium">{headlineOf(fill, vocab)}</p>
      {off.map((t) => (
        <p key={t.dimension} className="text-warning" data-testid="reading-warning">
          On the factsheet, the {nameOf(vocab, t.dimension).toLowerCase()} weights are{" "}
          {residualText(Math.abs(t.residual ?? 0), "ppm")} {(t.residual ?? 0) < 0 ? "short of" : "over"} 100%, more
          than the {residualText(t.tolerance ?? 0, "ppm")} allowed. They are filled as printed, but the form
          will not save that Dimension until you type the missing rows or clear it.
        </p>
      ))}
      {left.length > 0 && (
        <div>
          <p>Left to type:</p>
          <ul aria-label="Left to type" className="list-disc pl-5">
            {left.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      <FiguresDisclosure label="figures" name="read from the factsheet">
        <div className="flex flex-col gap-3">
          {fill.asAt !== null && (
            <p>
              As at {fill.asAt} <span className="text-xs text-muted-foreground">page {fill.asAtPage}</span>
            </p>
          )}
          {fill.read.map((key) => (
            <ul key={key} aria-label={`${nameOf(vocab, key)} read`} className="flex flex-col gap-1">
              {fill.weights
                .filter((w) => w.dimension === key)
                .map((w) => (
                  <li key={w.label} className="flex justify-between gap-2">
                    <span>
                      {nameOf(vocab, key)}: {labelOf(vocab, key, w.label)}
                      {w.rows > 1 && <span className="text-xs text-muted-foreground"> ({w.rows} rows added)</span>}
                    </span>
                    <span>
                      {w.percent}% <span className="text-xs text-muted-foreground">page {w.page}</span>
                    </span>
                  </li>
                ))}
            </ul>
          ))}
          {fill.totals
            .filter((t) => t.residual !== null && t.residual !== 0)
            .map((t) => (
              <p key={t.dimension} className="text-xs text-muted-foreground">
                {nameOf(vocab, t.dimension)}, as printed: difference from 100% {residualText(t.residual ?? 0, "ppm")},
                allowed {residualText(t.tolerance ?? 0, "ppm")}.
              </p>
            ))}
        </div>
      </FiguresDisclosure>
    </div>
  );
}

/**
 * "Read from the fund's factsheet" on an Instrument's Exposure profile form (ADR-0034 section 7): a
 * pre-fill. The PDF is read on the server with nothing stored; what the Document profile found is
 * handed to `apply` for the owner to check, the PDF sits beside the form, and on save the form files
 * it in the Library and links it to the saved profile. A row the profile does not map, and a
 * Dimension the factsheet does not give, are named and left blank.
 */
export function useExposureReader(opts: {
  vocab: ExposureDimension[];
  apply: (fill: ExposureFill, previous: string[], note: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [fill, setFill] = useState<ExposureFill | null>(null);
  // The chosen PDF is always shown beside the form, even when nothing could be read from it; only
  // a PDF a profile claimed is filed on save.
  const [shown, setShown] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [filled, setFilled] = useState<string[]>([]);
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
    mutationFn: (chosen: File) => readDocument(chosen, EXPOSURE_TARGET, null),
    onSuccess: (result, chosen) => {
      const next = exposureFillOf(result, opts.vocab);
      setReading(result);
      setFill(next);
      setPage(null);
      setShown(chosen);
      const claimed = result.outcome !== "unrecognised";
      setFile(claimed ? chosen : null);
      if (claimed) {
        // The note says where the weights came from: the profile and the kind of document, no
        // file name and no figure.
        const note = `Read from a fund factsheet by the Document profile ${result.profile_key} (version ${result.profile_version}).`;
        opts.apply(next, filled, note);
        setFilled(next.weights.map((w) => `${w.dimension}.${w.label}`));
      }
    },
  });
  const show = (p: number) => {
    setPage(p);
    setJump((n) => n + 1);
  };

  const panel: ReactNode = (
    <section aria-label="Read from the fund's factsheet" className="flex flex-col gap-2 rounded-md border p-3">
      <p className="text-sm font-medium">Read from the fund&apos;s factsheet</p>
      <p className="text-xs text-muted-foreground">
        Choose the factsheet PDF. It is read on this server and the weights are filled in below for you to check, with
        the PDF beside the form. Nothing is sent anywhere or stored until you save; a PDF that was read is then kept
        in the Library, linked to the profile.
      </p>
      <div>
        <Button type="button" variant="outline" disabled={read.isPending} onClick={() => input.current?.click()}>
          <FileUp size={16} aria-hidden />
          {read.isPending ? "Reading…" : shown ? "Read a different PDF" : "Choose the factsheet"}
        </Button>
        <input
          ref={input}
          type="file"
          className="hidden"
          aria-label="Choose the factsheet PDF"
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
          No Document profile reads this PDF, so the form is as it was. The PDF is beside the form: copy the weights
          from it.
        </p>
      )}
      {shown && fill && reading && reading.outcome !== "unrecognised" && (
        <ExposureReadingSummary fill={fill} vocab={opts.vocab} />
      )}
    </section>
  );

  return {
    panel,
    /** The PDF to file in the Library and link on save, once a profile has read it. */
    file,
    /** The PDF beside the form (ADR-0026 section 5), for every PDF chosen, even an unread one. */
    documentPane: preview ? <DocumentFrame src={preview} title="The factsheet PDF" page={page} jump={jump} /> : null,
    jump,
    /** Dimensions the factsheet gave weights for: opened on the form so they can be checked. */
    readDimensions: fill?.read ?? [],
    /** The note under a weight filled from the PDF; `null` for any other. */
    mark(dimension: string, label: string): ReactNode {
      if (!filled.includes(`${dimension}.${label}`)) return null;
      const w = fill?.weights.find((x) => x.dimension === dimension && x.label === label);
      return (
        <span className="flex flex-wrap items-center gap-2">
          <Badge variant="info">Read from the PDF</Badge>
          {w?.page ? <PageMark page={w.page} onShow={show} /> : null}
        </span>
      );
    },
    /** A weight was typed over: it is no longer "read". */
    edited(dimension: string, label: string) {
      setFilled((was) => was.filter((k) => k !== `${dimension}.${label}`));
    },
  };
}
