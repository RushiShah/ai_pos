"use client";
import { useState } from "react";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { productLabel } from "../products/ProductDialog";

export const serialList = (text: string) => text.split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
export const options = (rows: any[]): [string, string][] => rows.map((r) => [r.id, r.name]);

/** One product line of a purchase document, with the batch or serial fields its product needs. */
export function GoodsFields({ n, products, value, receiving }:
  { n: number; products: any[]; value: any; receiving?: boolean }) {
  const [chosen, setChosen] = useState<string>(value.product_id ?? products[0]?.id ?? "");
  const tracking = products.find((p) => p.id === chosen)?.tracking;
  return (
    <>
      <Select label={`Product ${n}`} name="product" value={chosen} onChange={(e) => setChosen(e.target.value)}
        options={products.map((p) => [p.id, productLabel(p)])} />
      <Field label={`Quantity ${n}`} name="quantity" inputMode="decimal" defaultValue={value.quantity} required />
      <Field label={`Cost of one ${n}`} name="unit_cost" inputMode="decimal" defaultValue={value.unit_cost} required={receiving} />
      {receiving && <>
        {tracking === "batch" ? <>
          <Field label={`Batch ${n}`} name="batch" />
          <Field label={`Expiry ${n}`} name="expiry" type="date" />
        </> : <><input type="hidden" name="batch" /><input type="hidden" name="expiry" /></>}
        {tracking === "serial" ? <TextArea label={`Serial numbers ${n}`} name="serials" required />
          : <input type="hidden" name="serials" />}
      </>}
    </>
  );
}

/** The lines of a submitted form, one object per product. */
export function goodsLines(form: FormData) {
  const all = (name: string) => form.getAll(name) as string[];
  const [quantity, cost, batch, expiry, serials] = ["quantity", "unit_cost", "batch", "expiry", "serials"].map(all);
  return all("product").map((product_id, i) => ({
    product_id, quantity: quantity[i], unit_cost: cost[i] || null,
    ...(batch[i] ? { batch: batch[i] } : {}), ...(expiry[i] ? { expiry: expiry[i] } : {}),
    ...(serials[i] ? { serials: serialList(serials[i]) } : {}),
  }));
}
