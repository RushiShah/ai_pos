"use client";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import type { Method } from "@/lib/pos/catalog";
import { deviceApi, uuid7 } from "@/lib/pos/device";
import { amount, atLeast } from "@/lib/pos/totals";

/** Money taken outside a sale: a deposit, a balance, a gift card or a top-up. Needs a connection. */
export function TakeMoney({ title, methods, places, suggested = "", onClose, onTake }: {
  title: string; methods: Method[]; places: number; suggested?: string; onClose: () => void;
  onTake: (payment: { id: string; method: string; amount: string; reference: string }) => Promise<string>;
}) {
  const plain = methods.filter((m) => !["terminal", "gift_card", "credit"].includes(m.key));
  const [id] = useState(uuid7); // the same id if it has to be sent again
  const [method, setMethod] = useState(plain[0]?.key ?? "cash");
  const [value, setValue] = useState(suggested);
  const [reference, setReference] = useState("");
  const [done, setDone] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const typed = amount(value, places);
  return (
    <Dialog title={title} onClose={onClose}>
      {done ? <Notice text={done} /> : (
        <form onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            setDone(await onTake({ id, method, amount: typed!, reference: reference.trim() }));
          } catch (e: any) {
            setError(e.status ? e.message : "The server could not be reached. Try again.");
          }
          setBusy(false);
        }}>
          <Select label="Paid by" options={plain.map((m) => [m.key, m.name])} value={method}
            onChange={(e) => setMethod(e.target.value)} />
          <Field label="Amount received" inputMode="decimal" value={value} autoFocus required
            onChange={(e) => setValue(e.target.value)} />
          {method !== "cash" && <Field label="Reference" value={reference} maxLength={100}
            required={plain.find((m) => m.key === method)?.needs_reference}
            onChange={(e) => setReference(e.target.value)} />}
          {error && <Problem text={error} />}
          <button disabled={busy || !typed || atLeast("0", typed)}>Record payment</button>
        </form>
      )}
    </Dialog>
  );
}

export function Balances({ rows, currency, onClose, onPick }:
  { rows: any[]; currency: string; onClose: () => void; onPick: (sale: any) => void }) {
  return (
    <Dialog title="Unpaid sales" onClose={onClose} drawer>
      {!rows.length && <Empty text="Nothing is owed" />}
      {rows.map((s) => (
        <div key={s.id} className="row spread line">
          <span><strong>{s.number}</strong> {s.customer}<br />Owes {currency} {s.balance}</span>
          <button type="button" aria-label={`Take payment for ${s.number}`} onClick={() => onPick(s)}>Take payment</button>
        </div>
      ))}
    </Dialog>
  );
}
