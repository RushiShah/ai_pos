"use client";
import { useState } from "react";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { checkPin } from "@/lib/pos/queue";
import * as store from "@/lib/pos/store";
import { tr } from "@/lib/i18n";

const TRIES = 5;

/** Check a PIN, counting wrong tries. Returns the problem, or "" when it is right. */
export async function tryPin(staff: Staff, pin: string): Promise<string> {
  const locks = (await store.get<Record<string, number>>("locks")) ?? {};
  if ((locks[staff.id] ?? 0) >= TRIES) return "Too many wrong PINs. Connect to the internet and sync to try again.";
  const right = await checkPin(pin, staff.verifier);
  await store.put("locks", { ...locks, [staff.id]: right ? 0 : (locks[staff.id] ?? 0) + 1 });
  return right ? "" : "That PIN is not right.";
}

export function Unlock({ data, onUnlock, onForget }:
  { data: TillData; onUnlock: (staff: Staff) => void; onForget?: () => Promise<void> }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!data.staff.length) {
    return (
      <main className="auth card">
        <p>No cashier can unlock this till yet. Each cashier sets a till PIN under <strong>My security</strong>, then press Sync now.</p>
      </main>
    );
  }
  return (
    <main className="auth">
      <form className="card" onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const target = event.currentTarget;
        const staff = data.staff.find((s) => s.id === form.get("cashier"))!;
        setBusy(true);
        const problem = await tryPin(staff, String(form.get("pin")));
        if (!problem) return onUnlock(staff);
        setError(problem);
        target.reset();
        setBusy(false);
      }}>
        <h2>{tr("Unlock the till")}</h2>
        <Select label={tr("Cashier")} name="cashier" options={data.staff.map((s) => [s.id, s.name])} />
        <Field label={tr("Till PIN")} name="pin" type="password" inputMode="numeric" autoComplete="off" autoFocus required />
        {error && <Problem text={error} />}
        <button disabled={busy}>{tr("Unlock")}</button>
      </form>
      {onForget && (
        <button type="button" className="secondary" onClick={() => {
          if (confirm("Erase this till's data? It must be set up again before it can sell.")) void onForget();
        }}>Remove till data from this device</button>
      )}
    </main>
  );
}
