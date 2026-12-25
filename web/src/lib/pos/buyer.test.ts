import { expect, test } from "vitest";
import { forBuyer } from "./totals";

// the same cases as the server's tests/test_prd_records.py
const split = [{ name: "CGST", rate: "9", compound: false }, { name: "SGST", rate: "9", compound: false }];
const buyer = (over: object) => ({ tax_exempt: false, reverse_charge: false, region: "", ...over });

test("tax follows who is buying and where they are", () => {
  expect(forBuyer(split, undefined, "KA")).toEqual(split);
  expect(forBuyer(split, buyer({ region: "ka" }), "KA")).toEqual(split);
  expect(forBuyer(split, buyer({}), "KA")).toEqual(split);
  expect(forBuyer(split, buyer({ region: "MH" }), "KA")).toEqual([{ name: "IGST", rate: "18", compound: false }]);
  expect(forBuyer([{ name: "VAT", rate: "16" }], buyer({ region: "MH" }), "KA")).toEqual([{ name: "VAT", rate: "16" }]);
  expect(forBuyer(split, buyer({ tax_exempt: true }), "KA")).toEqual([]);
  expect(forBuyer(split, buyer({ reverse_charge: true, region: "MH" }), "KA")).toEqual([]);
});
