import { describe, expect, it } from "vitest";
import { addCash, drop, remaining, settle } from "./tender";

const card = { id: "c", method: "card", amount: "60.00", reference: "" };

describe("taking payment", () => {
  it("knows what is still owed", () => {
    expect(remaining("100.00", [], 2)).toBe("100.00");
    expect(remaining("100.00", [card], 2)).toBe("40.00");
    expect(remaining("100.00", [card, card], 2)).toBe("0.00");
  });
  it("applies only what is owed from the cash handed over and gives the rest as change", () => {
    const paid = addCash({ payments: [card], tendered: "0" }, "100", "100.00", "x", 2);
    expect(paid.payments.map((p) => [p.method, p.amount])).toEqual([["card", "60.00"], ["cash", "40.00"]]);
    expect(settle(paid, "100.00", 2)).toEqual({ tendered: "100.00", change: "60.00", balance: "0.00" });
  });
  it("adds nothing when nothing is owed or nothing was handed over", () => {
    expect(addCash({ payments: [], tendered: "0" }, "0", "100.00", "x", 2).payments).toEqual([]);
    expect(addCash({ payments: [card], tendered: "0" }, "5", "60.00", "x", 2).payments).toEqual([card]);
  });
  it("keeps the other cash when one cash payment is taken off", () => {
    const first = addCash({ payments: [], tendered: "0" }, "40", "100.00", "a", 2);
    const both = addCash(first, "20", "100.00", "b", 2);
    expect(drop(both, "a", 2).tendered).toBe("20.00");
    expect(drop({ ...both, payments: [...both.payments, card] }, "c", 2).tendered).toBe("60.00");
  });
  it("reports the balance left to pay later, in any currency", () => {
    const paid = addCash({ payments: [], tendered: "0" }, "300", "1000", "x", 0);
    expect(settle(paid, "1000", 0)).toEqual({ tendered: "300", change: "0", balance: "700" });
  });
});
