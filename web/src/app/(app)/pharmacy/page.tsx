"use client";
import { useState } from "react";
import { Tabs } from "@/components/Branch";
import { Period } from "@/components/Period";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Pharmacy() {
  const [tab, setTab] = useState("restricted");
  return (
    <>
      <h1>{t("nav.pharmacy")}</h1>
      <p>These records help you follow your local rules. They do not by themselves meet any country's pharmacy law.</p>
      <Tabs label="Pharmacy sections" value={tab} onChange={setTab}
        tabs={[["restricted", "Restricted items"], ["recalls", "Recalls"], ["register", "Register"]]} />
      {tab === "restricted" && <Restricted />}
      {tab === "recalls" && <Recalls />}
      {tab === "register" && <Register />}
    </>
  );
}

function Restricted() {
  const { can } = useSession();
  const rows = useData<any[]>("/pharmacy/restrictions");
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  return (
    <section className="card stack">
      <DataTable caption="Restricted items" rows={rows.data?.map((r) => ({ ...r, id: r.product_id }))} error={rows.error}
        columns={[
          { key: "name", header: t("common.name") },
          { key: "min_age", header: "Minimum age", render: (r: any) => r.min_age || "" },
          { key: "prescription_required", header: "Prescription", render: (r: any) => r.prescription_required ? "Required" : "" },
          { key: "act", header: "Actions", render: (r: any) => can("products.edit") &&
            <button type="button" className="secondary" onClick={() => action.run(async () => {
              await api(`/pharmacy/restrictions/${r.product_id}`, { method: "DELETE" });
              await rows.reload();
            })}>Lift</button> },
        ]} />
      {can("products.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api(`/pharmacy/restrictions/${v.product}`, { method: "PUT",
          body: { min_age: Number(v.age || 0), prescription_required: !!v.prescription } });
        await rows.reload();
      })}>
        <Select label="Product" name="product" required options={[["", "Choose"],
          ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
        <Field label="Minimum age" name="age" type="number" min={0} max={99} />
        <label className="row"><input type="checkbox" name="prescription" /> Needs a prescription</label>
        <button disabled={action.busy}>Restrict</button>
      </form>}
      {action.error && <Problem text={action.error} />}
    </section>
  );
}

function Recalls() {
  const { can } = useSession();
  const rows = useData<any[]>("/pharmacy/recalls");
  const batches = useData<any[]>("/stock/batches");
  const action = useAction();
  return (
    <section className="card stack">
      {can("inventory.approve") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/pharmacy/recalls", { body: { batch_id: v.batch, reason: v.reason } });
        await Promise.all([rows.reload(), batches.reload()]);
      })}>
        <Select label="Batch" name="batch" required options={[["", "Choose"],
          ...(batches.data ?? []).map((b): [string, string] => [b.id, `${b.name} · ${b.code} · ${b.on_hand}`])]} />
        <Field label="Reason for the recall" name="reason" required maxLength={200} />
        <button disabled={action.busy}>Recall batch</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Recalls" rows={rows.data} error={rows.error} columns={[
        { key: "product", header: "Product" }, { key: "code", header: "Batch" }, { key: "reason", header: "Reason" },
        { key: "sales", header: "Sales affected" }, { key: "by", header: "By" },
        { key: "closed_at", header: "Closed", render: (r: any) => r.closed_at ? new Date(r.closed_at).toLocaleDateString()
          : can("inventory.approve") && <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/pharmacy/recalls/${r.id}/close`, { method: "POST" });
            await rows.reload();
          })}>Close</button> },
      ]} />
      <p>Who bought a batch is listed under Stock, Batches, Trace.</p>
    </section>
  );
}

function Register() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: daysAgo(30), end: day() });
  const query = `start=${range.start}&end=${range.end}`;
  const rows = useData<any[]>(`/pharmacy/register?${query}`);
  return (
    <section className="card stack">
      <Period value={range} onChange={setRange} />
      {can("sales.export") && <p><a href={`/api/v1/pharmacy/register?${query}&format=csv`} download>Download register (CSV)</a></p>}
      <DataTable caption="Restricted sales" rows={rows.data?.map((r, id) => ({ ...r, id }))} error={rows.error} columns={[
        { key: "sold_at", header: "When", render: (r: any) => new Date(r.sold_at).toLocaleString() },
        { key: "number", header: "Sale" }, { key: "product", header: "Item" }, { key: "quantity", header: "Quantity" },
        { key: "customer", header: "Customer" }, { key: "reference", header: "Reference" },
        { key: "confirmed_by", header: "Checked by" }, { key: "cashier", header: "Cashier" },
      ]} />
    </section>
  );
}
