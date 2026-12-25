"use client";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Notice } from "@/components/ui/States";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { uuid7 } from "@/lib/pos/device";
import * as store from "@/lib/pos/store";
import { amount, atLeast } from "@/lib/pos/totals";

const CLOCK = [["in", "Clock in"], ["break_start", "Start break"], ["break_end", "End break"], ["out", "Clock out"]];

/** The unlocked person's own clock, and tips for the team. Both work with no network. */
export function StaffPanel({ data, cashier, onClose, onQueued }:
  { data: TillData; cashier: Staff; onClose: () => void; onQueued: () => Promise<void> }) {
  const [done, setDone] = useState("");
  const [value, setValue] = useState("");
  const [who, setWho] = useState(cashier.id);
  const [method, setMethod] = useState("cash");
  const typed = amount(value, data.tenant.minor_units);
  return (
    <Dialog title="Clock and tips" onClose={onClose}>
      <div className="row" role="group" aria-label={`Clock for ${cashier.name}`}>
        {CLOCK.map(([kind, label]) => <button key={kind} type="button" className="secondary" onClick={async () => {
          const id = uuid7();
          await store.enqueue({ id, kind: "attendance", body: { id, user_id: cashier.id, kind, at: new Date().toISOString() } });
          setDone(`${label}: recorded at ${new Date().toLocaleTimeString()}`);
          await onQueued();
        }}>{label}</button>)}
      </div>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault();
        if (!typed || atLeast("0", typed)) return;
        const id = uuid7();
        await store.enqueue({ id, kind: "tip", body: {
          id, cashier_id: cashier.id, user_id: who, amount: typed, method, at: new Date().toISOString(),
        } });
        setValue("");
        setDone(`Tip of ${data.tenant.currency} ${typed} recorded`);
        await onQueued();
      }}>
        <h3>Record a tip</h3>
        <Select label="For" options={data.staff.map((s) => [s.id, s.name])} value={who} onChange={(e) => setWho(e.target.value)} />
        <Field label="Tip amount" inputMode="decimal" value={value} required onChange={(e) => setValue(e.target.value)} />
        <Select label="Given as" options={(data.payment_methods ?? []).map((m) => [m.key, m.name])} value={method}
          onChange={(e) => setMethod(e.target.value)} />
        <button>Record tip</button>
      </form>
      {done && <Notice text={done} />}
    </Dialog>
  );
}
