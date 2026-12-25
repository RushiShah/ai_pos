/** The till's copy of app/promotions/engine.py. shared/promotion-examples.json keeps them equal. */
import { add, compare, div, format, mul, parse, q, share, sub, whole } from "./totals";

export type Promotion = {
  id: string; name: string; kind: "percent" | "amount" | "buy_get" | "bundle"; value: string; priority: number;
  stackable: boolean; apply_to?: string; product_ids: string[]; category_ids: string[]; customer_groups: string[];
  branch_ids: string[]; channels: string[]; weekdays: number[]; min_quantity?: string; min_total?: string;
  buy?: number; get?: number; code?: string | null; time_from?: string | null; time_to?: string | null;
  starts_at?: string | null; ends_at?: string | null; remaining?: number | null;
};
export type PromoLine = {
  product_id: string; category_id?: string | null; quantity: string; unit_price: string; discount?: string;
  override?: boolean;
};
export type Context = {
  at: string; weekday: number; time: string; branch_id: string; channel: string; customer_group: string | null;
  codes: string[]; minor_units: number; rounding: "half_up" | "half_even";
};
export type Applied = { line: number; id: string; name: string; amount: string };

type Q = ReturnType<typeof parse>;
const ZERO = parse("0");
const min = (a: Q, b: Q) => (compare(a, b) > 0 ? b : a);
const total = (values: Q[]) => values.reduce(add, ZERO);
const listed = (wanted: string[], value: string | null) => !wanted.length || (value !== null && wanted.includes(value));

function running(p: Promotion, ctx: Context): boolean {
  const at = Date.parse(ctx.at);
  return !(p.remaining === 0
    || (p.starts_at && at < Date.parse(p.starts_at))
    || (p.ends_at && at >= Date.parse(p.ends_at))
    || (p.weekdays.length && !p.weekdays.includes(ctx.weekday))
    || (p.time_from && ctx.time < p.time_from)
    || (p.time_to && ctx.time >= p.time_to)
    || (p.code && !ctx.codes.some((c) => c.toUpperCase() === p.code!.toUpperCase())))
    && listed(p.branch_ids, ctx.branch_id) && listed(p.channels, ctx.channel)
    && listed(p.customer_groups, ctx.customer_group);
}

const matches = (p: Promotion, line: PromoLine) => (!p.product_ids.length && !p.category_ids.length)
  || p.product_ids.includes(line.product_id) || (!!line.category_id && p.category_ids.includes(line.category_id));

export function applyPromotions(lines: PromoLine[], promotions: Promotion[], ctx: Context): Applied[] {
  const unit = q(BigInt(1), BigInt(10) ** BigInt(ctx.minor_units));
  const money = (value: Q) => mul([whole(div(value, unit), ctx.rounding), BigInt(1)], unit);
  const quantity = lines.map((l) => parse(l.quantity));
  const price = lines.map((l) => parse(l.unit_price));
  const left = lines.map((l, i) => {
    const rest = sub(money(mul(quantity[i], price[i])), money(parse(l.discount || "0")));
    return compare(rest, ZERO) > 0 ? rest : ZERO;
  });
  const orderTotal = total(left);
  const offered = new Set<number>();
  const locked = new Set<number>();
  const out: Applied[] = [];
  const percent = (amount: Q, rate: Q) => money(div(mul(amount, rate), parse("100")));
  const units = (i: number) => quantity[i][0] / quantity[i][1];

  const ordered = [...promotions].sort((a, b) => a.priority - b.priority || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  for (const promo of ordered) {
    if (!running(promo, ctx) || compare(orderTotal, parse(promo.min_total || "0")) < 0) continue;
    const rows = lines.map((_, i) => i).filter((i) => !lines[i].override && !locked.has(i)
      && compare(left[i], ZERO) > 0 && (promo.stackable || !offered.has(i)) && matches(promo, lines[i]));
    if (!rows.length || compare(total(rows.map((i) => quantity[i])), parse(promo.min_quantity || "0")) < 0) continue;
    const value = parse(promo.value);
    const off = new Map<number, Q>();
    const spread = (amount: Q, over: number[], weights: Q[]) =>
      share(amount, weights, unit).forEach((part, n) => off.set(over[n], part));
    if (promo.kind === "percent") {
      rows.forEach((i) => off.set(i, percent(left[i], value)));
    } else if (promo.kind === "amount" && promo.apply_to !== "order") {
      rows.forEach((i) => off.set(i, money(mul(value, quantity[i]))));
    } else if (promo.kind === "amount") {
      spread(min(money(value), total(rows.map((i) => left[i]))), rows, rows.map((i) => left[i]));
    } else if (promo.kind === "buy_get") {
      const size = BigInt(promo.buy! + promo.get!);
      let free = (rows.reduce((n, i) => n + units(i), BigInt(0)) / size) * BigInt(promo.get!);
      for (const i of [...rows].sort((a, b) => compare(price[a], price[b]) || a - b)) {
        const taken = free < units(i) ? free : units(i);
        if (!taken) continue;
        off.set(i, percent(mul([taken, BigInt(1)], price[i]), value));
        free -= taken;
      }
    } else {
      const of = promo.product_ids.map((id) => rows.filter((i) => lines[i].product_id === id));
      const counts = of.map((group) => {
        const sum = total(group.map((i) => quantity[i]));
        return sum[0] / sum[1];
      });
      const sets = counts.length ? counts.reduce((a, b) => (a < b ? a : b)) : BigInt(0);
      const normal = new Map<number, Q>();
      for (const group of of) {
        let need: Q = [sets, BigInt(1)];
        for (const i of group) {
          const taken = min(need, quantity[i]);
          if (compare(taken, ZERO) <= 0) continue;
          normal.set(i, money(mul(taken, price[i])));
          need = sub(need, taken);
        }
      }
      const saved = sub(total([...normal.values()]), money(mul([sets, BigInt(1)], value)));
      const over = [...normal.keys()].sort((a, b) => a - b);
      if (sets && compare(saved, ZERO) > 0) spread(saved, over, over.map((i) => normal.get(i)!));
    }
    for (const i of [...off.keys()].sort((a, b) => a - b)) {
      const amount = min(off.get(i)!, left[i]);
      if (compare(amount, ZERO) <= 0) continue;
      left[i] = sub(left[i], amount);
      offered.add(i);
      if (!promo.stackable) locked.add(i);
      out.push({ line: i, id: promo.id, name: promo.name, amount: format(amount, ctx.minor_units) });
    }
  }
  return out;
}
