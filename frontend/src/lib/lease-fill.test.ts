import { describe, expect, test } from "vitest";

import type { Reading } from "@/lib/documents";
import { frequencyOf, headlineOf, leaseFillOf, leftToType } from "@/lib/lease-fill";

const found = (key: string, kind: string, value: string, page = 1) => ({
  key,
  kind,
  value,
  page,
  how: "read",
  parts: [],
});
const reading = (items: ReturnType<typeof found>[]): Reading => ({
  outcome: "ok",
  profile_key: "novated-lease-schedule",
  profile_version: 1,
  found: items,
  not_found: [],
  checks: [],
  tables: [],
});

describe("frequencyOf", () => {
  test.each([
    ["Fortnightly", "fortnightly"],
    ["  FORTNIGHTLY ", "fortnightly"],
    ["Every 2 weeks", "fortnightly"],
    ["every two weeks", "fortnightly"],
    ["Per fortnight", "fortnightly"],
    ["Weekly", "weekly"],
    ["Every week", "weekly"],
    ["Monthly", "monthly"],
    ["Per month", "monthly"],
    ["Per-month", "monthly"],
  ])("%s is %s", (word, expected) => {
    expect(frequencyOf(word)).toBe(expected);
  });

  test.each(["Bi-weekly", "biweekly", "Twice a month", "Quarterly", "Annually", "Every 4 weeks", "", "Fortnightly pay"])(
    "%j is not a pay period the form knows, so it is never guessed",
    (word) => {
      expect(frequencyOf(word)).toBeNull();
    },
  );
});

describe("leaseFillOf", () => {
  const all = [
    found("frequency", "text", "Fortnightly"),
    found("payment", "money", "380.00"),
    found("pre_tax_portion", "money", "240.00"),
    found("post_tax_portion", "money", "140.00"),
    found("running_costs", "money", "95.00"),
    found("residual", "money", "18000.00"),
    found("taxable_value", "money", "8000.00"),
    found("start_on", "date", "2027-02-01"),
    found("end_on", "date", "2031-01-31"),
  ];

  test("every figure becomes the form's exact text, with its page", () => {
    const fill = leaseFillOf(reading(all));
    expect(fill.values).toEqual({
      frequency: "fortnightly",
      payment: "380.00",
      pre_tax_portion: "240.00",
      post_tax_portion: "140.00",
      running_costs: "95.00",
      residual: "18000.00",
      taxable_value: "8000.00",
      start_on: "2027-02-01",
      end_on: "2031-01-31",
    });
    expect(fill.pages.residual).toBe(1);
    expect(fill.left).toEqual([]);
    expect(headlineOf(fill)).toBe("Read 9 figures from the PDF. Nothing is left to type.");
  });

  test("a printed pay period the form does not know is left out and kept for the note", () => {
    const fill = leaseFillOf(reading(all.map((f) => (f.key === "frequency" ? { ...f, value: "Bi-weekly" } : f))));
    expect(fill.values.frequency).toBeUndefined();
    expect(fill.frequencyWord).toBe("Bi-weekly");
    expect(fill.left).toEqual(["frequency"]);
    expect(leftToType(fill)).toEqual(["Pay period"]);
  });

  test("a figure not found is left out, never taken as zero, and an optional one says so", () => {
    const fill = leaseFillOf(reading(all.filter((f) => !["running_costs", "residual"].includes(f.key))));
    expect("running_costs" in fill.values).toBe(false);
    expect("residual" in fill.values).toBe(false);
    expect(leftToType(fill)).toEqual(["Running costs (optional)", "Residual"]);
    expect(headlineOf(fill)).toBe("Read 7 figures from the PDF. Left to type: Running costs (optional), Residual.");
  });

  test("a value of the wrong kind or a key the form does not have is ignored", () => {
    const fill = leaseFillOf(
      reading([found("payment", "text", "about 380"), found("start_on", "money", "1.00"), found("vin", "text", "X")]),
    );
    expect(fill.values).toEqual({});
  });
});
