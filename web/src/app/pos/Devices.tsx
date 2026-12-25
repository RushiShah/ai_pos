"use client";
import { useEffect, useRef, useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { deviceApi } from "@/lib/pos/device";
import { Approve } from "./dialogs";
import type { Device } from "./Enrol";

export const has = (data: TillData, kind: string) => !!data.hardware?.some((d) => d.kind === kind);

/** The server answers even when the device failed, so the fault is read from the job. */
async function sent(token: string, path: string, body: unknown) {
  const job = await deviceApi(token, `/pos/hardware/${path}`, body);
  if (job.status === "failed") throw new Error(job.error);
}

/** After a sale: open the drawer for cash, and print on request. */
export function ReceiptDevices({ data, device, sale, cashierId, sync }:
  { data: TillData; device: Device; sale: any; cashierId: string; sync: () => Promise<void> }) {
  const [drawer, setDrawer] = useState<{ ok?: boolean; error?: string }>({});
  const [printed, setPrinted] = useState<{ ok?: boolean; error?: string }>({});
  const opened = useRef(false);
  const cash = sale.payments.some((p: any) => p.method === "cash") || Number(sale.tendered) > 0;
  const openDrawer = async () => {
    setDrawer({});
    try {
      await sync(); // the server has to know about the sale
      await sent(device.token, "drawer", { cashier_id: cashierId, sale_id: sale.id });
      setDrawer({ ok: true });
    } catch (e: any) {
      setDrawer({ error: e.message });
    }
  };
  useEffect(() => {
    if (cash && has(data, "cash_drawer") && !opened.current) {
      opened.current = true;
      void openDrawer();
    }
  }, []);
  return (
    <div className="stack no-print">
      {drawer.ok && <Notice text="Cash drawer opened (simulated)" />}
      {drawer.error && <div className="row"><Problem text={`Cash drawer: ${drawer.error}`} />
        <button type="button" className="secondary" onClick={openDrawer}>Open drawer again</button></div>}
      {has(data, "printer") && <button type="button" className="secondary" onClick={async () => {
        setPrinted({});
        try {
          await sync();
          await sent(device.token, "receipt", { sale_id: sale.id });
          setPrinted({ ok: true });
        } catch (e: any) {
          setPrinted({ error: e.message });
        }
      }}>Print on receipt printer</button>}
      {printed.ok && <Notice text="Sent to the receipt printer (simulated)" />}
      {printed.error && <Problem text={`Receipt printer: ${printed.error}`} />}
    </div>
  );
}

/** Opening the drawer without a sale: a reason always, a manager unless this person may approve. */
export function NoSale({ data, device, cashier, onClose }:
  { data: TillData; device: Device; cashier: Staff; onClose: () => void }) {
  const [approver, setApprover] = useState<string>();
  const [result, setResult] = useState<{ ok?: boolean; error?: string }>({});
  if (!cashier.can_discount && !approver) {
    return <Approve approvers={data.staff.filter((s) => s.can_discount)} onClose={onClose} onApproved={setApprover} />;
  }
  return (
    <Dialog title="Open the cash drawer" onClose={onClose}>
      <form onSubmit={async (e) => {
        e.preventDefault();
        const reason = String(new FormData(e.currentTarget).get("reason"));
        setResult({});
        try {
          await sent(device.token, "drawer", { cashier_id: cashier.id, approved_by: approver ?? null, reason });
          setResult({ ok: true });
        } catch (x: any) {
          setResult({ error: x.message });
        }
      }}>
        <Field label="Why is it being opened?" name="reason" maxLength={200} required autoFocus />
        {result.error && <Problem text={result.error} />}
        {result.ok && <Notice text="Cash drawer opened (simulated)" />}
        <button>Open it</button>
      </form>
    </Dialog>
  );
}
