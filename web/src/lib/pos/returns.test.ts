import { describe, expect, it } from "vitest";
import { splitExchange } from "./returns";

const paid = [{ method: "card", amount: "60.00" }, { method: "cash", amount: "40.00" }];

describe("using a return towards new goods", () => {
  it("takes only the difference when the new goods cost more", () => {
    expect(splitExchange("100.00", "150.00", paid, 2)).toEqual({
      refunds: [{ method: "exchange", amount: "100.00" }], toPay: "50.00" });
  });
  it("hands back the difference the way it was paid when they cost less", () => {
    expect(splitExchange("100.00", "30.00", paid, 2)).toEqual({
      refunds: [{ method: "exchange", amount: "30.00" }, { method: "card", amount: "60.00" },
        { method: "cash", amount: "10.00" }],
      toPay: "0.00" });
  });
  it("uses nothing when nothing comes back in money", () => {
    expect(splitExchange("0", "30", [], 0)).toEqual({ refunds: [], toPay: "30" });
  });
});
