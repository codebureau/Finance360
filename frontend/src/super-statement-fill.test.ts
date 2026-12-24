/// <reference types="node" />
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

import type { Reading } from "@/lib/documents";
import { fillOf, figuresLeft, headlineOf, leftToType } from "@/lib/super-statement-fill";

// The API's Reading of the synthetic sample PDF, exactly as the backend test pins it (the file is
// outside the Vite root, so it is read from disk, not imported).
const goldenText = readFileSync(
  join(process.cwd(), "..", "fixtures", "sample_household", "documents", "super_statement_sample_reading.json"),
  "utf-8",
);
const golden = JSON.parse(goldenText) as Reading;
const clone = (): Reading => JSON.parse(goldenText) as Reading;

describe("the synthetic statement fills the form exactly", () => {
  const fill = fillOf(golden);

  test("every figure, the year and every Investment option row", () => {
    expect(fill.year).toBe(2026);
    expect(fill.amounts).toEqual({
      opening: "100000.00",
      contributions_in: "12000.00",
      investment_returns: "6702.50",
      withdrawals: "1402.50",
      closing: "117300.00",
      contributions_tax: "900.00",
      fees_before_rebate: "450.00",
      rebate: "67.50",
      fees_inside_investment: "520.00",
      insurance_premiums: "120.00",
      concessional_received: "6000.00",
      non_concessional_received: "6000.00",
    });
    expect(fill.options).toEqual([
      { name: "Sample Growth Option", units: "12500.250000", unit_price: "2.480000", value: "31000.62", published_return: "" },
      { name: "Sample Balanced Option", units: "20000.000000", unit_price: "1.750000", value: "35000.00", published_return: "" },
      { name: "Sample High Growth Option", units: "8000.500000", unit_price: "3.200000", value: "25601.60", published_return: "" },
      { name: "Sample Conservative Option", units: "10000.000000", unit_price: "2.569778", value: "25697.78", published_return: "" },
    ]);
    expect(fill.optionPages).toEqual([1, 1, 1, 1]);
    expect(fill.failed).toEqual([]);
  });

  test("what the statement did not state is left blank and named, optional ones marked", () => {
    expect(figuresLeft(fill)).toEqual(["division_293_released", "other_withdrawals"]);
    expect(leftToType(fill)).toEqual([
      "Division 293 released (optional)",
      "Other withdrawals (optional)",
    ]);
    expect(fill.amounts).not.toHaveProperty("division_293_released");
  });

  test("the headline counts what was read and what is left, in plain words", () => {
    expect(headlineOf(fill)).toBe(
      "Read 12 figures and 4 Investment options from the PDF. 2 left to type.",
    );
  });
});

describe("a Reading with gaps is never guessed at", () => {
  test("a required figure not read is named, and the others are still filled", () => {
    const reading = clone();
    reading.found = reading.found.filter((f) => f.key !== "closing");
    reading.not_found = [{ key: "closing", reason: "label_not_found", required: true }];
    const fill = fillOf(reading);
    expect(fill.amounts).not.toHaveProperty("closing");
    expect(fill.amounts.opening).toBe("100000.00");
    expect(leftToType(fill)[0]).toBe("Closing balance");
    expect(headlineOf(fill)).toBe(
      "Read 11 figures and 4 Investment options from the PDF. 3 left to type.",
    );
  });

  test("a row cell not read stays blank on the row and is named by its row and column", () => {
    const reading = clone();
    const cell = reading.tables[0].rows[1].cells.find((c) => c.key === "unit_price")!;
    Object.assign(cell, { found: false, value: null, kind: null, reason: "too_precise" });
    const fill = fillOf(reading);
    expect(fill.options[1]).toEqual({
      name: "Sample Balanced Option",
      units: "20000.000000",
      unit_price: "",
      value: "35000.00",
      published_return: "",
    });
    expect(fill.cellsLeft).toEqual([{ row: 2, column: "unit_price" }]);
    expect(leftToType(fill)).toContain("Option 2: unit price");
  });

  test("a table not found leaves the options to type and says why", () => {
    const reading = clone();
    reading.tables = [
      { ...reading.tables[0], status: "not_found", reason: "header_not_found", rows: [] },
    ];
    const fill = fillOf(reading);
    expect(fill.options).toEqual([]);
    expect(fill.optionsNote).toBe(
      "The Investment options were not read: its header line is not in the document.",
    );
    expect(leftToType(fill)).toContain("Investment options");
    expect(headlineOf(fill)).toBe("Read 12 figures from the PDF. 3 left to type.");
  });

  test("skipped lines and a table that crosses a page are reported", () => {
    const reading = clone();
    reading.tables[0].skipped_lines = 2;
    reading.tables[0].crosses_page = true;
    expect(fillOf(reading).optionsNote).toBe(
      "2 lines under the header were not an option row and were skipped. " +
        "The table continues on the next page: only the rows on this page were read.",
    );
  });
});

describe("a Reading's checks are named as the form names them", () => {
  test("a failed outflow sum and a failed row check, and a check that could not run", () => {
    const reading = clone();
    reading.checks = [
      { ...reading.checks[0], status: "skipped" },
      { ...reading.checks[1], status: "disagree" },
      { ...reading.checks[2], status: "disagree" },
    ];
    const fill = fillOf(reading);
    expect(fill.failed).toEqual(["outflows", "options"]);
    expect(fill.skipped).toEqual(["roll"]);
  });
});

describe("a published return in the Reading fills the option row, signed and exact", () => {
  test("a negative return is kept as read and a cell not read is left blank and named", () => {
    const reading = clone();
    const [first, second] = reading.tables[0].rows;
    first.cells.push({ key: "published_return", found: true, kind: "percent", text: "-3.25%", value: "-3.25", reason: null });
    second.cells.push({ key: "published_return", found: false, kind: null, text: "n/a", value: null, reason: "not_a_percent" });
    const fill = fillOf(reading);
    expect(fill.options.map((o) => o.published_return)).toEqual(["-3.25", "", "", ""]);
    expect(fill.cellsLeft).toEqual([{ row: 2, column: "published_return" }]);
    expect(leftToType(fill)).toContain("Option 2: published return");
  });
});
