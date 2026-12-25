"use client";
import { useState } from "react";
import { ShiftReport } from "@/components/ShiftReport";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { deviceApi, uuid7 } from "@/lib/pos/device";
import type { OpenShift } from "@/lib/pos/shift";
import * as store from "@/lib/pos/store";
import { amount, atLeast } from "@/lib/pos/totals";
import type { Device } from "./Enrol";
import { tr } from "@/lib/i18n";

const KINDS: [string, string][] = [
  ["paid_out", "Paid out (an expense)"], ["paid_in", "Paid in"], ["out", "Cash removed to safe or bank"],
  ["in", "Cash added"], ["drawer", "Open drawer without a sale"],
];

/** Count the float in and start the shift. Works with no network. */
export function OpenDrawer({ data, cashier, onOpened }:
  { data: TillData; cashier: Staff; onOpened: (shift: OpenShift) => Promise<void> }) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const typed = amount(value, data.tenant.minor_units);
  return (
    <main className="auth">
      <form className="card stack" onSubmit={async (e) => {
        e.preventDefault();
        if (!typed || busy) return;
        setBusy(true);
        const shift = { id: uuid7(), opened_at: new Date().toISOString(), opening_float: typed };
        await store.enqueue({ id: shift.id, kind: "shift_open", body: { ...shift, cashier_id: cashier.id } });
        await onOpened(shift);
      }}>
        <h2>{tr("Open a shift")}</h2>
        <p>Count the cash in the drawer before the first sale.</p>
        <Field label={tr("Opening float")} inputMode="decimal" value={value} autoFocus required
          onChange={(e) => setValue(e.target.value)} />
        <button disabled={!typed || busy}>{tr("Open shift")}</button>
      </form>
    </main>
  );
}

export function ShiftPanel({ data, device, cashier, shift, onClose, onQueued, onClosed }: {
  data: TillData; device: Device; cashier: Staff; shift: OpenShift;
  onClose: () => void; onQueued: () => Promise<void>; onClosed: () => Promise<void>;
}) {
  const places = data.tenant.minor_units;
  const [kind, setKind] = useState(KINDS[0][0]);
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const [done, setDone] = useState("");
  const [report, setReport] = useState<any>();
  const [error, setError] = useState("");
  const drawer = kind === "drawer";
  const typed = drawer ? "0" : amount(value, places);
  const count = amount(counted, places);

  return (
    <Dialog title="Shift" onClose={onClose} drawer>
      <p>Opened {new Date(shift.opened_at).toLocaleString()} with {data.tenant.currency} {shift.opening_float}</p>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault();
        if (!typed || (!drawer && atLeast("0", typed)) || !reason.trim()) return;
        const id = uuid7();
        await store.enqueue({ id, kind: "cash", body: {
          id, shift_id: shift.id, cashier_id: cashier.id, at: new Date().toISOString(), kind, amount: typed,
          reason: reason.trim(),
        } });
        setValue("");
        setReason("");
        setDone(`Recorded: ${KINDS.find(([k]) => k === kind)![1]}`);
        await onQueued();
      }}>
        <h3>Cash in and out</h3>
        <Select label="What is happening" options={KINDS} value={kind} onChange={(e) => setKind(e.target.value)} />
        {!drawer && <Field label="Amount" inputMode="decimal" value={value} required
          onChange={(e) => setValue(e.target.value)} />}
        <Field label="Reason" value={reason} maxLength={200} required onChange={(e) => setReason(e.target.value)} />
        {done && <Notice text={done} />}
        <button>Record</button>
      </form>
      <div className="stack">
        <button type="button" className="secondary" onClick={async () => {
          setError("");
          try {
            setReport(await deviceApi(device.token, `/pos/shifts/${shift.id}`));
          } catch (e: any) {
            setError(e.status ? e.message : "The report needs a connection to the server.");
          }
        }}>Interim report</button>
        {error && <Problem text={error} />}
        {report && <ShiftReport report={report} currency={data.tenant.currency} />}
      </div>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault();
        if (!count) return;
        await store.enqueue({ id: uuid7(), kind: "shift_close", body: {
          shift_id: shift.id, cashier_id: cashier.id, closed_at: new Date().toISOString(), counted: count,
          note: note.trim(),
        } });
        await onClosed();
      }}>
        <h3>End the shift</h3>
        <Field label="Cash counted" inputMode="decimal" value={counted} required
          onChange={(e) => setCounted(e.target.value)} />
        <Field label="Note for the manager" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        <button disabled={!count}>Close shift</button>
      </form>
    </Dialog>
  );
}
