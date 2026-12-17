import type { Reading } from "@/lib/documents";

/** The Fill target the lease form and the Lease quote form share (ADR-0037 section 1). */
export const LEASE_TARGET = "projection.lease";

/** The form's figures a lessor's document can give, in the form's order. */
export const LEASE_FIELDS = [
  { key: "frequency", name: "Pay period" },
  { key: "payment", name: "Lease payment" },
  { key: "pre_tax_portion", name: "Pre-tax portion" },
  { key: "post_tax_portion", name: "Post-tax portion" },
  { key: "running_costs", name: "Running costs" },
  { key: "residual", name: "Residual" },
  { key: "taxable_value", name: "Taxable value" },
  { key: "start_on", name: "Starts" },
  { key: "end_on", name: "Ends" },
] as const;
export type LeaseFieldKey = (typeof LEASE_FIELDS)[number]["key"];

const KEYS: string[] = LEASE_FIELDS.map((f) => f.key);
const nameOf = (key: LeaseFieldKey) => LEASE_FIELDS.find((f) => f.key === key)?.name ?? key;

/**
 * The words a lessor prints for a pay period, as the form's own frequency. A closed, exact list
 * (after lower-casing and dropping punctuation): the form never guesses. "Bi-weekly" is left out on
 * purpose, since it is used for both every week and every two weeks. The profile's `map` is for
 * table columns only (ADR-0034), so the word comes through as text and is mapped here.
 */
const FREQUENCY_WORDS: Record<string, string> = {
  weekly: "weekly",
  week: "weekly",
  "every week": "weekly",
  "each week": "weekly",
  "per week": "weekly",
  fortnightly: "fortnightly",
  fortnight: "fortnightly",
  "every fortnight": "fortnightly",
  "each fortnight": "fortnightly",
  "per fortnight": "fortnightly",
  "every 2 weeks": "fortnightly",
  "every two weeks": "fortnightly",
  "2 weekly": "fortnightly",
  "two weekly": "fortnightly",
  monthly: "monthly",
  month: "monthly",
  "every month": "monthly",
  "each month": "monthly",
  "per month": "monthly",
};

/** The form's frequency for a printed pay period word, or `null` when it is not one of the above. */
export function frequencyOf(word: string): string | null {
  const plain = word
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
  return FREQUENCY_WORDS[plain] ?? null;
}

export type LeaseFill = {
  /** The figures read, as the form holds them: decimal text, ISO dates, a known frequency. */
  values: Partial<Record<LeaseFieldKey, string>>;
  /** The page each figure was read from. */
  pages: Partial<Record<LeaseFieldKey, number>>;
  /** The pay period as printed, when the document gave one (`values.frequency` is absent if it is not a known word). */
  frequencyWord: string | null;
  /** The form's figures the document did not give, in the form's order. */
  left: LeaseFieldKey[];
};

/**
 * What a Reading fills into the lease or quote form: pure, no I/O. A figure the Reading did not
 * find is left out, never taken as zero. A printed pay period that is not a known word is left out
 * too (`frequencyWord` keeps it for the note), so the owner picks it.
 */
export function leaseFillOf(reading: Reading): LeaseFill {
  const values: LeaseFill["values"] = {};
  const pages: LeaseFill["pages"] = {};
  let frequencyWord: string | null = null;
  for (const f of reading.found) {
    if (!KEYS.includes(f.key)) continue;
    const key = f.key as LeaseFieldKey;
    if (key === "frequency") {
      frequencyWord = f.value;
      const mapped = frequencyOf(f.value);
      if (mapped === null) continue;
      values[key] = mapped;
    } else {
      const isDate = key === "start_on" || key === "end_on";
      if (f.kind !== (isDate ? "date" : "money")) continue;
      values[key] = f.value;
    }
    pages[key] = f.page;
  }
  return {
    values,
    pages,
    frequencyWord,
    left: LEASE_FIELDS.map((f) => f.key).filter((k) => !(k in values)),
  };
}

/** The figures a reading leaves to type, named for the form (an optional one says so). */
export function leftToType(fill: LeaseFill): string[] {
  return fill.left.map((k) =>
    k === "running_costs" || k === "taxable_value" ? `${nameOf(k)} (optional)` : nameOf(k),
  );
}

const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;

/** The summary headline, in plain words: how many figures were read and what is left to type. */
export function headlineOf(fill: LeaseFill): string {
  const read = Object.keys(fill.values).length;
  const left = leftToType(fill);
  const first = read === 0 ? "Read no figures from the PDF." : `Read ${count(read, "figure")} from the PDF.`;
  return `${first} ${left.length === 0 ? "Nothing is left to type." : `Left to type: ${left.join(", ")}.`}`;
}
