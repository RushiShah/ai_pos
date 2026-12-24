"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

export default function Stock() {
  const { can } = useSession();
  const warehouses = useData<any[]>("/warehouses");
  const [warehouse, setWarehouse] = useState("");
  const filter = warehouse ? `?warehouse_id=${warehouse}` : "";
  const balances = useData<any[]>(`/stock/balances${filter}`);
  const movements = useData<any[]>(`/stock/movements${filter}`);
  const products = useData<any[]>("/products?limit=1000");
  const [recording, setRecording] = useState(false);
  const place = (id: string) => warehouses.data?.find((w) => w.id === id)?.name ?? "";
  const places: [string, string][] = (warehouses.data ?? []).map((w) => [w.id, w.name]);
  const stocked = (products.data ?? []).filter((p) => p.track_stock && !p.has_variants);

  return (
    <>
      <div className="row spread">
        <h1>{t("nav.stock")}</h1>
        {can("inventory.create") && !!stocked.length &&
          <button type="button" onClick={() => setRecording(true)}>Record movement</button>}
      </div>
      <Select label="Show warehouse" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}
        options={[["", "All"], ...places]} />
      <section className="card stack">
        <h2>On hand</h2>
        <DataTable caption="On hand" error={balances.error}
          rows={balances.data?.map((b) => ({ ...b, id: `${b.product_id}${b.warehouse_id}`, place: place(b.warehouse_id) }))}
          columns={[{ key: "name", header: "Product" }, { key: "sku", header: "SKU" },
            { key: "place", header: "Warehouse" }, { key: "quantity", header: "Quantity" }]} />
      </section>
      <section className="card stack">
        <h2>Movements</h2>
        <DataTable caption="Movements" error={movements.error}
          rows={movements.data?.map((m) => ({ ...m, place: place(m.warehouse_id), when: new Date(m.at).toLocaleString() }))}
          columns={[{ key: "when", header: "When" }, { key: "name", header: "Product" }, { key: "place", header: "Warehouse" },
            { key: "kind", header: "What" }, { key: "quantity", header: "Change" }, { key: "reason", header: "Reason" }]} />
      </section>
      {recording && (
        <FormDialog title="Record movement" onClose={() => setRecording(false)} onSubmit={async (v) => {
          await api("/stock/movements", { body: v });
          await Promise.all([balances.reload(), movements.reload()]);
        }}>
          <Select label="Product" name="product_id" options={stocked.map((p) => [p.id, productLabel(p)])} />
          <Select label="Warehouse" name="warehouse_id" options={places} />
          <Select label="What happened" name="kind" options={[["receive", "Received"], ["adjust", "Correction (+ or -)"],
            ["damage", "Damaged"], ["write_off", "Written off"]]} />
          <Field label="Quantity" name="quantity" inputMode="decimal" required />
          <Field label="Reason" name="reason" required />
        </FormDialog>
      )}
    </>
  );
}
