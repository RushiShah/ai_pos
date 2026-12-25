"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { api } from "@/lib/api";
import { useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

export type Shared = { places: [string, string][]; stocked: any[] };

export function Levels({ places, stocked }: Shared) {
  const { can } = useSession();
  const [warehouse, setWarehouse] = useState("");
  const filter = warehouse ? `?warehouse_id=${warehouse}` : "";
  const levels = useData<any[]>(`/stock/levels${filter}`);
  const suggestions = useData<any[]>(`/stock/suggestions${filter}`);
  const movements = useData<any[]>(`/stock/movements${filter}`);
  const [recording, setRecording] = useState(false);
  const [rule, setRule] = useState<any>();
  const [chosen, setChosen] = useState("");
  const [kind, setKind] = useState("receive");
  const product = stocked.find((p) => p.id === chosen) ?? stocked[0];
  const place = (id: string) => places.find(([w]) => w === id)?.[1] ?? "";
  const reload = () => Promise.all([levels.reload(), suggestions.reload(), movements.reload()]);
  const rows = (data?: any[]) => data?.map((r) => ({ ...r, id: `${r.product_id}${r.warehouse_id}` }));

  return (
    <>
      <div className="row spread">
        <Select label="Show warehouse" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}
          options={[["", "All"], ...places]} />
        {can("inventory.create") && !!stocked.length &&
          <button type="button" onClick={() => setRecording(true)}>Record movement</button>}
      </div>
      {!!suggestions.data?.length && <section className="card stack">
        <h2>Needs reordering</h2>
        <DataTable caption="Needs reordering" rows={rows(suggestions.data)} columns={[
          { key: "name", header: "Product" }, { key: "warehouse", header: "Warehouse" },
          { key: "available", header: "Available" }, { key: "incoming", header: "Incoming" },
          { key: "suggested", header: "Suggested order" }]} />
      </section>}
      <section className="card stack">
        <h2>On hand</h2>
        <DataTable caption="On hand" error={levels.error} rows={rows(levels.data)} columns={[
          { key: "name", header: "Product" }, { key: "sku", header: "SKU" }, { key: "warehouse", header: "Warehouse" },
          { key: "on_hand", header: "On hand" }, { key: "reserved", header: "Reserved" },
          { key: "available", header: "Available" }, { key: "incoming", header: "Incoming" },
          { key: "bin", header: "Bin" },
          { key: "id", header: "", render: (r: any) => can("inventory.edit") && <button type="button" className="secondary"
            aria-label={`Reorder settings for ${r.name} in ${r.warehouse}`} onClick={() => setRule(r)}>Reorder</button> },
        ]} />
      </section>
      <section className="card stack">
        <h2>Movements</h2>
        <DataTable caption="Movements" error={movements.error}
          rows={movements.data?.map((m) => ({ ...m, place: place(m.warehouse_id), when: new Date(m.at).toLocaleString() }))}
          columns={[{ key: "when", header: "When" }, { key: "name", header: "Product" }, { key: "place", header: "Warehouse" },
            { key: "kind", header: "What" }, { key: "quantity", header: "Change" }, { key: "reason", header: "Reason" }]} />
      </section>
      {recording && product && (
        <FormDialog title="Record movement" onClose={() => setRecording(false)} onSubmit={async (v) => {
          const serials = (v.serials ?? "").split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
          await api("/stock/movements", { body: {
            product_id: product.id, warehouse_id: v.warehouse_id, kind: v.kind, quantity: v.quantity, reason: v.reason,
            unit_cost: v.unit_cost || null, batch: v.batch || null, expiry: v.expiry || null,
            serials: serials.length ? serials : null,
          } });
          await reload();
        }}>
          <Select label="Product" value={product.id} options={stocked.map((p) => [p.id, productLabel(p)])}
            onChange={(e) => setChosen(e.target.value)} />
          <Select label="Warehouse" name="warehouse_id" options={places} />
          <Select label="What happened" name="kind" value={kind} onChange={(e) => setKind(e.target.value)}
            options={[["receive", "Received"], ["adjust", "Correction (+ or -)"], ["damage", "Damaged"],
              ["write_off", "Written off"]]} />
          <Field label="Quantity" name="quantity" inputMode="decimal" required />
          {kind === "receive" && <Field label="Cost of one" name="unit_cost" inputMode="decimal" />}
          {product.tracking === "batch" && <>
            <Field label="Batch" name="batch" maxLength={100} />
            {kind === "receive" && <Field label="Expiry date" name="expiry" type="date" />}
          </>}
          {product.tracking === "serial" && <TextArea label="Serial numbers" name="serials" required
            hint="One per line" />}
          <Field label="Reason" name="reason" required />
        </FormDialog>
      )}
      {rule && (
        <FormDialog title={`Reordering ${rule.name} in ${rule.warehouse}`} onClose={() => setRule(undefined)}
          onSubmit={async (v) => {
            await api("/stock/reorder", { method: "PUT",
              body: { ...v, product_id: rule.product_id, warehouse_id: rule.warehouse_id } });
            await reload();
          }}>
          <Field label="Reorder when at or below" name="reorder_point" inputMode="decimal"
            defaultValue={rule.reorder_point ?? "0"} required />
          <Field label="Quantity to order" name="reorder_quantity" inputMode="decimal"
            defaultValue={rule.reorder_quantity ?? "0"} required />
          <Field label="Safety stock" name="safety_stock" inputMode="decimal" defaultValue={rule.safety_stock ?? "0"} required />
          <Field label="Bin or shelf" name="bin" maxLength={50} defaultValue={rule.bin} />
        </FormDialog>
      )}
    </>
  );
}
