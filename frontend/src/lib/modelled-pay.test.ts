import { expect, test } from "vitest";

import { modelledPayHeadline, modelledPayModel } from "@/lib/modelled-pay";
import { place } from "@/lib/charts/build-up";
import type { ModelledPay } from "@/lib/tax";

// Invented figures.
const base: ModelledPay = {
  member_id: 1,
  name: "Alex Sample",
  total_pay: "120000.00",
  pre_tax_packaging: "5000.06",
  taxable_salary: "114999.94",
  tax: "27588.00",
  tax_note: "",
  post_tax_lease: "6000.02",
  take_home: "81411.92",
  entered_take_home: "91000.00",
  net_pay_received: "84100.00",
  unreconciled_vs_entered: "9588.08",
  unreconciled_vs_received: "2688.08",
};

test("the waterfall runs from pay before packaging down to the modelled take-home to the cent", () => {
  const model = modelledPayModel(base);
  expect(model).not.toBeNull();
  const placed = place(model!);
  expect(placed.at(-2)!.running).toBe("81411.92"); // after the three falls
  expect(placed.at(-1)!.to).toBe("81411.92");
});

test("no tax, no waterfall: a take-home without tax would mislead", () => {
  expect(modelledPayModel({ ...base, tax: null, take_home: null })).toBeNull();
});

test("the headline says which way each comparison differs, in plain words", () => {
  const text = modelledPayHeadline(base, "Alex");
  expect(text).toContain("81,411.92");
  expect(text).toContain("net pay of 84,100.00 is more than that");
  expect(text).toContain("entered take-home of 91,000.00 is more than that");
  const lower = modelledPayHeadline(
    { ...base, unreconciled_vs_received: "-100.00", unreconciled_vs_entered: "0.00" },
    "Alex",
  );
  expect(lower).toContain("is less than that");
  expect(lower).toContain("is the same as that");
  expect(modelledPayHeadline({ ...base, entered_take_home: null, net_pay_received: null, unreconciled_vs_entered: null, unreconciled_vs_received: null }, "Alex")).toContain(
    "Nothing to compare",
  );
  expect(modelledPayHeadline({ ...base, tax: null, take_home: null }, "Alex")).toContain("not modelled");
});
