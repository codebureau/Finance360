import { describe, expect, it } from "vitest";

import { fieldName } from "@/lib/document-profiles";

describe("fieldName", () => {
  it("names the lease and Salary form fields for the profile review screen", () => {
    expect(fieldName("projection.lease", "pre_tax_portion")).toBe("Pre-tax portion");
    expect(fieldName("projection.lease", "taxable_value")).toBe("Taxable value");
    expect(fieldName("projection.salary", "gross_pay")).toBe("Gross pay for the period");
    expect(fieldName("projection.salary", "ytd_tax_withheld")).toBe("Tax withheld, year to date");
  });

  it("falls back to the key for a field it does not name", () => {
    expect(fieldName("projection.lease", "unknown_key")).toBe("unknown_key");
  });
});
