import { columnName, fieldName, NOT_FOUND_TEXT } from "@/lib/document-profiles";
import type { Reading } from "@/lib/documents";
import { AMOUNT_FIELDS, ROLL_FIELDS, type AmountKey } from "@/lib/super-statements";

const TARGET = "position.super_statement";
const ROLL_KEYS: string[] = ROLL_FIELDS.map((f) => f.key);

/** One Investment option as the form holds it: text, so nothing is rounded on the way. */
/** `published_return` is a signed percent (e.g. "-3.25"), or blank when not stated. */
export type OptionDraft = {
  name: string;
  units: string;
  unit_price: string;
  value: string;
  published_return: string;
};

/** The form's own checks (ADR-0025 section 3), which a Reading's checks agree with. */
export type CheckName = "roll" | "outflows" | "options";

export type SuperFill = {
  /** The year the statement is for (the year it ends in), or `null` when it was not read. */
  year: number | null;
  yearPage: number;
  /** The figures read, as plain decimal strings. A figure not read is absent: never guessed. */
  amounts: Partial<Record<AmountKey, string>>;
  pages: Partial<Record<AmountKey, number>>;
  /** The Investment option rows read, in the order printed, with the page of each. */
  options: OptionDraft[];
  optionPages: number[];
  /** Which option cells were not read: left blank on the row. */
  cellsLeft: { row: number; column: string }[];
  /** Why the options were not read (or only partly), in words; `null` when they were. */
  optionsNote: string | null;
  /** The checks of the Reading that disagree, by the form's name for them. */
  failed: CheckName[];
  /** The checks that could not run (a figure they need was not read). */
  skipped: CheckName[];
};

const checkName = (kind: string, total: string | undefined): CheckName | null => {
  if (kind === "rows") return "options";
  if (kind !== "sum") return null;
  if (total === "closing") return "roll";
  if (total === "withdrawals") return "outflows";
  return null;
};

/**
 * What a Reading fills into the Super statement form: pure, no I/O. A figure or cell the Reading
 * did not find is left out (blank on the form) and named by `leftToType`, never filled from a
 * neighbour or taken as zero (ADR-0024 section 4, ADR-0034 section 4).
 */
export function fillOf(reading: Reading): SuperFill {
  const keys: string[] = AMOUNT_FIELDS.map((f) => f.key);
  const amounts: Partial<Record<AmountKey, string>> = {};
  const pages: Partial<Record<AmountKey, number>> = {};
  let year: number | null = null;
  let yearPage = 0;
  for (const f of reading.found) {
    if (f.key === "period") {
      const parsed = Number(f.value);
      year = Number.isInteger(parsed) ? parsed : null;
      yearPage = f.page;
    } else if (keys.includes(f.key) && f.kind === "money") {
      amounts[f.key as AmountKey] = f.value;
      pages[f.key as AmountKey] = f.page;
    }
  }

  const options: OptionDraft[] = [];
  const optionPages: number[] = [];
  const cellsLeft: { row: number; column: string }[] = [];
  let optionsNote: string | null = null;
  const table = reading.tables.find((t) => t.key === "options");
  if (!table) {
    optionsNote = "This layout does not read the Investment options.";
  } else if (table.status !== "read") {
    optionsNote = `The Investment options were not read: ${NOT_FOUND_TEXT[table.reason ?? ""] ?? "they could not be found"}.`;
  } else {
    table.rows.forEach((row, i) => {
      const text = (key: string) => {
        const cell = row.cells.find((c) => c.key === key);
        if (!cell?.found || cell.value === null) {
          if (cell) cellsLeft.push({ row: i + 1, column: key });
          return "";
        }
        return cell.value;
      };
      options.push({
        name: text("name"),
        units: text("units"),
        unit_price: text("unit_price"),
        value: text("value"),
        published_return: text("published_return"),
      });
      optionPages.push(row.page);
    });
    const notes: string[] = [];
    if (table.rows.length === 0) notes.push("No Investment option rows were found under the header.");
    if (table.skipped_lines > 0) {
      notes.push(
        `${count(table.skipped_lines, "line")} under the header ${table.skipped_lines === 1 ? "was" : "were"} not an option row and ${table.skipped_lines === 1 ? "was" : "were"} skipped.`,
      );
    }
    if (table.crosses_page) {
      notes.push("The table continues on the next page: only the rows on this page were read.");
    }
    optionsNote = notes.length > 0 ? notes.join(" ") : null;
  }

  const failed: CheckName[] = [];
  const skipped: CheckName[] = [];
  for (const c of reading.checks) {
    const name = checkName(c.kind, c.fields[0]);
    if (!name) continue;
    if (c.status === "disagree") failed.push(name);
    else if (c.status === "skipped") skipped.push(name);
  }
  return { year, yearPage, amounts, pages, options, optionPages, cellsLeft, optionsNote, failed, skipped };
}

const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;

/** The figures of the form the Reading did not give, in the form's order (required ones first). */
export function figuresLeft(fill: SuperFill): AmountKey[] {
  return AMOUNT_FIELDS.map((f) => f.key).filter((k) => !(k in fill.amounts));
}

/** What is left to type, named in words: figures not read, then option cells and rows. */
export function leftToType(fill: SuperFill): string[] {
  const items = figuresLeft(fill).map((k) => {
    const name = fieldName(TARGET, k);
    return ROLL_KEYS.includes(k) ? name : `${name} (optional)`;
  });
  if (fill.optionsNote !== null && fill.options.length === 0) items.push("Investment options");
  for (const c of fill.cellsLeft) items.push(`Option ${c.row}: ${columnName(c.column).toLowerCase()}`);
  return items;
}

/**
 * The Reading summary's headline, in plain words: how many figures and Investment options were
 * read and how much is left to type. Counts only; the exact figures sit one step behind it.
 */
export function headlineOf(fill: SuperFill): string {
  const figures = Object.keys(fill.amounts).length;
  const rows = fill.options.length;
  const read =
    figures === 0 && rows === 0
      ? "Read no figures from the PDF."
      : `Read ${count(figures, "figure")}${rows > 0 ? ` and ${count(rows, "Investment option")}` : ""} from the PDF.`;
  const left = leftToType(fill).length;
  return `${read} ${left === 0 ? "Nothing is left to type." : `${left} left to type.`}`;
}

/** Every Investment option's cells read, with the PDF's page, for the figures behind the summary. */
export function optionsText(fill: SuperFill): (OptionDraft & { page: number })[] {
  return fill.options.map((o, i) => ({ ...o, page: fill.optionPages[i] ?? 0 }));
}
