/** The till's copy of app/tax/engine.py, in exact integer fractions. shared/tax-examples.json keeps them equal. */
export type Component = { name: string; rate: string; compound?: boolean };
export type CalcLine = { quantity: string; unit_price: string; discount?: string; components: Component[] };
export type Options = {
  inclusive: boolean; rounding: "half_up" | "half_even"; level: "line" | "total"; minor_units: number; cash_step: string;
};

type Q = [bigint, bigint]; // numerator, positive denominator
const ZERO: Q = [BigInt(0), BigInt(1)];
const gcd = (a: bigint, b: bigint): bigint => (b ? gcd(b, a % b) : a < 0 ? -a : a);
export const q = (n: bigint, d: bigint): Q => {
  const g = gcd(n, d) || BigInt(1);
  return d < 0 ? [-n / g, -d / g] : [n / g, d / g];
};
export function parse(text: string): Q {
  const match = /^(-?)(\d*)(?:\.(\d*))?$/.exec(String(text).trim());
  if (!match || !(match[2] || match[3])) throw new Error(`Not a number: ${text}`);
  const [, sign, whole, part = ""] = match;
  return q(BigInt(`${sign}${whole || "0"}${part}`), BigInt(10) ** BigInt(part.length));
}
export const add = (a: Q, b: Q) => q(a[0] * b[1] + b[0] * a[1], a[1] * b[1]);
export const sub = (a: Q, b: Q) => add(a, [-b[0], b[1]]);
export const mul = (a: Q, b: Q) => q(a[0] * b[0], a[1] * b[1]);
export const div = (a: Q, b: Q) => q(a[0] * b[1], a[1] * b[0]);
export const compare = (a: Q, b: Q) => Number(a[0] * b[1] > b[0] * a[1]) - Number(a[0] * b[1] < b[0] * a[1]);
const totalOf = (values: Q[]) => values.reduce(add, ZERO);

/** Round a non-negative fraction to a whole number. */
export function whole([n, d]: Q, mode: "half_up" | "half_even" | "down"): bigint {
  const down = n / d;
  const twice = (n - down * d) * BigInt(2);
  if (mode === "down" || twice < d) return down;
  if (twice > d || mode === "half_up") return down + BigInt(1);
  return down % BigInt(2) ? down + BigInt(1) : down;
}

export function format(value: Q, places: number): string {
  const scaled = whole(mul([value[0] < 0 ? -value[0] : value[0], value[1]], [BigInt(10) ** BigInt(places), BigInt(1)]), "half_up");
  const digits = scaled.toString().padStart(places + 1, "0");
  const sign = value[0] < 0 && scaled ? "-" : "";
  return sign + (places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits);
}

function fractions(components: Component[]): [string, Q][] {
  let before = ZERO;
  return components.map((c) => {
    let fraction = div(parse(c.rate), [BigInt(100), BigInt(1)]);
    if (c.compound) fraction = mul(fraction, add([BigInt(1), BigInt(1)], before));
    before = add(before, fraction);
    return [c.name, fraction];
  });
}

/** Split an amount in proportion to the weights so the parts add up exactly. */
export function share(amount: Q, weights: Q[], unit: Q): Q[] {
  const total = totalOf(weights);
  if (!total[0]) return weights.map(() => ZERO);
  const exact = weights.map((w) => div(mul(amount, w), total));
  const parts = exact.map((e) => mul([whole(div(e, unit), "down"), BigInt(1)], unit));
  const order = parts.map((_, i) => i).sort((i, j) => compare(sub(parts[i], exact[i]), sub(parts[j], exact[j])) || i - j);
  const left = whole(div(sub(amount, totalOf(parts)), unit), "down");
  for (const i of order.slice(0, Number(left))) parts[i] = add(parts[i], unit);
  return parts;
}

