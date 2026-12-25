"use client";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Badge, Problem } from "@/components/ui/States";
import type { Method } from "@/lib/pos/catalog";
import { deviceApi, uuid7 } from "@/lib/pos/device";
import { releaseHolds } from "@/lib/pos/holds";
import * as store from "@/lib/pos/store";
import { addCash, drop, remaining, settle, type Payment, type Tender } from "@/lib/pos/tender";
import { amount, atLeast, difference } from "@/lib/pos/totals";
import { tr } from "@/lib/i18n";

const HELD = ["terminal", "gift_card", "credit"]; // confirmed with the server before the sale

export function Pay({ token, cashierId, customerId, named, owed, deposit, currency, places, methods, onClose, onPay }: {
  token: string; cashierId: string; customerId?: string; named: boolean; owed: string; deposit: string; currency: string;
  places: number; methods: Method[]; onClose: () => void;
  /** `balance` above zero means the rest is to be paid later */
  onPay: (tender: Tender, balance: string) => Promise<void>;
}) {
  const [tender, setTender] = useState<Tender>({ payments: [], tendered: "0" });
  const [method, setMethod] = useState(methods[0]?.key ?? "cash");
  const [entered, setEntered] = useState<string>();
  const [reference, setReference] = useState("");
  const [code, setCode] = useState("");
  const [simulate, setSimulate] = useState("approve");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const left = remaining(owed, tender.payments, places);
  const value = entered ?? left;
  const typed = amount(value, places);
  const cash = method === "cash";
  const chosen = methods.find((m) => m.key === method);
  const covered = atLeast("0", left);
  const completes = covered || (!!typed && atLeast(typed, left) && (cash || atLeast(left, typed)));
  const change = cash && typed && atLeast(typed, left) ? difference(typed, left, places) : "0";

  const clear = () => { setEntered(undefined); setReference(""); setCode(""); setError(""); };

  /** Add what is typed, confirming it first where the method needs that. Returns the new state, or null. */
  const add = async (): Promise<Tender | null> => {
    if (!typed || atLeast("0", typed)) return null;
    if (cash) return addCash(tender, typed, owed, uuid7(), places);
    if (!atLeast(left, typed)) throw new Error("That is more than is owed.");
    if (chosen?.needs_reference && !reference.trim()) throw new Error("Enter the reference for this payment.");
    const payment: Payment = { id: uuid7(), method, amount: typed, reference: reference.trim() };
    if (HELD.includes(method)) {
      if (method === "credit" && !customerId) throw new Error("Choose a saved customer to spend their credit.");
      // a try whose reply was lost may still be holding money: give that back first
      const kept = new Set(tender.payments.map((p) => p.authorisation_id));
      await releaseHolds(token, (await store.holds.all()).filter((h) => !kept.has(h)));
      const id = uuid7();
      await store.holds.add(id); // on disk first, so a restart can give it back
      let result = await deviceApi(token, "/pos/authorisations", {
        id, method, amount: typed, cashier_id: cashierId, code, customer_id: customerId ?? null, simulate,
      });
      if (result.status === "pending") result = await deviceApi(token, `/pos/authorisations/${id}`);
      if (result.status !== "approved") {
        await releaseHolds(token, [id]); // only this one; others on the sale stand
        throw new Error(method === "terminal" ? "The terminal declined the payment." : "There is not enough balance.");
      }
      payment.authorisation_id = id;
    }
    return { ...tender, payments: [...tender.payments, payment] };
  };

  const attempt = async (work: () => Promise<void>) => {
    if (busy) return; // one press, one payment
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e: any) {
      setError(e.status || e.name === "Error" ? e.message : "The server could not be reached. Try again.");
    }
    setBusy(false);
  };

  const complete = () => attempt(async () => {
    const final = covered ? tender : await add();
    if (!final) return;
    await onPay(final, settle(final, owed, places).balance);
  });
  const remove = async (payment: Payment) => {
    setTender(drop(tender, payment.id, places));
    if (payment.authorisation_id) await releaseHolds(token, [payment.authorisation_id]);
  };
  const close = async () => {
    onClose();
    await releaseHolds(token);
  };

  return (
    <Dialog title={`To pay: ${currency} ${owed}`} onClose={() => void close()}>
      {Number(deposit) > 0 && <p>Deposit already paid: {currency} {deposit}</p>}
      {tender.payments.map((p) => (
        <div key={p.id} className="row spread line">
          <span>{methods.find((m) => m.key === p.method)?.name ?? p.method} {p.amount}</span>
          <button type="button" className="secondary" aria-label={`Remove ${p.method} ${p.amount}`}
            onClick={() => void remove(p)}>{tr("Remove")}</button>
        </div>
      ))}
      {tender.payments.length > 0 && <p aria-live="polite">Still owed: {left}</p>}
      <form onSubmit={(e) => {
        e.preventDefault();
        if (completes) void complete();
      }}>
        {!covered && <>
          {methods.length > 1 && <Select label={tr("Payment method")} options={methods.map((m) => [m.key, m.name])}
            value={method} onChange={(e) => { setMethod(e.target.value); clear(); }} />}
          <Field label={cash ? "Cash received" : "Amount"} inputMode="decimal" value={value} autoFocus
            onFocus={(e) => e.target.select()} onChange={(e) => setEntered(e.target.value)} />
          {method === "gift_card" && <Field label="Gift card code" value={code} autoComplete="off"
            onChange={(e) => setCode(e.target.value)} />}
          {method === "terminal" && <>
            <Badge tone="warn">Simulated terminal</Badge>
            <Select label="Simulated result" value={simulate} onChange={(e) => setSimulate(e.target.value)}
              options={[["approve", "Approve"], ["decline", "Decline"], ["timeout", "Reply lost, then approve"]]} />
          </>}
          {!cash && !HELD.includes(method) && <Field label={tr("Reference")} value={reference} maxLength={100}
            onChange={(e) => setReference(e.target.value)} />}
          {cash && <p aria-live="polite">Change: {change}</p>}
        </>}
        {error && <Problem text={error} />}
        <div className="row">
          <button disabled={!completes || busy}>{tr("Complete sale")}</button>
          {!covered && <button type="button" className="secondary" disabled={!typed || busy}
            onClick={() => void attempt(async () => {
              const next = await add();
              if (next) { setTender(next); clear(); }
            })}>{tr("Add payment")}</button>}
          {!covered && named && <button type="button" className="secondary" disabled={busy}
            onClick={() => void attempt(() => onPay(tender, left))}>Leave {left} to pay later</button>}
        </div>
      </form>
    </Dialog>
  );
}
