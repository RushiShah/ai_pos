"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

const BOXES: [string, string][] = [["1", "VAT due on sales"], ["4", "VAT reclaimed"], ["5", "Net VAT to pay or reclaim"],
  ["6", "Sales without VAT"], ["7", "Purchases without VAT"]];

/** Filings with a tax authority, shown where the country has one we connect to. Simulated. */
export function Government() {
  const { tenant } = useSession();
  if (tenant.country === "IN") return <India />;
  if (tenant.country === "GB") return <Britain />;
  return null;
}

function Britain() {
  const { can } = useSession();
  const filings = useData<any[]>("/government/filings");
  const action = useAction();
  const [shown, setShown] = useState<{ from: string; to: string; boxes: Record<string, string>; note: string }>();
  return (
    <section className="card stack">
      <h2>VAT return (Making Tax Digital, simulated)</h2>
      <form className="row end" onSubmit={action.submit(async (v) => {
        const got = await api<{ boxes: Record<string, string>; note: string }>(`/government/vat-return?from=${v.from}&to=${v.to}`);
        setShown({ ...got, from: v.from, to: v.to });
      })}>
        <Field label="From" name="from" type="date" required />
        <Field label="To" name="to" type="date" required />
        <button className="secondary" disabled={action.busy}>Work out return</button>
      </form>
      {shown && <>
        <dl className="totals">{BOXES.map(([box, label]) =>
          <div key={box}><dt>{label}</dt><dd>{shown.boxes[box]}</dd></div>)}</dl>
        <p>{shown.note}</p>
        {can("taxes.edit") && <button type="button" disabled={action.busy} onClick={() => action.run(async () => {
          await api("/government/vat-return", { body: { from: shown.from, to: shown.to } });
          await filings.reload();
        })}>Send to HMRC (simulated)</button>}
      </>}
      {action.error && <Problem text={action.error} />}
      <ul aria-label="Filings">{filings.data?.map((f) =>
        <li key={f.id}>{f.subject.replace(":", " to ")} · {f.status} · {f.reference}</li>)}</ul>
    </section>
  );
}

function India() {
  const { can } = useSession();
  const invoices = useData<any[]>("/government/invoices");
  const action = useAction();
  const [done, setDone] = useState("");
  const [moving, setMoving] = useState<any>();
  const file = (path: string, body: unknown) => action.run(async () => {
    setDone("");
    const filed = await api(`/government/${path}`, { body });
    setDone(`Accepted: ${filed.reference}`);
    setMoving(undefined);
    await invoices.reload();
  });
  return (
    <section className="card stack">
      <h2>E-invoices and e-way bills (simulated)</h2>
      {done && <Notice text={done} />}
      {action.error && <Problem text={action.error} />}
      {moving && <form className="row end" onSubmit={action.submit(async (v) => {
        await file("e-way-bill", { sale_id: moving.sale_id, vehicle: v.vehicle, distance_km: Number(v.distance) });
      })}>
        <Field label={`Vehicle carrying ${moving.number}`} name="vehicle" required />
        <Field label="Distance in km" name="distance" type="number" min={1} max={4000} required />
        <button disabled={action.busy}>Get e-way bill</button>
      </form>}
      <DataTable caption="Invoices to report" rows={invoices.data} error={invoices.error} columns={[
        { key: "number", header: "Invoice" }, { key: "buyer", header: "Buyer" },
        { key: "e_invoice", header: "E-invoice", render: (i: any) => i.e_invoice ? `${i.e_invoice.slice(0, 16)}…`
          : can("taxes.edit") && <button type="button" className="secondary" aria-label={`Send ${i.number}`}
            onClick={() => file("e-invoice", { sale_id: i.sale_id })}>Send</button> },
        { key: "e_way_bill", header: "E-way bill", render: (i: any) => i.e_way_bill
          ?? (can("taxes.edit") && <button type="button" className="secondary" aria-label={`E-way bill for ${i.number}`}
            onClick={() => setMoving(i)}>Add</button>) },
      ]} />
    </section>
  );
}
