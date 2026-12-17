import type { Reading } from "@/lib/documents";
import type { Lease } from "@/lib/leases";
import { fromMinor, toMinor } from "@/lib/money";

/** The Fill target a payslip Reading feeds: the Salary form (issue #173). */
export const SALARY_TARGET = "projection.salary";
/** The Link kind a payslip is filed under in the Library: the Salary it filled. */
export const SALARY_KIND = "income_stream";

/** The pay frequencies the Salary and its Lease know, and the pay periods in a year of each. */
export const PERIODS_PER_YEAR = { weekly: 52, fortnightly: 26, monthly: 12 } as const;
export type PayFrequency = keyof typeof PERIODS_PER_YEAR;
export const FREQUENCY_LABEL: Record<PayFrequency, string> = {
  weekly: "Weekly",
  fortnightly: "Fortnightly",
  monthly: "Monthly",
};
/** The unit of one pay period, for "4,615.38 a fortnight". */
export const PERIOD_UNIT: Record<PayFrequency, string> = {
  weekly: "week",
  fortnightly: "fortnight",
  monthly: "month",
};

/**
 * How far a payslip's figure and the Lease's may differ, in minor units, and still "match". The
 * same few cents as the Lease's own split check (`LEASE_SPLIT_TOLERANCE` in projection): a payslip
 * and a lease schedule each round to the cent, and a period converted between frequencies rounds
 * once more. A larger gap is shown as "differs", with both figures; nothing is changed.
 */
export const LEASE_CHECK_TOLERANCE_MINOR = 5n;

/**
 * The words a payslip prints for its pay frequency, by the frequency they mean: matched exactly
 * after lower-casing and collapsing spaces, never fuzzily. "Bi-weekly" and "semi-monthly" are
 * left out on purpose: they mean different things in different places, so a payslip that prints
 * one gets no frequency and the owner picks it.
 */
const WORDS: Record<PayFrequency, readonly string[]> = {
  weekly: ["weekly", "week", "every week", "1 week", "one week"],
  fortnightly: ["fortnightly", "fortnight", "every fortnight", "2 weeks", "two weeks", "every 2 weeks", "every two weeks"],
  monthly: ["monthly", "month", "every month", "calendar month"],
};

/** The frequency a printed word means, or `null` for a word not recognised (never guessed). */
export function frequencyOf(word: string | null | undefined): PayFrequency | null {
  const text = (word ?? "").toLowerCase().replace(/\s+/g, " ").trim();
  for (const key of Object.keys(WORDS) as PayFrequency[]) {
    if (WORDS[key].includes(text)) return key;
  }
  return null;
}

/**
 * A pay period's gross as the Salary's gross a year: the period's figure times the periods in a
 * year, in whole minor units. Exact, with no rounding here: the only rounding is the cent the
 * payslip printed (4,615.38 a fortnight is 119,999.88 a year, 0.12 under a round 120,000.00),
 * which the owner sees in the figure's note and may edit. `null` for a figure that is not a plain
 * decimal.
 */
export function annualGross(periodGross: string, frequency: PayFrequency): string | null {
  const minor = toMinor(periodGross);
  return minor === null ? null : fromMinor(minor * BigInt(PERIODS_PER_YEAR[frequency]));
}

/** Integer division of `n` by a positive `d`, rounded half to even (as `core.money.scale` does). */
function roundDiv(n: bigint, d: bigint): bigint {
  const negative = n < 0n;
  const abs = negative ? -n : n;
  let q = abs / d;
  const twice = (abs % d) * 2n;
  if (twice > d || (twice === d && q % 2n === 1n)) q += 1n;
  return negative ? -q : q;
}

export type LeaseCheck = {
  /** Which payslip deduction: the pre-tax packaging or the post-tax lease deduction. */
  key: "pre_tax_packaging" | "post_tax_lease";
  /** What the payslip shows, and what the Salary's Lease says, for one pay period of the payslip. */
  payslip: string;
  lease: string;
  /** `differs` is shown with both figures; it never changes the Lease or the payslip's figure. */
  status: "matches" | "differs";
};

