"use client";
import { CsvPanel } from "@/components/ui/CsvPanel";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Lines } from "@/components/ui/Lines";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";
import { PortalLinks } from "@/components/PortalLinks";
import { Consignment } from "./Consignment";
import { productLabel } from "../products/ProductDialog";
import { GoodsFields, goodsLines, options } from "./GoodsFields";
import type { Shared } from "./page";

const PAID_BY: [string, string][] = [["bank", "Bank"], ["cash", "Cash"], ["card", "Card"], ["cheque", "Cheque"],
  ["other", "Other"]];

function Detail({ id, products, warehouses, onClose, onChange }:
  { id: string; products: any[]; warehouses: any[]; onClose: () => void; onChange: () => Promise<unknown> }) {
  const { can } = useSession();
  const supplier = useData(`/suppliers/${id}`);
  const action = useAction();
  const [done, setDone] = useState("");
  const [returning, setReturning] = useState(false);
  const s = supplier.data;
  const refresh = () => Promise.all([supplier.reload(), onChange()]);
  const percent = (v: number | null) => (v === null ? "none yet" : `${v}%`);
  return (
    <Dialog title={s?.name ?? "Supplier"} onClose={onClose} drawer>
      {supplier.error && <Problem text={supplier.error} />}
      {!s ? <Loading /> : <div className="stack">
        <p><strong>Owed {s.balance}</strong>{Number(s.overdue) > 0 && `, of which ${s.overdue} is overdue`}</p>
        <p>Orders {s.performance.orders} · on time {percent(s.performance.on_time_percent)} · filled{" "}
          {percent(s.performance.fill_percent)}{s.performance.lead_days !== null && ` · about ${s.performance.lead_days} days to deliver`}</p>
        <h3>Statement</h3>
        <ul aria-label="Statement">{s.statement.map((e: any, i: number) =>
          <li key={i}>{e.on} {e.kind} {e.reference} {e.amount}</li>)}</ul>
        {can("purchasing.approve") && <form className="stack" onSubmit={action.submit(async (v) => {
          await api("/supplier-payments", { body: { ...v, supplier_id: id } });
          setDone("Payment recorded");
          await refresh();
        })}>
          <h3>Record a payment</h3>
          <Field label="Amount paid" name="amount" inputMode="decimal" required />
          <Select label="Paid by" name="method" options={PAID_BY} />
          <Field label="Payment date" name="paid_on" type="date" required />
          <Field label="Reference" name="reference" />
          <button disabled={action.busy}>Record payment</button>
        </form>}
        {done && <Notice text={done} />}
        <h3>What they sell us</h3>
        <ul aria-label="Supplier prices">{s.products.map((p: any) =>
          <li key={p.product_id}>{p.name} {p.price}{p.sku && ` (${p.sku})`}, {p.lead_days} days</li>)}</ul>
        {can("suppliers.edit") && !!products.length && <form className="stack" onSubmit={action.submit(async (v) => {
          await api(`/suppliers/${id}/products`, { method: "PUT", body: { ...v, lead_days: Number(v.lead_days || 0) } });
          await supplier.reload();
        })}>
          <Select label="Product" name="product_id" options={products.map((p) => [p.id, productLabel(p)])} />
          <Field label="Their code" name="sku" />
          <Field label="Their price" name="price" inputMode="decimal" required />
          <Field label="Days to deliver" name="lead_days" type="number" min={0} />
          <button disabled={action.busy}>Save price</button>
        </form>}
        {s.prices.length > 0 && <>
          <h3>Cost history</h3>
          <ul aria-label="Cost history">{s.prices.map((p: any, i: number) =>
            <li key={i}>{p.on} {p.name}: {p.quantity} at {p.unit_cost} ({p.receipt})</li>)}</ul>
        </>}
        {can("inventory.edit") && !!products.length &&
          <button type="button" className="secondary" onClick={() => setReturning(true)}>Return goods</button>}
        {can("purchasing.view") && <Consignment supplierId={id} products={products} onChange={refresh} />}
        {can("suppliers.edit") && <PortalLinks kind="supplier" subjectId={id} />}
        {action.error && <Problem text={action.error} />}
      </div>}
      {returning && (
        <FormDialog title="Return goods" submitLabel="Send back" onClose={() => setReturning(false)}
          onSubmit={async (v, form) => {
            await api("/purchase-returns", { body: {
              supplier_id: id, warehouse_id: v.warehouse_id, reason: v.reason, lines: goodsLines(form),
            } });
            await refresh();
          }}>
          <Select label="From warehouse" name="warehouse_id" options={options(warehouses)} />
          <Lines start={[{}]} render={(n, value) => <GoodsFields n={n} value={value} products={products} />} />
          <Field label="Why" name="reason" required />
        </FormDialog>
      )}
    </Dialog>
  );
}

export function Suppliers({ suppliers, products, warehouses, reloadSuppliers }: Shared) {
  const { can } = useSession();
  const [editing, setEditing] = useState<any>();
  const [open, setOpen] = useState<string>();
  return (
    <>
      {can("suppliers.create") && <button type="button" onClick={() => setEditing({})}>Add supplier</button>}
      <DataTable caption="Suppliers" rows={suppliers} columns={[
        { key: "name", header: "Supplier" }, { key: "contact", header: "Contact" }, { key: "phone", header: "Phone" },
        { key: "terms_days", header: "Days to pay" }, { key: "balance", header: "Owed" }, { key: "overdue", header: "Overdue" },
        { key: "id", header: "", render: (s: any) => <span className="row">
          <button type="button" className="secondary" aria-label={`View ${s.name}`} onClick={() => setOpen(s.id)}>View</button>
          {can("suppliers.edit") && <button type="button" className="secondary" aria-label={`Edit ${s.name}`}
            onClick={() => setEditing(s)}>Edit</button>}
        </span> },
      ]} />
      {can("suppliers.view") && <CsvPanel kind="suppliers" canImport={can("suppliers.create") && can("suppliers.edit")}
        onDone={reloadSuppliers} />}
      {editing && (
        <FormDialog title={editing.id ? `Edit ${editing.name}` : "Add supplier"} onClose={() => setEditing(undefined)}
          onSubmit={async (v) => {
            await api(editing.id ? `/suppliers/${editing.id}` : "/suppliers",
              { method: editing.id ? "PUT" : "POST", body: { ...v, terms_days: Number(v.terms_days || 0) } });
            await reloadSuppliers();
          }}>
          <Field label="Name" name="name" defaultValue={editing.name} required />
          <Field label="Contact person" name="contact" defaultValue={editing.contact} />
          <Field label="Email" name="email" defaultValue={editing.email} />
          <Field label="Phone" name="phone" defaultValue={editing.phone} />
          <Field label="Address" name="address" defaultValue={editing.address} />
          <Field label="Tax number" name="tax_number" defaultValue={editing.tax_number} />
          <Field label="Days to pay" name="terms_days" type="number" min={0} defaultValue={editing.terms_days ?? 0} />
          <Field label="Payment details" name="payment_details" defaultValue={editing.payment_details} />
        </FormDialog>
      )}
      {open && <Detail id={open} products={products} warehouses={warehouses} onClose={() => setOpen(undefined)}
        onChange={reloadSuppliers} />}
    </>
  );
}
