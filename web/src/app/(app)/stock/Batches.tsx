"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Select } from "@/components/ui/Field";
import { Loading, Problem } from "@/components/ui/States";
import { money } from "@/lib/money";
import { useData } from "@/lib/use";

function Trace({ id, onClose }: { id: string; onClose: () => void }) {
  const trace = useData(`/stock/batches/${id}/trace`);
  const t = trace.data;
  return (
    <Dialog title={t ? `${t.name}, ${t.code}` : "Batch"} onClose={onClose} drawer>
      {trace.error && <Problem text={trace.error} />}
      {!t ? <Loading /> : <div className="stack">
        {t.expiry && <p>Expires {t.expiry}</p>}
        <h3>Who received it</h3>
        <ul aria-label="Sales">{t.sales.map((s: any) => <li key={s.number}>
          {s.number}: {s.quantity}{s.customer && `, ${s.customer}`}{s.phone && ` ${s.phone}`}
        </li>)}</ul>
        <h3>Movements</h3>
        <ul aria-label="Movements">{t.movements.map((m: any, i: number) => <li key={i}>
          {new Date(m.at).toLocaleDateString()} {m.kind} {m.quantity} · {m.warehouse} · {m.reason}
        </li>)}</ul>
      </div>}
    </Dialog>
  );
}

export function Batches() {
  const [within, setWithin] = useState("");
  const rows = useData<any[]>(`/stock/batches${within ? `?expiring_days=${within}` : ""}`);
  const [tracing, setTracing] = useState<string>();
  return (
    <>
      <Select label="Show" value={within} onChange={(e) => setWithin(e.target.value)}
        options={[["", "All in stock"], ["0", "Expired"], ["30", "Expiring within 30 days"],
          ["90", "Expiring within 90 days"]]} />
      <DataTable caption="Batches and serial numbers" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: "Product" }, { key: "code", header: "Batch or serial" },
        { key: "expiry", header: "Expiry", render: (b: any) => `${b.expiry ?? ""}${b.expired ? " (expired)" : ""}` },
        { key: "on_hand", header: "On hand" },
        { key: "id", header: "", render: (b: any) => <button type="button" className="secondary"
          aria-label={`Trace ${b.code}`} onClick={() => setTracing(b.id)}>Trace</button> },
      ]} />
      {tracing && <Trace id={tracing} onClose={() => setTracing(undefined)} />}
    </>
  );
}

export function Valuation() {
  const { tenant } = useSession();
  const value = useData("/stock/valuation");
  const v = value.data;
  return (
    <>
      {v && <p><strong>Stock is worth {money(v.total, tenant.currency)}</strong>
        {" "}({v.method === "fifo" ? "first in, first out" : v.method === "specific" ? "actual cost of each serial number"
          : "weighted average cost"})</p>}
      <DataTable caption="Valuation" error={value.error}
        rows={v?.rows.map((r: any) => ({ ...r, id: r.product_id }))} columns={[
          { key: "name", header: "Product" }, { key: "sku", header: "SKU" }, { key: "quantity", header: "Quantity" },
          { key: "value", header: "Value" }, { key: "age_days", header: "Oldest (days)" }]} />
    </>
  );
}
