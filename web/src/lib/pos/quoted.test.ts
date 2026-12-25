import { describe, expect, it } from "vitest";
import { quotedPrice } from "./quoted";

const lines = [{ product_id: "soup", quantity: "2", unit_price: "0.0000" },
  { product_id: "soup", quantity: "1", unit_price: "200.0000" }];
const item = (quoted: string, quantity: string) => ({ product_id: "soup", quantity, quoted });

describe("the price on a loaded quote or bill", () => {
  it("keeps each line at its own price when one product has two", () => {
    const basket = [item("0.0000", "2"), item("200.0000", "1")];
    expect(quotedPrice(lines, basket, basket[0])).toBe("0.0000");
    expect(quotedPrice(lines, basket, basket[1])).toBe("200.0000");
  });
  it("lapses when more is bought than was quoted", () => {
    const basket = [item("0.0000", "3"), item("200.0000", "1")];
    expect(quotedPrice(lines, basket, basket[0])).toBeUndefined();
  });
  it("uses the first quoted price for something added by hand", () => {
    const added = { product_id: "soup", quantity: "1" };
    expect(quotedPrice(lines.slice(1), [added], added)).toBe("200.0000");
    expect(quotedPrice(lines, [{ product_id: "bread", quantity: "1" }], { product_id: "bread", quantity: "1" }))
      .toBeUndefined();
  });
});
