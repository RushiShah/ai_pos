"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Lines } from "@/components/ui/Lines";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";
import { GoodsFields, goodsLines, options } from "./GoodsFields";
import type { Shared } from "./page";

export function Orders({ suppliers, warehouses, products }: Shared) {
  const { can } = useSession();
  const orders = useData<any[]>("/purchase-orders");
  const receipts = useData<any[]>("/goods-receipts");
  const action = useAction();
  const [creating, setCreating] = useState<"order" | "suggested" | "direct">();
  const [receiving, setReceiving] = useState<any>();
  const reload = () => Promise.all([orders.reload(), receipts.reload()]);
  const act = (o: any, what: string) => action.run(async () => {
    await api(`/purchase-orders/${o.id}/${what}`, { body: {} });
    await reload();
  });
  const button = (label: string, o: any, onClick: () => void) =>
    <button type="button" className="secondary" aria-label={`${label} ${o.number}`} onClick={onClick}>{label}</button>;
  const ready = !!suppliers.length && !!products.length;
  const places = <>
    <Select label="Supplier" name="supplier_id" options={options(suppliers)} />
    <Select label="Deliver to" name="warehouse_id" options={options(warehouses)} />
  </>;

  return (
    <>
      {!ready && <p>Add a supplier and a stocked product to start ordering.</p>}
      <div className="row">
        {ready && can("purchasing.create") && <>
          <button type="button" onClick={() => setCreating("order")}>New order</button>
          <button type="button" className="secondary" onClick={() => setCreating("suggested")}>Order what is low</button>
        </>}
        {ready && can("inventory.create") &&
          <button type="button" className="secondary" onClick={() => setCreating("direct")}>Receive without an order</button>}
      </div>
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Purchase orders" rows={orders.data} error={orders.error} columns={[
        { key: "number", header: "Order" }, { key: "supplier", header: "Supplier" },
        { key: "lines", header: "Goods", render: (o: any) =>
          o.lines.map((l: any) => `${l.quantity} × ${l.name} (${l.received} in)`).join(", ") },
        { key: "total", header: "Total" }, { key: "expected_on", header: "Expected" }, { key: "status", header: "Status" },
        { key: "id", header: "", render: (o: any) => <span className="row">
          {o.status === "requested" && can("purchasing.approve") && button("Approve", o, () => void act(o, "approve"))}
          {["approved", "part_received"].includes(o.status) && can("inventory.create") &&
            button("Receive", o, () => setReceiving(o))}
          {["requested", "approved", "part_received"].includes(o.status) && can("purchasing.approve") &&
            button("Cancel", o, () => void act(o, "cancel"))}
        </span> },
      ]} />
      <section className="card stack">
        <h2>Goods received</h2>
        <DataTable caption="Goods received" rows={receipts.data} error={receipts.error} columns={[
          { key: "number", header: "Note" }, { key: "supplier", header: "Supplier" }, { key: "order", header: "Order" },
          { key: "warehouse", header: "Warehouse" },
          { key: "lines", header: "Goods", render: (g: any) => g.lines.map((l: any) => `${l.quantity} × ${l.name}`).join(", ") },
          { key: "at", header: "When", render: (g: any) => new Date(g.at).toLocaleString() },
        ]} />
      </section>
      {creating === "order" && (
        <FormDialog title="New order" onClose={() => setCreating(undefined)} onSubmit={async (v, form) => {
          await api("/purchase-orders", { body: {
            supplier_id: v.supplier_id, warehouse_id: v.warehouse_id, note: v.note, expected_on: v.expected_on || null,
            lines: goodsLines(form),
          } });
          await reload();
        }}>
          {places}
          <Lines start={[{}]} render={(n, value) => <GoodsFields n={n} value={value} products={products} />} />
          <Field label="Expected on" name="expected_on" type="date" />
          <Field label="Note" name="note" />
        </FormDialog>
      )}
      {creating === "suggested" && (
        <FormDialog title="Order what is low" submitLabel="Create order" onClose={() => setCreating(undefined)}
          onSubmit={async (v) => {
            await api("/purchase-orders/from-suggestions", { body: v });
            await reload();
          }}>
          {places}
        </FormDialog>
      )}
      {(creating === "direct" || receiving) && (
        <FormDialog title={receiving ? `Receive ${receiving.number}` : "Receive goods"} submitLabel="Receive"
          onClose={() => { setCreating(undefined); setReceiving(undefined); }} onSubmit={async (v, form) => {
            await api("/goods-receipts", { body: {
              supplier_id: receiving?.supplier_id ?? v.supplier_id,
              warehouse_id: receiving?.warehouse_id ?? v.warehouse_id,
              order_id: receiving?.id ?? null, note: v.note, lines: goodsLines(form),
            } });
            await reload();
          }}>
          {!receiving && places}
          <Lines start={receiving ? receiving.lines.filter((l: any) => Number(l.quantity) > Number(l.received))
            .map((l: any) => ({ product_id: l.product_id, unit_cost: l.unit_cost,
              quantity: String(Math.round((Number(l.quantity) - Number(l.received)) * 1000) / 1000) })) : [{}]}
            render={(n, value) => <GoodsFields n={n} value={value} products={products} receiving />} />
          <Field label="Note" name="note" />
        </FormDialog>
      )}
    </>
  );
}
