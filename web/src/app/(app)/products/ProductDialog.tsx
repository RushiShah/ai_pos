"use client";
import { useSession } from "@/components/ui/AppShell";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Lines } from "@/components/ui/Lines";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { toDataUrl } from "@/lib/files";
import { useData } from "@/lib/use";
import { Attachments } from "./Attachments";

const TYPES = ["physical", "service", "digital", "bundle", "kit", "composite"];
export const productLabel = (p: any) => (p.sku ? `${p.name} (${p.sku})` : p.name);

export function ProductDialog({ product, products, onClose, onSaved }:
  { product: any; products: any[]; onClose: () => void; onSaved: () => Promise<void> }) {
  const { can } = useSession();
  const categories = useData<any[]>("/categories");
  const brands = useData<any[]>("/brands");
  const units = useData<any[]>("/units");
  const taxes = useData<any[]>(can("taxes.view") ? "/tax-categories" : null);
  const branches = useData<any[]>(can("branches.view") ? "/branches" : null);
  const isNew = !product.id;

  // wait for the lists, or a select could silently drop the current value
  if (!categories.data || !brands.data || !units.data || (can("taxes.view") && !taxes.data)) return null;

  const options = (rows: any[] | undefined, none = "None"): [string, string][] =>
    [["", none], ...(rows ?? []).map((r): [string, string] => [r.id, r.name])];
  const others = products.filter((p) => p.id !== product.id);
  const parts = others.filter((p) => !["bundle", "kit"].includes(p.type));

  return (
    <FormDialog title={isNew ? "Add product" : "Edit product"} onClose={onClose} onSubmit={async (v, form) => {
      const list = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);
      const attributes = Object.fromEntries(v.attributes.split("\n").filter((l) => l.includes(":"))
        .map((l) => [l.slice(0, l.indexOf(":")).trim(), l.slice(l.indexOf(":") + 1).trim()]));
      const quantities = form.getAll("component_quantity");
      const groups = form.getAll("component_group");
      const body: Record<string, unknown> = {
        name: v.name, type: v.type ?? product.type, description: v.description,
        sku: v.sku || null, internal_ref: v.internal_ref || null,
        barcodes: list(v.barcodes), tags: list(v.tags), attributes,
        price: v.price || "0", min_price: v.min_price || null, max_price: v.max_price || null,
        category_id: v.category_id || null, brand_id: v.brand_id || null, unit_id: v.unit_id || null,
        tax_category_id: (v.tax_category_id ?? product.tax_category_id) || null,
        parent_id: v.parent_id || null, quick_key: form.has("quick_key"), returnable: form.has("returnable"), tracking: v.tracking,
        unavailable_branch_ids: branches.data ? form.getAll("unavailable") : product.unavailable_branch_ids ?? [],
        components: form.getAll("component_product").map((id, i) =>
          ({ product_id: id, quantity: quantities[i], group: groups[i] || null })),
        ...(can("costs.view") ? { cost: v.cost || null } : {}),
      };
      const saved = await api(isNew ? "/products" : `/products/${product.id}`,
        { body, method: isNew ? "POST" : "PATCH" });
      const image = form.get("image") as File;
      if (image.size) await api(`/products/${saved.id}/image`, { method: "PUT", body: { data_url: await toDataUrl(image) } });
      await onSaved();
    }}>
      <Field label={t("common.name")} name="name" defaultValue={product.name} required />
      {isNew && <Select label="Type" name="type" options={TYPES.map((v) => [v, v])} />}
      <Field label="SKU" name="sku" defaultValue={product.sku ?? ""} />
      <Field label="Barcodes" name="barcodes" hint="Separate several with commas" defaultValue={product.barcodes?.join(", ")} />
      <Field label="Selling price" name="price" inputMode="decimal" defaultValue={product.price} required />
      {can("costs.view") && <Field label="Cost price" name="cost" inputMode="decimal" defaultValue={product.cost ?? ""} />}
      <Field label="Lowest allowed price" name="min_price" inputMode="decimal" defaultValue={product.min_price ?? ""} />
      <Field label="Highest allowed price" name="max_price" inputMode="decimal" defaultValue={product.max_price ?? ""} />
      {can("taxes.view") && <Select label="Tax category" name="tax_category_id" options={options(taxes.data, "No tax")}
        defaultValue={product.tax_category_id ?? ""} />}
      <Select label="Category" name="category_id" options={options(categories.data)} defaultValue={product.category_id ?? ""} />
      <Select label="Brand" name="brand_id" options={options(brands.data)} defaultValue={product.brand_id ?? ""} />
      <Select label="Unit" name="unit_id" options={options(units.data)} defaultValue={product.unit_id ?? ""} />
      <Select label="Variant of" name="parent_id" defaultValue={product.parent_id ?? ""}
        options={options(others.filter((p) => !p.parent_id), "Not a variant")} />
      <label className="check">
        <input type="checkbox" name="quick_key" defaultChecked={product.quick_key} />Show as quick key on the till</label>
        <label className="check">
          <input type="checkbox" name="returnable" defaultChecked={product.returnable ?? true} />Can be returned</label>
        <label>Tracking
          <select name="tracking" defaultValue={product.tracking ?? "none"}>
            <option value="none">Quantity only</option>
            <option value="batch">Batches and expiry dates</option>
            <option value="serial">Serial numbers</option>
          </select>
      </label>
      <Field label="Tags" name="tags" hint="Separate with commas" defaultValue={product.tags?.join(", ")} />
      <TextArea label="Attributes" name="attributes" hint="One per line, for example size: M"
        defaultValue={Object.entries(product.attributes ?? {}).map(([k, v]) => `${k}: ${v}`).join("\n")} />
      <TextArea label="Description" name="description" defaultValue={product.description ?? ""} />
      <Field label="Internal reference" name="internal_ref" defaultValue={product.internal_ref ?? ""} />
      <Field label="Image (PNG or JPEG, under 2 MB)" name="image" type="file" accept="image/png,image/jpeg" />
      {!!branches.data?.length && (
        <fieldset>
          <legend>Not sold at</legend>
          {branches.data.map((b) => (
            <label className="check" key={b.id}>
              <input type="checkbox" name="unavailable" value={b.id}
                defaultChecked={product.unavailable_branch_ids?.includes(b.id)} />{b.name}
            </label>
          ))}
        </fieldset>
      )}
      {!isNew && <Attachments product={product.id} editable={can("products.edit")} />}
      <fieldset className="stack">
        <legend>Bundle or kit contents</legend>
        <Lines<any> start={product.components ?? []} render={(n, line) => <>
          <Select label={`Item ${n}`} name="component_product" defaultValue={line.product_id}
            options={parts.map((p) => [p.id, productLabel(p)])} />
          <Field label={`Item quantity ${n}`} name="component_quantity" inputMode="decimal" defaultValue={line.quantity ?? "1"} />
          <Field label={`Choice group ${n}`} name="component_group" defaultValue={line.group ?? ""} />
        </>} />
      </fieldset>
    </FormDialog>
  );
}