/**
 * Compare the payslip's pre-tax packaging and post-tax lease deduction with the Salary's Leases in
 * force, for one pay period of the payslip. Each Lease's per-period portion becomes a year and then
 * the payslip's period, rounded once, then the Leases are added. Pure: nothing is written to the
 * Lease. `null` when the payslip's frequency is not known: the periods cannot be lined up.
 */
export function leaseChecks(
  fill: Pick<PayslipFill, "packaging" | "postTax">,
  frequency: PayFrequency | null,
  leases: readonly Pick<Lease, "frequency" | "pre_tax_portion" | "post_tax_portion" | "term">[],
): LeaseCheck[] | null {
  if (frequency === null) return null;
  const inForce = leases.filter((l) => l.term.state === "in_force");
  const perPeriod = (portion: "pre_tax_portion" | "post_tax_portion") => {
    let year = 0n;
    for (const l of inForce) {
      const minor = toMinor(l[portion]);
      const n = PERIODS_PER_YEAR[l.frequency as PayFrequency];
      if (minor !== null && n) year += minor * BigInt(n);
    }
    return roundDiv(year, BigInt(PERIODS_PER_YEAR[frequency]));
  };
  const rows: [LeaseCheck["key"], string | null, bigint][] = [
    ["pre_tax_packaging", fill.packaging, perPeriod("pre_tax_portion")],
    ["post_tax_lease", fill.postTax, perPeriod("post_tax_portion")],
  ];
  const out: LeaseCheck[] = [];
  for (const [key, printed, expected] of rows) {
    const shown = printed === null ? null : toMinor(printed);
    if (shown === null) continue; // not on the payslip: nothing to compare
    const gap = shown > expected ? shown - expected : expected - shown;
    out.push({
      key,
      payslip: fromMinor(shown),
      lease: fromMinor(expected),
      status: gap <= LEASE_CHECK_TOLERANCE_MINOR ? "matches" : "differs",
    });
  }
  return out;
}

/** What a payslip Reading gives the Salary form, as plain decimal strings; a figure not read is `null`. */
export type PayslipFill = {
  /** The frequency word as printed (or `null`), and what it maps to (`null`: not recognised). */
  frequencyWord: string | null;
  frequency: PayFrequency | null;
  /** The gross pay for the period, before packaging, and the page it was read from. */
  gross: string | null;
  grossPage: number;
  packaging: string | null;
  postTax: string | null;
  /** For information only: never saved, never a Tax record. */
  taxable: string | null;
  ytdGross: string | null;
  ytdTax: string | null;
};

/** What a Reading fills into the Salary form: pure, no I/O. A figure not found stays `null`. */
export function fillOf(reading: Reading): PayslipFill {
  const money = (key: string) => {
    const f = reading.found.find((x) => x.key === key && x.kind === "money");
    return f ? f.value : null;
  };
  const word = reading.found.find((f) => f.key === "frequency")?.value ?? null;
  return {
    frequencyWord: word,
    frequency: frequencyOf(word),
    gross: money("gross_pay"),
    grossPage: reading.found.find((f) => f.key === "gross_pay")?.page ?? 0,
    packaging: money("pre_tax_packaging"),
    postTax: money("post_tax_lease"),
    taxable: money("taxable_pay"),
    ytdGross: money("ytd_gross"),
    ytdTax: money("ytd_tax_withheld"),
  };
}

/** The Salary's gross a year this fill gives, or `null` while the gross or the frequency is missing. */
export function grossFrom(fill: Pick<PayslipFill, "gross">, frequency: PayFrequency | null): string | null {
  return fill.gross === null || frequency === null ? null : annualGross(fill.gross, frequency);
}
