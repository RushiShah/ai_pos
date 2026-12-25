import { describe, expect, it } from "vitest";
import { readScale, withCheckDigit } from "./scale";

const config = { weight_prefix: "21", price_prefix: "20" };
const items = [{ id: "apple", sku: "00042", internal_ref: null }, { id: "cheese", sku: "CH", internal_ref: "00007" }];

describe("barcodes printed by a shop scale", () => {
  it("reads the weight in grams", () => {
    expect(readScale(withCheckDigit("210004201250"), config, items, () => "200")).toEqual({ product: items[0], quantity: "1.25" });
  });
  it("works out the quantity from a price, in the currency's smallest unit", () => {
    expect(readScale(withCheckDigit("200000700300"), config, items, () => "12.00")).toEqual({ product: items[1], quantity: "0.25" });
    expect(readScale(withCheckDigit("200000700300"), config, items, () => "100", 0)).toEqual({ product: items[1], quantity: "3" });
  });
  it("ignores other barcodes, unknown items and misreads", () => {
    const good = withCheckDigit("210004201250");
    expect(readScale(good.slice(0, 12) + ((Number(good[12]) + 1) % 10), config, items, () => "1")).toBeUndefined();
    expect(readScale(withCheckDigit("219999901250"), config, items, () => "1")).toBeUndefined();
    expect(readScale(withCheckDigit("890004201250"), config, items, () => "1")).toBeUndefined();
    expect(readScale("123", config, items, () => "1")).toBeUndefined();
  });
});
