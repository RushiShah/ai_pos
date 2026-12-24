"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Problem } from "@/components/ui/States";
import { api, ApiError } from "@/lib/api";
import { download } from "@/lib/files";
import { t } from "@/lib/i18n";
import { money } from "@/lib/money";
import { useAction, useData } from "@/lib/use";
import { ProductDialog } from "./ProductDialog";

function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => Promise<void> }) {
  return (
    <FormDialog title="Import products" submitLabel="Import products" onClose={onClose} onSubmit={async (_, form) => {
      const csv = await (form.get("file") as File).text();
      try {
        await api("/products/import", { body: { csv } });
      } catch (e) {
        if (e instanceof ApiError && e.details?.errors)
          throw new ApiError(e.status, e.code, `${e.message} ${e.details.errors
            .map((x: any) => `Row ${x.row}: ${x.message}`).join("; ")}`);
        throw e;
      }
      await onDone();
    }}>
      <p>Columns: sku, name, type, category, brand, price, cost, tax_category, barcodes, tags. Rows with a known SKU
        update that product. Nothing is imported if any row has a problem.</p>
      <Field label="CSV file" name="file" type="file" accept=".csv,text/csv" required />
    </FormDialog>
  );
}

function History({ product, onClose }: { product: any; onClose: () => void }) {
  const history = useData<any[]>(`/products/${product.id}/price-history`);
  const { tenant } = useSession();
  return (
    <Dialog title={`Price history: ${product.name}`} onClose={onClose}>
      <DataTable caption="Price history" rows={history.data?.map((h, i) => ({ ...h, id: i }))} error={history.error}
        columns={[{ key: "at", header: "When", render: (h) => new Date(h.at).toLocaleString() },
          { key: "source", header: "Price from" },
          { key: "price", header: "Price", render: (h) => money(h.price, tenant.currency) }]} />
    </Dialog>
  );
}

const LISTS = [["categories", "category"], ["brands", "brand"], ["units", "unit"]];

function Lists() {
  const [adding, setAdding] = useState<string[]>();
  const units = useData<any[]>("/units");
  return (
    <section className="card row">
      <h2>Categories, brands and units</h2>
      {LISTS.map((kind) => (
        <button key={kind[0]} type="button" className="secondary" onClick={() => setAdding(kind)}>Add {kind[1]}</button>
      ))}
      {adding && (
        <FormDialog title={`Add ${adding[1]}`} onClose={() => setAdding(undefined)} onSubmit={async (v) => {
          await api(`/${adding[0]}`, { body: adding[1] === "unit"
            ? { name: v.name, code: v.code, base_unit_id: v.base || null, factor: v.factor || null } : v });
          await units.reload();
        }}>
          <Field label={t("common.name")} name="name" required />
          {adding[1] === "unit" && <>
            <Field label={t("common.code")} name="code" required />
            <Select label="Converts from" name="base" options={[["", "Nothing"],
              ...(units.data ?? []).filter((u) => !u.base_unit_id).map((u): [string, string] => [u.id, u.name])]} />
            <Field label="How many of those" name="factor" inputMode="decimal" />
          </>}
        </FormDialog>
      )}
    </section>
  );
}

export default function Products() {
  const { can, canEverywhere, tenant } = useSession();
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState(false);
  const products = useData<any[]>(`/products?search=${encodeURIComponent(search)}&archived=${archived}`);
  const all = useData<any[]>("/products?limit=1000");
  const [editing, setEditing] = useState<any>();
  const [history, setHistory] = useState<any>();
  const [importing, setImporting] = useState(false);
  const action = useAction();
  const reload = async () => { await Promise.all([products.reload(), all.reload()]); };

  const exportCsv = () => action.run(async () => {
    const response = await fetch("/api/v1/products/export", { credentials: "same-origin" });
    if (!response.ok) throw new ApiError(response.status, "export_failed", "The export failed");
    download("products.csv", await response.text(), "text/csv");
  });

  return (
    <>
      <div className="row spread">
        <h1>{t("nav.products")}</h1>
        <span className="row">
          {can("products.export") && <button type="button" className="secondary" onClick={exportCsv}>Export</button>}
          {canEverywhere("products.create") && canEverywhere("products.edit") &&
            <button type="button" className="secondary" onClick={() => setImporting(true)}>Import</button>}
          {canEverywhere("products.create") && <button type="button" onClick={() => setEditing({})}>Add product</button>}
        </span>
      </div>
      <form className="row end" onSubmit={action.submit(async (v) => setSearch(v.search))}>
        <Field label="Search" name="search" type="search" placeholder="Name, SKU or barcode" />
        <button>Find</button>
        <label className="check">
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />Show archived
        </label>
      </form>
      {action.error && <Problem text={action.error} />}
      <section className="card">
        <DataTable caption={t("nav.products")} rows={products.data} error={products.error} columns={[
          { key: "name", header: t("common.name"), render: (p) => (
            <span className="row">
              {p.has_image && <img className="thumb" src={`/api/v1/products/${p.id}/image`} alt="" />}{p.name}
            </span>
          ) },
          { key: "sku", header: "SKU" },
          { key: "type", header: "Type", render: (p) => <Badge>{p.has_variants ? "has variants" : p.type}</Badge> },
          { key: "price", header: "Price", render: (p) => money(p.price, tenant.currency) },
          { key: "actions", header: t("common.actions"), render: (p) => (
            <span className="row">
              {canEverywhere("products.edit") && !p.archived && <button type="button" className="secondary"
                aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>{t("common.edit")}</button>}
              <button type="button" className="secondary" aria-label={`History of ${p.name}`}
                onClick={() => setHistory(p)}>History</button>
              {canEverywhere("products.edit") && <button type="button" className="secondary"
                aria-label={`${p.archived ? "Restore" : "Archive"} ${p.name}`}
                onClick={() => action.run(async () => {
                  await api(`/products/${p.id}/${p.archived ? "restore" : "archive"}`, { method: "POST" });
                  await reload();
                })}>{p.archived ? "Restore" : t("common.archive")}</button>}
            </span>
          ) },
        ]} />
      </section>
      {canEverywhere("products.create") && <Lists />}
      {editing && <ProductDialog product={editing} products={all.data ?? []} onClose={() => setEditing(undefined)}
        onSaved={reload} />}
      {history && <History product={history} onClose={() => setHistory(undefined)} />}
      {importing && <ImportDialog onClose={() => setImporting(false)} onDone={reload} />}
    </>
  );
}
