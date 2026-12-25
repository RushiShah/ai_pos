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
import { productLabel } from "../products/ProductDialog";
import type { Shared } from "./Levels";

export function Transfers({ places, stocked }: Shared) {
  const { can } = useSession();
  const rows = useData<any[]>("/stock/transfers");
  const action = useAction();
  const [creating, setCreating] = useState(false);
  const [receiving, setReceiving] = useState<any>();
  const act = (t: any, what: string) => action.run(async () => {
    await api(`/stock/transfers/${t.id}/${what}`, { body: {} });
    await rows.reload();
  });
  const button = (label: string, t: any, onClick: () => void) =>
    <button type="button" className="secondary" aria-label={`${label} ${t.number}`} onClick={onClick}>{label}</button>;
  return (
    <>
      {can("inventory.create") && places.length > 1 &&
        <button type="button" onClick={() => setCreating(true)}>New transfer</button>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Transfers" rows={rows.data} error={rows.error} columns={[
        { key: "number", header: "Number" }, { key: "from", header: "From" }, { key: "to", header: "To" },
        { key: "lines", header: "Goods", render: (t: any) => t.lines.map((l: any) =>
          `${l.quantity} × ${l.name}${l.received !== null && l.received !== l.quantity ? ` (${l.received} arrived)` : ""}`)
          .join(", ") },
        { key: "status", header: "Status" },
        { key: "id", header: "", render: (t: any) => can("inventory.edit") && <span className="row">
          {t.status === "requested" && button("Dispatch", t, () => void act(t, "dispatch"))}
          {t.status === "requested" && button("Cancel", t, () => void act(t, "cancel"))}
          {t.status === "dispatched" && button("Receive", t, () => setReceiving(t))}
        </span> },
      ]} />
      {creating && (
        <FormDialog title="New transfer" onClose={() => setCreating(false)} onSubmit={async (v, form) => {
          const quantities = form.getAll("quantity");
          await api("/stock/transfers", { body: {
            from_warehouse_id: v.from, to_warehouse_id: v.to, note: v.note,
            lines: form.getAll("product").map((product_id, i) => ({ product_id, quantity: quantities[i] })),
          } });
          await rows.reload();
        }}>
          <Select label="From" name="from" options={places} />
          <Select label="To" name="to" options={places} defaultValue={places[1]?.[0]} />
          <Lines start={[{}]} render={(n) => <>
            <Select label={`Product ${n}`} name="product" options={stocked.map((p) => [p.id, productLabel(p)])} />
            <Field label={`Quantity ${n}`} name="quantity" inputMode="decimal" required />
          </>} />
          <Field label="Note" name="note" />
        </FormDialog>
      )}
      {receiving && (
        <FormDialog title={`Receive ${receiving.number}`} submitLabel="Receive" onClose={() => setReceiving(undefined)}
          onSubmit={async (_, form) => {
            const quantities = form.getAll("quantity");
            await api(`/stock/transfers/${receiving.id}/receive`, { body: {
              lines: receiving.lines.map((l: any, i: number) => ({ product_id: l.product_id, quantity: quantities[i] })),
            } });
            await rows.reload();
          }}>
          {receiving.lines.map((l: any) => <Field key={l.product_id} label={`Arrived: ${l.name}`} name="quantity"
            inputMode="decimal" defaultValue={l.quantity} required />)}
        </FormDialog>
      )}
    </>
  );
}
