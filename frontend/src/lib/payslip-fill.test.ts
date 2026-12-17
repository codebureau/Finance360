import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";

import type { Reading } from "@/lib/documents";
import {
  annualGross,
  fillOf,
  frequencyOf,
  grossFrom,
  LEASE_CHECK_TOLERANCE_MINOR,
  leaseChecks,
} from "@/lib/payslip-fill";

// The Reading of the synthetic sample payslip, as the backend pins it. Every value is invented.
const golden = JSON.parse(
  readFileSync(
    join(process.cwd(), "..", "fixtures", "sample_household", "documents", "payslip_sample_reading.json"),
    "utf-8",
  ),
) as Reading;

// Alex's Lease in the synthetic household, per fortnight, in force.
const lease = { frequency: "fortnightly", pre_tax_portion: "192.31", post_tax_portion: "230.77", term: { state: "in_force" } };
type L = Parameters<typeof leaseChecks>[2][number];
const leases = (...l: Partial<L>[]) => l.map((x) => ({ ...lease, ...x })) as L[];

test("the annualised gross is the period's gross times the periods in a year, exactly", () => {
  // Hand-worked: 4,615 x 26 = 119,990 and 0.38 x 26 = 9.88, so 119,999.88: 0.12 under a round
  // 120,000.00, the cent the payslip printed. Nothing is rounded here.
  expect(annualGross("4615.38", "fortnightly")).toBe("119999.88");
  // 2,307 x 52 = 119,964 and 0.69 x 52 = 35.88
  expect(annualGross("2307.69", "weekly")).toBe("119999.88");
  expect(annualGross("10000.00", "monthly")).toBe("120000.00");
  expect(annualGross("0.01", "weekly")).toBe("0.52");
  expect(annualGross("not money", "weekly")).toBeNull();
});

test("a printed frequency word maps exactly, and one it does not know maps to nothing", () => {
  expect(frequencyOf("Fortnightly")).toBe("fortnightly");
  expect(frequencyOf("  FORTNIGHTLY ")).toBe("fortnightly");
  expect(frequencyOf("every  two weeks")).toBe("fortnightly");
  expect(frequencyOf("Weekly")).toBe("weekly");
  expect(frequencyOf("Monthly")).toBe("monthly");
  // never guessed: these mean different things in different places, or are not in the model
  for (const word of ["Bi-weekly", "Semi-monthly", "Four weekly", "Fortnightlyish", "", null, undefined]) {
    expect(frequencyOf(word)).toBeNull();
  }
});

test("the Reading of the sample payslip fills the gross, the deductions and the year to date", () => {
  const fill = fillOf(golden);
  expect(fill).toMatchObject({
    frequencyWord: "Fortnightly",
    frequency: "fortnightly",
    gross: "4615.38",
    grossPage: 1,
    packaging: "192.31",
    postTax: "230.77",
    taxable: "4423.07",
    ytdGross: "46153.80",
    ytdTax: "10180.00",
  });
  expect(grossFrom(fill, fill.frequency)).toBe("119999.88");
  expect(grossFrom(fill, null)).toBeNull(); // no frequency, no annual figure
  expect(grossFrom({ gross: null }, "weekly")).toBeNull();
});

test("a figure or frequency the Reading did not find is left null, never guessed", () => {
  const partial: Reading = {
    ...golden,
    found: golden.found.filter((f) => !["frequency", "pre_tax_packaging"].includes(f.key)),
  };
  const fill = fillOf(partial);
  expect(fill.frequency).toBeNull();
  expect(fill.frequencyWord).toBeNull();
  expect(fill.packaging).toBeNull();
  expect(fill.gross).toBe("4615.38");
});

test("packaging and the lease deduction that agree with the Lease match, and both figures are kept", () => {
  const fill = fillOf(golden);
  expect(leaseChecks(fill, "fortnightly", leases({}))).toEqual([
    { key: "pre_tax_packaging", payslip: "192.31", lease: "192.31", status: "matches" },
    { key: "post_tax_lease", payslip: "230.77", lease: "230.77", status: "matches" },
  ]);
});

test("a figure that differs from the Lease is shown as differing, with the Lease's figure", () => {
  const fill = fillOf(golden);
  const checks = leaseChecks(fill, "fortnightly", leases({ pre_tax_portion: "240.00" }));
  expect(checks?.[0]).toEqual({ key: "pre_tax_packaging", payslip: "192.31", lease: "240.00", status: "differs" });
  expect(checks?.[1].status).toBe("matches");
});

test("the tolerance is a few cents: at it matches, beyond it differs", () => {
  expect(LEASE_CHECK_TOLERANCE_MINOR).toBe(5n);
  const fill = fillOf(golden);
  const at = leaseChecks(fill, "fortnightly", leases({ pre_tax_portion: "192.36" }));
  const past = leaseChecks(fill, "fortnightly", leases({ pre_tax_portion: "192.37" }));
  expect(at?.[0].status).toBe("matches");
  expect(past?.[0].status).toBe("differs");
});

test("a Lease paid in another period is compared over the payslip's period, rounded once", () => {
  const fill = fillOf(golden);
  // 416.67 a month pre-tax: 41,667 x 12 = 500,004 a year in minor units, over 26 is 19,230.92, rounded once to 19,231
  const monthly = leaseChecks(fill, "fortnightly", leases({ frequency: "monthly", pre_tax_portion: "416.67" }));
  expect(monthly?.[0]).toEqual({ key: "pre_tax_packaging", payslip: "192.31", lease: "192.31", status: "matches" });
});

test("only a Lease in force counts, and a payslip with no frequency cannot be compared", () => {
  const fill = fillOf(golden);
  const ended = leaseChecks(fill, "fortnightly", leases({ term: { state: "ended" } as L["term"] }));
  expect(ended?.[0]).toEqual({ key: "pre_tax_packaging", payslip: "192.31", lease: "0.00", status: "differs" });
  expect(leaseChecks(fill, null, leases({}))).toBeNull();
});