export function calculate(lines: CalcLine[], options: Options, orderDiscount = "0") {
  const places = options.minor_units;
  const unit: Q = [BigInt(1), BigInt(10) ** BigInt(places)];
  const money = (value: Q, mode = options.rounding): Q => mul([whole(div(value, unit), mode), BigInt(1)], unit);

  let amounts = lines.map((line) => {
    const amount = sub(money(mul(parse(line.quantity), parse(line.unit_price))), money(parse(line.discount ?? "0")));
    if (amount[0] < 0) throw new Error("A discount cannot be larger than its line");
    return amount;
  });
  const discount = money(parse(orderDiscount));
  if (compare(discount, totalOf(amounts)) > 0) throw new Error("The discount cannot be larger than the sale");
  const shares = share(discount, amounts, unit);
  amounts = amounts.map((a, i) => sub(a, shares[i]));

  const exact = new Map<string, Q>();
  const out = lines.map((line, i) => {
    const amount = amounts[i];
    const parts = fractions(line.components);
    const base = options.inclusive ? div(amount, add([BigInt(1), BigInt(1)], totalOf(parts.map(([, f]) => f)))) : amount;
    const taxes = new Map<string, Q>();
    for (const [name, fraction] of parts) {
      exact.set(name, add(exact.get(name) ?? ZERO, mul(base, fraction)));
      taxes.set(name, add(taxes.get(name) ?? ZERO, money(mul(base, fraction))));
    }
    const tax = totalOf([...taxes.values()]);
    return { net: options.inclusive ? sub(amount, tax) : amount, gross: options.inclusive ? amount : add(amount, tax), taxes };
  });

  const taxes = new Map<string, Q>();
  for (const [name, value] of exact) {
    taxes.set(name, options.level === "total" ? money(value) : totalOf(out.map((l) => l.taxes.get(name) ?? ZERO)));
  }
  const subtotal = money(totalOf(amounts));
  const taxTotal = totalOf([...taxes.values()]);
  const net = options.inclusive ? sub(subtotal, taxTotal) : subtotal;
  const total = options.inclusive ? subtotal : add(subtotal, taxTotal);
  const step = parse(options.cash_step);
  const payable = step[0] ? money(mul([whole(div(total, step), options.rounding), BigInt(1)], step)) : total;
  const text = (v: Q) => format(v, places);
  return {
    lines: out.map((l) => ({ net: text(l.net), gross: text(l.gross) })),
    net: text(net),
    taxes: Object.fromEntries([...taxes].map(([name, v]) => [name, text(v)])),
    total: text(total),
    rounding: text(sub(payable, total)),
    payable: text(payable),
  };
}

/** A typed number the server will accept, with at most `places` decimals; otherwise null. */
export function amount(text: string, places: number): string | null {
  const value = text.trim();
  const match = /^(\d{0,9})(?:\.(\d*))?$/.exec(value);
  return match && (match[1] || match[2]) && (match[2] ?? "").length <= places ? value : null;
}

/** Whether all discounts together exceed `limit` percent of the sale before them. */
export function overLimit(lines: CalcLine[], orderDiscount: string, limit: number): boolean {
  const gross = totalOf(lines.map((l) => mul(parse(l.quantity), parse(l.unit_price))));
  const given = totalOf([parse(orderDiscount), ...lines.map((l) => parse(l.discount ?? "0"))]);
  return compare(mul(given, [BigInt(100), BigInt(1)]), mul(gross, [BigInt(limit), BigInt(1)])) > 0;
}

export const difference = (a: string, b: string, places: number) => format(sub(parse(a), parse(b)), places);
export const sum = (values: string[], places: number) => format(values.map(parse).reduce(add, ZERO), places);
export const atLeast = (a: string, b: string) => compare(parse(a), parse(b)) >= 0;

/** The till's copy of for_buyer in app/tax/engine.py. */
export function forBuyer(components: Component[],
  buyer: { tax_exempt: boolean; reverse_charge?: boolean; region?: string } | undefined, home: string): Component[] {
  if (buyer?.tax_exempt || buyer?.reverse_charge) return [];
  const away = !!home && !!buyer?.region && home.trim().toUpperCase() !== buyer.region.trim().toUpperCase();
  const halves = components.length === 2 && ["CGST", "SGST"].every((name) => components.some((c) => c.name === name));
  if (!away || !halves) return components;
  const [n, d] = add(parse(components[0].rate), parse(components[1].rate));
  return [{ name: "IGST", rate: String(Number(n) / Number(d)), compound: false }];
}
