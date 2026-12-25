import { describe, expect, it } from "vitest";
import examples from "../../../../shared/tax-examples.json";
import { componentsFor, priceFor, type TillData } from "./catalog";
import { blocked, checkPin, syncQueue, type QueuedSale, type SaleQueue } from "./queue";
import { amount, calculate, overLimit } from "./totals";

describe("till totals match the server", () => {
  it.each(examples as any[])("$name", (e) => {
    const got = calculate(e.lines, {
      inclusive: e.options.inclusive, minor_units: e.options.minor_units, rounding: e.options.rounding ?? "half_up",
      level: e.options.level ?? "line", cash_step: e.options.cash_step ?? "0",
    }, e.options.order_discount ?? "0");
    const { rounding, ...expected } = e.expect;
    expect({ net: got.net, taxes: got.taxes, total: got.total, payable: got.payable }).toEqual(expected);
    if (rounding) expect(got.rounding).toBe(rounding);
  });

  it("refuses a discount larger than the line", () => {
    expect(() => calculate([{ quantity: "1", unit_price: "5", discount: "6", components: [] }],
      { inclusive: false, minor_units: 2, rounding: "half_up", level: "line", cash_step: "0" })).toThrow(/discount/i);
  });
});

const data = {
  tenant: { timezone: "Africa/Nairobi" },
  price_lists: [
    { id: "a", branch_id: null, starts_at: null, ends_at: null,
      prices: [{ product_id: "p", price: "90", min_quantity: "1" }, { product_id: "p", price: "80", min_quantity: "10" }] },
    { id: "b", branch_id: "br", starts_at: "2021-01-01T00:00:00Z", ends_at: "2021-02-01T00:00:00Z",
      prices: [{ product_id: "p", price: "70", min_quantity: "1" }] },
  ],
  tax_categories: [{ id: "t", name: "Std", rates: [
    { effective_from: "2020-01-01", components: [{ name: "VAT", rate: "10" }] },
    { effective_from: "2021-01-01", components: [{ name: "VAT", rate: "16" }] },
  ] }],
} as unknown as TillData;
const product = { id: "p", price: "100" } as any;

describe("prices and taxes on the till", () => {
  it("uses the branch list while it is valid, then the quantity break, then the base price", () => {
    expect(priceFor(data, product, "1", new Date("2021-01-15T00:00:00Z"))).toBe("70");
    expect(priceFor(data, product, "1", new Date("2021-03-01T00:00:00Z"))).toBe("90");
    expect(priceFor(data, product, "12", new Date("2021-03-01T00:00:00Z"))).toBe("80");
    expect(priceFor(data, { id: "other", price: "5" } as any, "1", new Date())).toBe("5");
  });
  it("changes rate at the business's midnight", () => {
    expect(componentsFor(data, "t", new Date("2020-12-31T20:00:00Z"))[0].rate).toBe("10");
    expect(componentsFor(data, "t", new Date("2020-12-31T22:00:00Z"))[0].rate).toBe("16");
    expect(componentsFor(data, null, new Date())).toEqual([]);
  });
});

function memory(sales: QueuedSale[]): SaleQueue & { rows: QueuedSale[] } {
  const rows = [...sales];
  return {
    rows,
    all: async () => [...rows],
    remove: async (id) => void rows.splice(rows.findIndex((r) => r.id === id), 1),
    mark: async (id, error) => void (rows.find((r) => r.id === id)!.error = error),
  };
}
const queued = (id: string): QueuedSale => ({ id, body: { id, sold_at: "2021-01-01T00:00:00Z" } as any });
const failure = (status: number) => Object.assign(new Error("x"), { status });

describe("sync queue", () => {
  it("sends oldest first and keeps everything when the server is unreachable", async () => {
    const q = memory([queued("2"), queued("1")]);
    const sent: string[] = [];
    expect(await syncQueue(q, async (s) => void sent.push(s.id))).toBe(true);
    expect(sent).toEqual(["1", "2"]);
    expect(q.rows).toEqual([]);
    const offline = memory([queued("1"), queued("2")]);
    expect(await syncQueue(offline, async () => { throw new TypeError("offline"); })).toBe(false);
    expect(offline.rows.length).toBe(2);
    expect(await syncQueue(offline, async () => { throw failure(502); })).toBe(false);
  });
  it("drops a conflict the server already kept, holds a rejected sale and carries on", async () => {
    const q = memory([queued("1"), queued("2"), queued("3")]);
    await syncQueue(q, async (s) => {
      if (s.id === "1") throw failure(409);
      if (s.id === "2") throw failure(422);
    });
    expect(q.rows.map((r) => [r.id, r.error])).toEqual([["2", "x"]]);
  });
});

describe("offline limits and unlock", () => {
  const limits = { offline_max_hours: 72, offline_max_sales: 2 };
  const now = new Date("2021-01-10T00:00:00Z");
  it("stops selling at either limit", () => {
    expect(blocked(limits, 0, "2021-01-09T00:00:00Z", now)).toBe("");
    expect(blocked(limits, 2, "2021-01-09T00:00:00Z", now)).toMatch(/2 sales/);
    expect(blocked(limits, 0, "2021-01-06T00:00:00Z", now)).toMatch(/72 hours/);
  });
  it("checks a PIN against the server's verifier", async () => {
    const verifier = { salt: "c2FsdA==", hash: "", iterations: 1 };
    const { pbkdf2Sync } = await import("node:crypto");
    verifier.hash = pbkdf2Sync("123456", "salt", 1, 32, "sha256").toString("base64");
    expect(await checkPin("123456", verifier)).toBe(true);
    expect(await checkPin("123457", verifier)).toBe(false);
  });
});

describe("typed numbers", () => {
  it("accepts only what the server will store", () => {
    expect(amount("1.235", 3)).toBe("1.235");
    expect(amount(" 12 ", 0)).toBe("12");
    for (const [text, places] of [["1.2345", 3], ["1.5", 0], ["-1", 2], ["abc", 2], ["", 2], ["1234567890", 3]] as const) {
      expect(amount(text, places)).toBeNull();
    }
  });
});

describe("customer prices and approval", () => {
  it("gives a customer group its price, ahead of the branch price", () => {
    const withGroup = { ...data, price_lists: [...data.price_lists,
      { id: "g", branch_id: null, customer_group: "trade", starts_at: null, ends_at: null,
        prices: [{ product_id: "p", price: "60", min_quantity: "1" }] }] } as TillData;
    const at = new Date("2021-01-15T00:00:00Z");
    expect(priceFor(withGroup, product, "1", at, "trade")).toBe("60");
    expect(priceFor(withGroup, product, "1", at)).toBe("70");
    expect(priceFor(withGroup, product, "1", at, "retail")).toBe("70");
  });
  it("measures the whole sale's discount against the limit", () => {
    const lines = [{ quantity: "2", unit_price: "50", discount: "6", components: [] }];
    expect(overLimit(lines, "4", 10)).toBe(false);
    expect(overLimit(lines, "4.01", 10)).toBe(true);
    expect(overLimit([{ ...lines[0], discount: "0" }], "0", 0)).toBe(false);
  });
});

describe("sync sends each kind of entry", () => {
  it("passes the kind to the sender", async () => {
    const q = memory([queued("1"), { ...queued("2"), kind: "cancel" }]);
    const sent: (string | undefined)[] = [];
    await syncQueue(q, async (_, kind) => void sent.push(kind));
    expect(sent).toEqual([undefined, "cancel"]);
  });
});
