/// <reference types="node" />
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";

import type { Reading } from "@/lib/documents";
import type { ExposureDimension } from "@/lib/exposure";
import { exposureFillOf, headlineOf, leftToType, offTotals } from "@/lib/exposure-fill";

// The API's Reading of the synthetic factsheet, exactly as the backend test pins it (the file is
// outside the Vite root, so it is read from disk, not imported). Every value is invented.
const goldenText = readFileSync(
  join(process.cwd(), "..", "fixtures", "sample_household", "documents", "factsheet_sample_reading.json"),
  "utf-8",
);
const golden = JSON.parse(goldenText) as Reading;
const clone = (): Reading => JSON.parse(goldenText) as Reading;

const dim = (key: string, name: string, labels: string[]): ExposureDimension => ({
  key,
  name,
  labels: labels.map((l) => ({ key: l, name: l })),
});
const VOCAB: ExposureDimension[] = [
  dim("asset_class", "Asset class", ["australian_shares", "international_shares", "property", "other"]),
  dim("region", "Region", ["australia", "other"]),
  dim("sector", "Sector", ["energy", "other"]),
  dim("exposure_currency", "Exposure currency", ["aud", "other"]),
];

describe("the synthetic factsheet fills the form exactly", () => {
  const fill = exposureFillOf(golden, VOCAB);

  test("the printed date and each mapped row, as exact percent strings", () => {
    expect(fill.asAt).toBe("2026-06-30");
    expect(fill.weights.map((w) => [w.dimension, w.label, w.percent])).toEqual([
      ["asset_class", "australian_shares", "38.2"],
      ["asset_class", "international_shares", "41.6"],
      ["asset_class", "property", "6"],
      ["asset_class", "infrastructure", "5.5"],
      ["asset_class", "cash", "7.9"],
      ["region", "australia", "52"],
      ["region", "north_america", "24.5"],
      ["region", "europe", "9"],
      ["region", "united_kingdom", "3"],
      ["region", "japan", "4.5"],
      ["region", "asia_pacific", "2.2"],
      ["region", "emerging_markets", "5"],
    ]);
  });

  test("the unmapped row is listed with its printed words and left unfilled, never folded into other", () => {
    expect(fill.unmapped).toEqual([{ dimension: "asset_class", text: "Private credit", weight: "0.6", page: 1 }]);
    expect(fill.weights.some((w) => w.label === "other")).toBe(false);
  });

  test("a Dimension the factsheet has no table for stays blank and is named, optional", () => {
    expect(fill.read).toEqual(["asset_class", "region"]);
    expect(fill.notRead.map((n) => n.key)).toEqual(["sector", "exposure_currency"]);
    expect(leftToType(fill, VOCAB)).toEqual([
      'Asset class: "Private credit" 0.6% (no matching Exposure label)',
      "Sector (optional)",
      "Exposure currency (optional)",
    ]);
  });

  test("the printed totals are within tolerance, with their signed residuals", () => {
    expect(fill.totals.map((t) => [t.dimension, t.status, t.residual])).toEqual([
      ["asset_class", "agree", -2000],
      ["region", "agree", 2000],
    ]);
    expect(offTotals(fill)).toEqual([]);
  });

  test("the headline counts what was read and what is left, in plain words", () => {
    expect(headlineOf(fill, VOCAB)).toBe("Read 12 weights in 2 Dimensions from the factsheet. 3 left to type.");
  });
});

describe("rows and totals the factsheet gets wrong are named, not guessed", () => {
  test("several wordings that map to one label are added exactly", () => {
    const reading = clone();
    const table = reading.tables.find((t) => t.key === "asset_class")!;
    // Make the Cash row also map to property: 6.0 + 7.9 = 13.9, an exact sum in ppm.
    table.rows[4].cells[0].value = "property";
    const fill = exposureFillOf(reading, VOCAB);
    const property = fill.weights.find((w) => w.label === "property")!;
    expect(property.percent).toBe("13.9");
    expect(property.rows).toBe(2);
  });

  test("a printed 0% is read but fills nothing: a weight must be above zero", () => {
    const reading = clone();
    const table = reading.tables.find((t) => t.key === "asset_class")!;
    table.rows[2].cells[1].value = "0";
    const fill = exposureFillOf(reading, VOCAB);
    expect(fill.weights.some((w) => w.label === "property")).toBe(false);
  });

  test("a cell that was not read is left to type with its row and column", () => {
    const reading = clone();
    const table = reading.tables.find((t) => t.key === "region")!;
    Object.assign(table.rows[1].cells[1], { found: false, value: null, reason: "not_a_percent" });
    const fill = exposureFillOf(reading, VOCAB);
    expect(fill.weights.some((w) => w.label === "north_america")).toBe(false);
    expect(leftToType(fill, VOCAB)).toContain("Region, row 2: weight");
  });

  test("a total outside tolerance is flagged and its weights are still filled as printed", () => {
    const reading = clone();
    const check = reading.checks.find((c) => c.fields[0] === "asset_class.weight")!;
    Object.assign(check, { status: "disagree", residual: -37000 });
    const fill = exposureFillOf(reading, VOCAB);
    expect(offTotals(fill).map((t) => [t.dimension, t.residual])).toEqual([["asset_class", -37000]]);
    expect(fill.weights.filter((w) => w.dimension === "asset_class")).toHaveLength(5);
  });

  test("no printed date is not today: the date is left to type", () => {
    const reading = clone();
    reading.found = reading.found.filter((f) => f.key !== "as_at");
    const fill = exposureFillOf(reading, VOCAB);
    expect(fill.asAt).toBeNull();
    expect(leftToType(fill, VOCAB)[0]).toBe("As at date");
  });

  test("a table not found names why", () => {
    const reading = clone();
    const table = reading.tables.find((t) => t.key === "region")!;
    Object.assign(table, { status: "not_found", reason: "header_not_found", rows: [] });
    const fill = exposureFillOf(reading, VOCAB);
    expect(fill.read).toEqual(["asset_class"]);
    expect(fill.notRead.find((n) => n.key === "region")?.why).toBe("its header line is not in the document");
  });
});
