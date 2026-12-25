/** What the till cached, and the same price and tax choice the server makes. */
import type { Context, Promotion } from "./promotions";
import { atLeast, compare, parse, type Component, type Options } from "./totals";

export type Part = { product_id: string; quantity: string; group: string | null };
export type Product = {
  id: string; name: string; sku: string | null; price: string; type: string; category_id: string | null;
  tax_category_id: string | null; parent_id: string | null; has_variants: boolean; barcodes: string[]; components: Part[]; quick_key: boolean; tracking?: "none" | "batch" | "serial"; internal_ref?: string | null;
};
export type Verifier = { salt: string; hash: string; iterations: number };
export type Staff = { id: string; name: string; can_discount: boolean; can_refund?: boolean; verifier: Verifier };
export type Customer = {
  id: string; name: string; phone: string | null; price_group: string | null; tax_exempt: boolean;
  region?: string; reverse_charge?: boolean;
  owed?: string; points?: string; credit_limit?: string | null;
};
export type Method = { key: string; name: string; needs_reference: boolean };
export type TillData = {
  receipt_prefix?: string; tax_region?: string; hardware?: { id: string; kind: string; name: string }[];
  shift?: { id: string; opened_at: string; opening_float: string } | null;
  require_shift?: boolean;
  blind_count?: boolean;
  tenant: { name: string; currency: string; locale: string; timezone: string; minor_units: number; branding: any };
  branch: { id: string; name: string; code: string; address: Record<string, string> };
  register: { id: string; name: string; code: string };
  device: { id: string; number: number };
  products: Product[];
  categories: { id: string; name: string }[];
  price_lists: {
    id: string; branch_id: string | null; customer_group: string | null; starts_at: string | null; ends_at: string | null;
    prices: { product_id: string; price: string; min_quantity: string }[];
  }[];
  tax_categories: { id: string; name: string; rates: { effective_from: string; components: Component[] }[] }[];
  tax_options: Omit<Options, "minor_units">;
  staff: Staff[];
  payment_methods: Method[];
  promotions?: Promotion[];
  loyalty?: boolean;
  customers: Customer[];
  discount_limit_percent: number;
  sale_fields: string[];
  orders_enabled: boolean;
  restrictions?: { product_id: string; min_age: number; prescription_required: boolean }[];
  /** set when the retail module is on */
  scale?: { weight_prefix: string; price_prefix: string } | null;
  limits: { offline_max_hours: number; offline_max_sales: number };
  /** the seller's tax numbers, printed on receipts; missing from data saved by an older version */
  registrations?: string[];
};

/** Customer group beats branch beats general; then the latest start, the newest list and the biggest quantity break. */
export function priceFor(data: TillData, product: Product, quantity: string, at: Date, group?: string | null): string {
  let best: { rank: [number, number, string]; min: string; price: string } | undefined;
  for (const list of data.price_lists) {
    if (list.customer_group && list.customer_group !== group) continue;
    const started = list.starts_at ? Date.parse(list.starts_at) : 0;
    if (started > at.getTime() || (list.ends_at && Date.parse(list.ends_at) <= at.getTime())) continue;
    for (const entry of list.prices) {
      if (entry.product_id !== product.id || !atLeast(quantity, entry.min_quantity)) continue;
      const rank: [number, number, string] = [(list.customer_group ? 2 : 0) + (list.branch_id ? 1 : 0), started, list.id];
      const better = !best || rank[0] - best.rank[0] || rank[1] - best.rank[1] || rank[2].localeCompare(best.rank[2]) ||
        compare(parse(entry.min_quantity), parse(best.min));
      if (better === true || (typeof better === "number" && better > 0)) {
        best = { rank, min: entry.min_quantity, price: entry.price };
      }
    }
  }
  return best?.price ?? product.price;
}

/** The tax components in force on the business's local date. */
export function componentsFor(data: TillData, categoryId: string | null, at: Date): Component[] {
  const category = data.tax_categories.find((c) => c.id === categoryId);
  if (!category) return [];
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: data.tenant.timezone, year: "numeric", month: "2-digit", day: "2-digit",
  }).format(at);
  return category.rates.filter((r) => r.effective_from <= day)
    .sort((a, b) => a.effective_from.localeCompare(b.effective_from)).at(-1)?.components ?? [];
}

/** When a sale happens, on the branch's own clock, as offers are written. */
export function localTime(data: TillData, at: Date): Pick<Context, "weekday" | "time"> {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: data.tenant.timezone, weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(at).map((p) => [p.type, p.value]));
  return { weekday: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(parts.weekday),
    time: `${parts.hour}:${parts.minute}` };
}
