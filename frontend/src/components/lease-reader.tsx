import { useMutation } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { DocumentFrame } from "@/components/document-frame";
import { FieldMessage, GeneralError } from "@/components/form-fields";
import { PageMark } from "@/components/page-mark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { readDocument, type Reading } from "@/lib/documents";
import { headlineOf, LEASE_TARGET, leaseFillOf, type LeaseFieldKey, type LeaseFill } from "@/lib/lease-fill";

/**
 * "Read from a document" on the lease form and the Lease quote form (ADR-0024, ADR-0037): a
 * pre-fill, as the Super statement form's reader is. The PDF is read on the server with the active
 * Document profiles for the `projection.lease` Fill target and nothing is stored; what was found is
 * handed to `apply` for the owner to check and edit, with a page mark on each figure and the PDF
 * beside the form. Nothing is saved until the form is: then the form files the PDF in the Library
 * and links it to the saved record (`file`).
 */
export function useLeaseReader(opts: {
  apply: (fill: LeaseFill, previous: LeaseFieldKey[]) => void;
  /** What the document is, in the panel's words: "lease" or "quote". */
  noun: "lease" | "quote";
}) {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [fill, setFill] = useState<LeaseFill | null>(null);
  // The chosen PDF is always shown beside the form, even when nothing could be read from it; only a
  // PDF a profile claimed is filed on save.
  const [shown, setShown] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [filled, setFilled] = useState<LeaseFieldKey[]>([]);
  // The printed pay period the form does not know, until the owner chooses one.
  const [unknownWord, setUnknownWord] = useState<string | null>(null);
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
    mutationFn: (chosen: File) => readDocument(chosen, LEASE_TARGET, null),
    onSuccess: (result, chosen) => {
      const next = leaseFillOf(result);
      setReading(result);
      setFill(next);
      setPage(null);
      setShown(chosen);
      const claimed = result.outcome !== "unrecognised";
      setFile(claimed ? chosen : null);
      if (claimed) {
        opts.apply(next, filled);
        setFilled(Object.keys(next.values) as LeaseFieldKey[]);
        setUnknownWord(next.frequencyWord !== null && !("frequency" in next.values) ? next.frequencyWord : null);
      }
    },
  });
  const show = (p: number) => {
    setPage(p);
    setJump((n) => n + 1);
  };

  const panel: ReactNode = (
    <section aria-label="Read from a document" className="flex flex-col gap-2 rounded-md border p-3">
      <p className="text-sm font-medium">Read from a document</p>
      <p className="text-xs text-muted-foreground">
        Choose the lessor&apos;s {opts.noun === "quote" ? "quote" : "schedule"} PDF. It is read on this server and filled
        in below for you to check, with the PDF beside the form. Nothing is sent anywhere or stored until you save; a PDF
        that was read is then kept in the Library, linked to the {opts.noun}.
      </p>
      <div>
        <Button type="button" variant="outline" disabled={read.isPending} onClick={() => input.current?.click()}>
          <FileUp size={16} aria-hidden />
          {read.isPending ? "Reading…" : shown ? "Read a different PDF" : "Choose the PDF"}
        </Button>
        <input
          ref={input}
          type="file"
          className="hidden"
          aria-label="Choose the lease or quote PDF"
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
          No Document profile reads this PDF, so the form is as it was. The PDF is beside the form: copy the figures from
          it. A profile for this lessor&apos;s layout can be added under Settings, Document profiles.
        </p>
      )}
      {shown && reading && fill && reading.outcome !== "unrecognised" && (
        <p role="status" data-testid="reading-summary" className="text-sm">
          {headlineOf(fill)}
        </p>
      )}
    </section>
  );

  const badge = (key: LeaseFieldKey): ReactNode => (
    <span className="flex flex-wrap items-center gap-2">
      <Badge variant="info">Read from the PDF</Badge>
      <PageMark page={fill?.pages[key] ?? 0} onShow={show} />
    </span>
  );

  return {
    panel,
    /** The PDF to file in the Library and link on save, once a profile has read it. */
    file,
    /** The PDF beside the form (ADR-0026 section 5), for every PDF chosen, even an unread one. */
    documentPane: preview ? (
      <DocumentFrame src={preview} title="The lease or quote PDF" page={page} jump={jump} />
    ) : null,
    jump,
    /** The note under a figure filled from the PDF; `null` for any other. */
    mark(key: LeaseFieldKey): ReactNode {
      if (key === "frequency" && unknownWord !== null) {
        // A pay period the form does not know is never guessed: the owner picks it.
        return (
          <span role="status" className="text-xs text-warning">
            The PDF says &ldquo;{unknownWord}&rdquo;, which is not weekly, fortnightly or monthly. Choose the pay period
            yourself.
          </span>
        );
      }
      return filled.includes(key) ? badge(key) : null;
    },
    /** A figure was typed over: it is no longer "read". */
    edited(key: LeaseFieldKey) {
      setFilled((was) => was.filter((k) => k !== key));
      if (key === "frequency") setUnknownWord(null);
    },
  };
}
