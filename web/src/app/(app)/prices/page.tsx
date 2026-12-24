"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Lines } from "@/components/ui/Lines";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

export default function Prices() {
  const { can, canEverywhere } = useSession();
  const lists = useData<any[]>("/price-lists");
  const products = useData<any[]>("/products?limit=1000");
  const branches = useData<any[]>(can("branches.view") ? "/branches" : null);
  const [adding, setAdding] = useState(false);
  const [pricing, setPricing] = useState<any>();
  const when = (v: string | null) => (v ? new Date(v).toLocaleDateString() : "Always");

  return (
    <>
      <div className="row spread">
        <h1>{t("nav.prices")}</h1>
        {canEverywhere("products.edit") && <button type="button" onClick={() => setAdding(true)}>Add price list</button>}
      </div>
      <p>A customer group price beats a branch price, which beats a general one. Otherwise the product price applies.</p>
      <section className="card">
        <DataTable caption={t("nav.prices")} rows={lists.data} error={lists.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "customer_group", header: "Customer group" },
          { key: "branch_id", header: "Branch", render: (l) => branches.data?.find((b) => b.id === l.branch_id)?.name ?? "All" },
          { key: "starts_at", header: "From", render: (l) => when(l.starts_at) },
          { key: "ends_at", header: "Until", render: (l) => (l.ends_at ? when(l.ends_at) : "No end") },
          { key: "prices", header: "Prices", render: (l) => `${l.prices.length} price${l.prices.length === 1 ? "" : "s"}` },
          ...(canEverywhere("products.edit") ? [{ key: "actions", header: t("common.actions"), render: (l: any) => (
            <button type="button" className="secondary" aria-label={`Set prices for ${l.name}`}
              onClick={() => setPricing(l)}>Set prices</button>
          ) }] : []),
        ]} />
      </section>
      {adding && (
        <FormDialog title="Add price list" onClose={() => setAdding(false)} onSubmit={async (v) => {
          const at = (day: string) => (day ? new Date(`${day}T00:00:00`).toISOString() : null);
          await api("/price-lists", { body: { name: v.name, branch_id: v.branch_id || null,
            customer_group: v.customer_group || null, starts_at: at(v.starts), ends_at: at(v.ends) } });
          await lists.reload();
        }}>
          <Field label={t("common.name")} name="name" required />
          <Field label="Customer group" name="customer_group" hint="Leave empty for everyone" />
          <Select label="Branch" name="branch_id" options={[["", "All branches"],
            ...(branches.data ?? []).map((b): [string, string] => [b.id, b.name])]} />
          <Field label="Starts on" name="starts" type="date" />
          <Field label="Ends before" name="ends" type="date" />
        </FormDialog>
      )}
      {pricing && products.data && (
        <FormDialog title={`Prices: ${pricing.name}`} onClose={() => setPricing(undefined)} onSubmit={async (_, form) => {
          const prices = form.getAll("price"), quantities = form.getAll("quantity");
          await api(`/price-lists/${pricing.id}/prices`, { method: "PUT", body: form.getAll("product").map((id, i) =>
            ({ product_id: id, price: prices[i], min_quantity: quantities[i] || "1" })) });
          await lists.reload();
        }}>
          <Lines<any> start={pricing.prices} render={(n, line) => <>
            <Select label={`Product ${n}`} name="product" defaultValue={line.product_id}
              options={products.data!.map((p) => [p.id, productLabel(p)])} />
            <Field label={`Price ${n}`} name="price" inputMode="decimal" defaultValue={line.price} required />
            <Field label={`From quantity ${n}`} name="quantity" inputMode="decimal" defaultValue={line.min_quantity ?? "1"} />
          </>} />
        </FormDialog>
      )}
    </>
  );
}

