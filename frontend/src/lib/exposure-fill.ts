import { columnName, NOT_FOUND_TEXT } from "@/lib/document-profiles";
import type { Reading } from "@/lib/documents";
import { percentToPpm, ppmToPercent, type ExposureDimension } from "@/lib/exposure";

/** One Exposure label of a Dimension as the factsheet fills it. */
export type FilledWeight = {
  dimension: string;
  label: string;
  /** The weight as a percent string, the exact sum of the rows that map to this label. */
  percent: string;
  /** The page of the first row read into it. */
  page: number;
  /** How many factsheet rows were added into it (several wordings may map to one label). */
  rows: number;
};

/** A factsheet row the profile does not map to an Exposure label: shown, never filled. */
export type UnmappedRow = { dimension: string; text: string; weight: string | null; page: number };

/** A row that could not be filled for a reason other than having no mapping. */
export type SkippedRow = { dimension: string; row: number; column: string; reason: string };

/** What the factsheet printed for one Dimension's total, against the target's own check. */
export type PrintedTotal = {
  dimension: string;
  status: "agree" | "disagree" | "skipped";
  /** Signed ppm, printed minus 100%; `null` when the check was skipped. */
  residual: number | null;
  tolerance: number | null;
  message: string;
};

export type ExposureFill = {
  /** The printed as-at date (ISO), or `null` when it was not read: never today. */
  asAt: string | null;
  asAtPage: number;
  weights: FilledWeight[];
  unmapped: UnmappedRow[];
  skipped: SkippedRow[];
  /** Dimensions the factsheet gave a table for, and those it did not (blank on the form). */
  read: string[];
  notRead: { key: string; why: string }[];
  totals: PrintedTotal[];
};

/**
 * What a Reading fills into an Instrument's Exposure profile form: pure, no I/O. A row whose
 * wording the profile does not map is listed and left unfilled, never guessed, never folded into
 * `other`; a Dimension the factsheet has no table for stays blank (ADR-0034 sections 6, 7). Rows
 * that map to one label are added exactly in ppm; a printed 0% is read but a weight must be above
 * zero, so it fills nothing.
 */
export function exposureFillOf(reading: Reading, vocab: ExposureDimension[]): ExposureFill {
  const asAt = reading.found.find((f) => f.key === "as_at" && f.kind === "date");
  const weights: FilledWeight[] = [];
  const unmapped: UnmappedRow[] = [];
  const skipped: SkippedRow[] = [];
  const read: string[] = [];
  const notRead: { key: string; why: string }[] = [];
  for (const dimension of vocab) {
    const table = reading.tables.find((t) => t.key === dimension.key);
    if (!table) {
      notRead.push({ key: dimension.key, why: "this factsheet does not give it" });
      continue;
    }
    if (table.status !== "read") {
      notRead.push({
        key: dimension.key,
        why: NOT_FOUND_TEXT[table.reason ?? ""] ?? "its table could not be found",
      });
      continue;
    }
    read.push(dimension.key);
    const sums = new Map<string, FilledWeight & { ppm: number }>();
    table.rows.forEach((row, i) => {
      const label = row.cells.find((c) => c.key === "label");
      const weight = row.cells.find((c) => c.key === "weight");
      if (label && !label.found && label.reason === "unmapped_label") {
        unmapped.push({
          dimension: dimension.key,
          text: label.text,
          weight: weight?.found ? weight.value : null,
          page: row.page,
        });
        return;
      }
      for (const cell of [label, weight]) {
        if (cell && !cell.found) {
          skipped.push({ dimension: dimension.key, row: i + 1, column: cell.key, reason: cell.reason ?? "" });
        }
      }
      if (!label?.found || !label.value || !weight?.found || weight.value === null) return;
      const ppm = percentToPpm(weight.value);
      if (ppm === null || ppm === 0) return;
      const was = sums.get(label.value);
      if (was) {
        was.ppm += ppm;
        was.rows += 1;
      } else {
        sums.set(label.value, { dimension: dimension.key, label: label.value, percent: "", page: row.page, rows: 1, ppm });
      }
    });
    for (const w of sums.values()) weights.push({ ...w, percent: ppmToPercent(w.ppm) });
  }
  const totals: PrintedTotal[] = reading.checks
    .filter((c) => c.kind === "rows")
    .map((c) => ({
      dimension: (c.fields[0] ?? "").split(".")[0],
      status: c.status as PrintedTotal["status"],
      residual: c.residual,
      tolerance: c.tolerance,
      message: c.message,
    }));
  return {
    asAt: asAt?.value ?? null,
    asAtPage: asAt?.page ?? 0,
    weights,
    unmapped,
    skipped,
    read,
    notRead,
    totals,
  };
}

const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const nameOf = (vocab: ExposureDimension[], key: string) => vocab.find((d) => d.key === key)?.name ?? key;

/** The Dimensions whose printed total is further from 100% than the target allows. */
export const offTotals = (fill: ExposureFill) => fill.totals.filter((t) => t.status === "disagree");

/** What is left to type, named in words: the date, rows with no mapping, cells not read, then
 * Dimensions the factsheet does not give (optional: a blank Dimension is left out). */
export function leftToType(fill: ExposureFill, vocab: ExposureDimension[]): string[] {
  const items: string[] = [];
  if (fill.asAt === null) items.push("As at date");
  for (const u of fill.unmapped) {
    items.push(
      `${nameOf(vocab, u.dimension)}: "${u.text}"${u.weight !== null ? ` ${u.weight}%` : ""} (no matching Exposure label)`,
    );
  }
  for (const s of fill.skipped) {
    items.push(`${nameOf(vocab, s.dimension)}, row ${s.row}: ${columnName(s.column).toLowerCase()}`);
  }
  for (const n of fill.notRead) items.push(`${nameOf(vocab, n.key)} (optional)`);
  return items;
}

/**
 * The Reading summary's headline, in plain words: how many weights and Dimensions were read and how
 * much is left to type. Counts only; the exact figures sit one step behind it.
 */
export function headlineOf(fill: ExposureFill, vocab: ExposureDimension[]): string {
  const n = fill.weights.length;
  const read =
    n === 0
      ? "Read no weights from the factsheet."
      : `Read ${count(n, "weight")} in ${count(fill.read.length, "Dimension")} from the factsheet.`;
  const left = leftToType(fill, vocab).length;
  return `${read} ${left === 0 ? "Nothing is left to type." : `${left} left to type.`}`;
}
