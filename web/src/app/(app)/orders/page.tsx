"use client";
import { useEffect, useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const NEXT: Record<string, [string, string][]> = {
  placed: [["picking", "Start picking"]], picking: [["ready", "Ready"]], ready: [], shipped: [["delivered", "Delivered"]],
};
const next = (o: any): [string, string][] => o.test ? [] : o.status === "ready"
  ? [o.fulfilment === "collect" ? ["collected", "Collected"] : ["shipped", "Ship"]] : NEXT[o.status] ?? [];

export default function Orders() {
  const { can } = useSession();
  const [status, setStatus] = useState("");
  const rows = useData<any[]>(`/orders${status && `?status=${status}`}`);
  const channels = useData<any[]>("/channels");
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  const [how, setHow] = useState("collect");
  // orders arrive from outside while the screen is open
  useEffect(() => {
    const timer = setInterval(() => void rows.reload(), 20000);
    return () => clearInterval(timer);
  }, [rows.reload]);

  const move = (o: any, to: string) => action.run(async () => {
    const extra = to === "shipped" ? { carrier: "Courier (simulated)", tracking: `SIM-${o.number}` } : {};
    await api(`/orders/${o.id}/status`, { body: { status: to, ...extra } });
    await rows.reload();
  });

  return (
    <>
      <h1>{t("nav.orders")}</h1>
      <section className="card stack">
        <Select label="Show" value={status} onChange={(e) => setStatus(e.target.value)} options={[["", "All orders"],
          ["placed", "New"], ["picking", "Being picked"], ["ready", "Ready"], ["shipped", "Shipped"]]} />
        {action.error && <Problem text={action.error} />}
        <DataTable caption="Online orders" rows={rows.data} error={rows.error} columns={[
          { key: "number", header: "Order", render: (o: any) => <>{o.number}{o.test && " (test)"}</> },
          { key: "channel", header: "Channel" }, { key: "customer", header: "Customer" },
          { key: "lines", header: "Items", render: (o: any) => o.lines.map((l: any) => `${l.quantity} × ${l.name}`).join(", ") },
          { key: "total", header: "Total", render: (o: any) => `${o.total} · ${o.payment}` },
          { key: "branch", header: "From", render: (o: any) => `${o.branch}${o.short ? " · short of stock" : ""}` },
          { key: "status", header: "Status", render: (o: any) => `${o.status} · ${o.fulfilment}${o.tracking ? ` · ${o.tracking}` : ""}` },
          { key: "act", header: "Actions", render: (o: any) => <span className="row">
            {next(o).map(([to, label]) => <button key={to} type="button" className="secondary" disabled={action.busy}
              onClick={() => move(o, to)}>{label}</button>)}
            {!o.test && ["placed", "picking", "ready"].includes(o.status) && can("sales.refund") &&
              <button type="button" className="secondary" onClick={() => move(o, "cancelled")}>Cancel order</button>}
          </span> },
        ]} />
      </section>

      <section className="card stack">
        <h2>Enter an order</h2>
        <form className="row end" onSubmit={action.submit(async (v) => {
          await api("/orders", { body: { channel_id: v.channel, fulfilment: how, address: v.address ?? "",
            paid: !!v.paid, customer: { name: v.name, phone: v.phone, email: v.email },
            lines: [{ product_id: v.product, quantity: v.quantity }] } });
          await rows.reload();
        })}>
          <Select label="Channel" name="channel" required options={(channels.data ?? []).filter((c) => c.active)
            .map((c): [string, string] => [c.id, c.name])} />
          <Field label="Customer name" name="name" required maxLength={200} />
          <Field label="Phone" name="phone" maxLength={50} />
          <Field label="Email" name="email" type="email" maxLength={200} />
          <Select label="Product" name="product" required options={[["", "Choose"],
            ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
          <Field label="Quantity" name="quantity" inputMode="decimal" defaultValue="1" required />
          <Select label="Fulfilment" value={how} onChange={(e) => setHow(e.target.value)}
            options={[["collect", "Click and collect"], ["ship", "Ship from store"], ["delivery", "Local delivery"]]} />
          {how !== "collect" && <Field label="Delivery address" name="address" required maxLength={500} />}
          <label className="row"><input type="checkbox" name="paid" /> Already paid</label>
          <button disabled={action.busy || !channels.data?.length}>Place order</button>
        </form>
        {channels.data?.length === 0 && <p>Add a sales channel first.</p>}
      </section>

      <section className="card stack">
        <h2>Sales channels</h2>
        <p>A channel with a customer group uses that group's price list.</p>
        <ul aria-label="Channels">{channels.data?.map((c) => <li key={c.id} className="row">
          {c.name} · {c.kind}{c.price_group && ` · prices: ${c.price_group}`} · {c.active ? "on" : "off"}
          {can("settings.edit") && <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/channels/${c.id}/toggle`, { method: "POST" });
            await channels.reload();
          })}>{c.active ? "Switch off" : "Switch on"} {c.name}</button>}
        </li>)}</ul>
        {can("settings.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
          await api("/channels", { body: { name: v.name, kind: v.kind, price_group: v.group || null } });
          await channels.reload();
        })}>
          <Field label="Channel name" name="name" required maxLength={200} />
          <Select label="Type" name="kind" options={[["online", "Online shop"], ["marketplace", "Marketplace"],
            ["phone", "Phone orders"]]} />
          <Field label="Customer group for prices" name="group" maxLength={50} />
          <button className="secondary" disabled={action.busy}>Add channel</button>
        </form>}
      </section>
    </>
  );
}
