import { atLeast, difference } from "./totals";

export type Refund = { method: string; amount: string; reference?: string };

/** Put as much of the refund as possible towards the new goods; `suggested` adds up to `money`. */
export function splitExchange(money: string, newTotal: string, suggested: Refund[], places: number) {
  const smaller = (a: string, b: string) => difference(atLeast(a, b) ? b : a, "0", places);
  const used = smaller(money, newTotal);
  const refunds: Refund[] = atLeast("0", used) ? [] : [{ method: "exchange", amount: used }];
  let left = difference(money, used, places);
  for (const r of suggested) {
    const part = smaller(r.amount, left);
    if (!atLeast("0", part)) refunds.push({ method: r.method, amount: part });
    left = difference(left, part, places);
  }
  return { refunds, toPay: difference(newTotal, used, places) };
}
