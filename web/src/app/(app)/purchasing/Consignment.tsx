"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

/** Goods held on a supplier's behalf, invoiced only once they sell. */
export function Consignment({ supplierId, products, onChange }:
  { supplierId: string; products: any[]; onChange: () => Promise<unknown> }) {
  const { can } = useSession();
  const due = useData(`/consignment/statement?supplier_id=${supplierId}`);
  const action = useAction();
  const [done, setDone] = useState("");
  return (
    <section className="stack">
      <h3>Consignment</h3>
      {due.data && !due.data.lines.length && <p>Nothing new has sold since the last settlement.</p>}
      {due.data?.lines.length > 0 && <>
        <ul aria-label="Sold since last settlement">{due.data.lines.map((l: any) =>
          <li key={l.product_id}>{l.quantity} × {l.name} at {l.unit_cost}</li>)}</ul>
        <p><strong>To pay them {due.data.total}</strong></p>
      </>}
      {can("purchasing.approve") && <>
        {due.data?.lines.length > 0 && <button type="button" disabled={action.busy} onClick={() => action.run(async () => {
          const invoice = await api("/consignment/settle", { body: { supplier_id: supplierId } });
          setDone(`Invoice ${invoice.number} for ${invoice.total} raised`);
          await Promise.all([due.reload(), onChange()]);
        })}>Settle and raise invoice</button>}
        {!!products.length && <form className="row end" onSubmit={action.submit(async (v) => {
          setDone("");
          await api(`/consignment/products/${v.product_id}`, { method: "PUT", body: { supplier_id: supplierId } });
          setDone("Marked as theirs");
          await due.reload();
        })}>
          <Select label="Goods of theirs we hold" name="product_id"
            options={products.map((p) => [p.id, productLabel(p)])} />
          <button className="secondary" disabled={action.busy}>Mark as theirs</button>
        </form>}
      </>}
      {done && <Notice text={done} />}
      {(action.error || due.error) && <Problem text={(action.error || due.error)!} />}
    </section>
  );
}
