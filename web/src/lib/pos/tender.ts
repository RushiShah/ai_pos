/** Who has paid what towards a sale. Amounts are decimal strings. */
import { atLeast, difference, sum } from "./totals";

export type Payment = { id: string; method: string; amount: string; reference: string; authorisation_id?: string };
export type Tender = { payments: Payment[]; tendered: string }; // tendered: cash handed over

export function remaining(owed: string, payments: Payment[], places: number): string {
  const left = difference(owed, sum(payments.map((p) => p.amount), places), places);
  return atLeast(left, "0") ? left : difference("0", "0", places);
}

/** Take cash: only what is owed is applied; the rest comes back as change. */
export function addCash(tender: Tender, handed: string, owed: string, id: string, places: number): Tender {
  const left = remaining(owed, tender.payments, places);
  const amount = atLeast(handed, left) ? left : difference(handed, "0", places);
  if (atLeast("0", amount)) return tender;
  return {
    payments: [...tender.payments, { id, method: "cash", amount, reference: "" }],
    tendered: sum([tender.tendered, handed], places),
  };
}

/** Take a payment off. Taking off cash hands it back, so only the other cash counts as received. */
export function drop(tender: Tender, id: string, places: number): Tender {
  const payments = tender.payments.filter((p) => p.id !== id);
  if (!tender.payments.some((p) => p.id === id && p.method === "cash")) return { ...tender, payments };
  return { payments, tendered: sum(payments.filter((p) => p.method === "cash").map((p) => p.amount), places) };
}

export function settle(tender: Tender, owed: string, places: number) {
  const cash = sum(tender.payments.filter((p) => p.method === "cash").map((p) => p.amount), places);
  return {
    tendered: sum([tender.tendered], places),
    change: difference(tender.tendered, cash, places),
    balance: remaining(owed, tender.payments, places),
  };
}
