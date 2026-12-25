"use client";
import { useState } from "react";
import { Tabs, useBranch } from "@/components/Branch";
import { CustomerPick, StaffPick } from "@/components/Pickers";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const words = (s: string) => s.replace(/_/g, " ");

export default function Wholesale() {
  const { branchId, picker } = useBranch();
  const [tab, setTab] = useState("orders");
  return (
    <>
      <h1>{t("nav.wholesale")}</h1>
      {picker}
      <Tabs label="Wholesale sections" value={tab} onChange={setTab}
        tabs={[["orders", "Orders"], ["accounts", "Accounts"], ["minimums", "Minimum orders"]]} />
      {branchId && tab === "orders" && <Orders key={branchId} branchId={branchId} />}
      {tab === "accounts" && <Accounts />}
      {tab === "minimums" && <Minimums />}
    </>
  );
}

function Orders({ branchId }: { branchId: string }) {
  const rows = useData<any[]>(`/wholesale/orders?branch_id=${branchId}`);
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  const [lines, setLines] = useState<{ product_id: string; name: string; quantity: string }[]>([]);
  const [line, setLine] = useState({ product_id: "", quantity: "1" });
  const [errors, setErrors] = useState<string[]>([]);
  const [open, setOpen] = useState("");
  return (
    <section className="card stack">
      <h2>New order</h2>
      <div className="row end">
        <Select label="Product" value={line.product_id} onChange={(e) => setLine({ ...line, product_id: e.target.value })}
          options={[["", "Choose"], ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
        <Field label="Quantity" inputMode="decimal" value={line.quantity}
          onChange={(e) => setLine({ ...line, quantity: e.target.value })} />
        <button type="button" className="secondary" disabled={!line.product_id} onClick={() => {
          setLines([...lines, { ...line, name: products.data!.find((p) => p.id === line.product_id)!.name }]);
          setLine({ product_id: "", quantity: "1" });
        }}>Add line</button>
      </div>
      <ul aria-label="Order lines">{lines.map((l, n) => <li key={n} className="row">{l.quantity} × {l.name}
        <button type="button" className="secondary" onClick={() => setLines(lines.filter((_, i) => i !== n))}>
          Remove {l.name}</button></li>)}</ul>
      <form className="row end" onSubmit={action.submit(async (v) => {
        setErrors([]);
        const head = { branch_id: branchId, customer_id: v.customer_id };
        if (v.csv.trim()) {
          const got = await api<any>("/wholesale/orders/import", { body: { ...head, csv: v.csv } });
          if (!got.order) return setErrors(got.errors);
        } else {
          await api("/wholesale/orders", { body: { ...head, salesperson_id: v.rep || null, note: v.note,
            lines: lines.map(({ product_id, quantity }) => ({ product_id, quantity })) } });
        }
        setLines([]);
        await rows.reload();
      })}>
        <CustomerPick />
        <StaffPick label="Sales representative" name="rep" none="Me" />
        <Field label="Note" name="note" maxLength={500} />
        <TextArea label="Or paste an order (columns sku,quantity)" name="csv" />
        <button disabled={action.busy}>Create order</button>
      </form>
      {action.error && <Problem text={action.error} />}
      {errors.map((e) => <Problem key={e} text={e} />)}
      <DataTable caption="Trade orders" rows={rows.data} error={rows.error} columns={[
        { key: "number", header: "Order", render: (o: any) =>
          <button type="button" className="secondary" onClick={() => setOpen(o.id)}>{o.number}</button> },
        { key: "customer", header: "Customer" }, { key: "total", header: "Total" },
        { key: "status", header: "Status", render: (o: any) => words(o.status) },
      ]} />
      {open && <Order id={open} onClose={() => { setOpen(""); void rows.reload(); }} />}
    </section>
  );
}

function Order({ id, onClose }: { id: string; onClose: () => void }) {
  const order = useData<any>(`/wholesale/orders/${id}`);
  const action = useAction();
  const data = order.data;
  const open = data && ["open", "part_delivered"].includes(data.status);
  return (
    <Dialog title={data ? `${data.number} · ${data.customer}` : "Order"} onClose={onClose} drawer>
      {(order.error || action.error) && <Problem text={order.error || action.error} />}
      {data && <div className="stack">
        <p>{words(data.status)} · {data.total} · {data.salesperson}</p>
        <form className="stack" onSubmit={action.submit(async (v) => {
          const lines = data.lines.map((l: any) => ({ id: l.id, quantity: v[l.id] })).filter((l: any) => Number(l.quantity) > 0);
          await api(`/wholesale/orders/${id}/deliver`, { body: { lines } });
          await order.reload();
        })}>
          {data.lines.map((l: any) => (
            <div key={l.id} className="row end">
              <span>{l.quantity} × {l.name} · delivered {l.delivered} · back order {l.backorder}</span>
              {open && Number(l.backorder) > 0 && <Field key={l.backorder} label={`Send now: ${l.name}`} name={l.id}
                inputMode="decimal" defaultValue={l.backorder} />}
            </div>
          ))}
          {open && <button disabled={action.busy}>Deliver and bill</button>}
        </form>
        {open && <button type="button" className="secondary" onClick={() => action.run(async () => {
          await api(`/wholesale/orders/${id}/cancel`, { method: "POST" });
          await order.reload();
        })}>Cancel what is left</button>}
        {data.deliveries.map((d: any) => (
          <section key={d.id} className="stack" aria-label={d.number}>
            <h3>{d.number} · {d.bill.number} {d.bill.total} · {d.payment === "paid" ? "paid" : "waiting at the till"}</h3>
            <pre className="receipt">{d.text}</pre>
          </section>
        ))}
        {data.deliveries.length > 0 && <button type="button" className="secondary no-print" onClick={() => window.print()}>
          Print delivery notes</button>}
      </div>}
    </Dialog>
  );
}

function Accounts() {
  const [customer, setCustomer] = useState("");
  const customers = useData<any[]>("/customers");
  const statement = useData<any>(customer ? `/wholesale/statements/${customer}` : null);
  const action = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <section className="card stack">
      <Select label="Customer account" value={customer} onChange={(e) => { setCustomer(e.target.value); setSaved(false); }}
        options={[["", "Choose"], ...(customers.data ?? []).map((c): [string, string] => [c.id, c.name])]} />
      {(statement.error || action.error) && <Problem text={statement.error || action.error} />}
      {customer && statement.data && <>
        <p>Balance <strong>{statement.data.balance}</strong> · overdue <strong>{statement.data.overdue}</strong></p>
        <form key={customer} className="row end" onSubmit={action.submit(async (v) => {
          await api(`/wholesale/terms/${customer}`, { method: "PUT", body: { terms_days: Number(v.days) } });
          setSaved(true);
          await statement.reload();
        })}>
          <Field label="Days allowed to pay" name="days" type="number" min={0} max={365}
            defaultValue={statement.data.terms_days} required />
          <button disabled={action.busy}>Save terms</button>
        </form>
        {saved && <Notice text="Terms saved" />}
        <pre className="receipt">{statement.data.text}</pre>
        <button type="button" className="secondary no-print" onClick={() => window.print()}>Print statement</button>
      </>}
    </section>
  );
}

function Minimums() {
  const { can } = useSession();
  const rows = useData<any[]>("/wholesale/minimums");
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  return (
    <section className="card stack">
      <DataTable caption="Minimum order quantities" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: "Product" },
        { key: "customer_group", header: "Customer group", render: (m: any) => m.customer_group ?? "All trade orders" },
        { key: "min_quantity", header: "At least" },
      ]} />
      {can("products.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/wholesale/minimums", { method: "PUT", body: { product_id: v.product,
          customer_group: v.group || null, min_quantity: v.quantity } });
        await rows.reload();
      })}>
        <Select label="Product" name="product" required options={[["", "Choose"],
          ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
        <Field label="Customer group (blank for all)" name="group" maxLength={50} />
        <Field label="Smallest quantity" name="quantity" inputMode="decimal" required />
        <button disabled={action.busy}>Save minimum</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <p>Trade prices and quantity breaks are set under Price lists, for the customer's group.</p>
    </section>
  );
}
