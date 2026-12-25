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

export function Invoices({ suppliers, products, reloadSuppliers }: Shared) {
  const { can } = useSession();
  const invoices = useData<any[]>("/supplier-invoices");
  const orders = useData<any[]>("/purchase-orders");
  const action = useAction();
  const [adding, setAdding] = useState(false);
  const [supplier, setSupplier] = useState("");
  const chosen = supplier || suppliers[0]?.id;
  return (
    <>
      {can("purchasing.create") && !!suppliers.length && !!products.length &&
        <button type="button" onClick={() => setAdding(true)}>Enter invoice</button>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Supplier invoices" rows={invoices.data} error={invoices.error} columns={[
        { key: "number", header: "Invoice" }, { key: "supplier", header: "Supplier" }, { key: "order", header: "Order" },
        { key: "invoice_date", header: "Dated" }, { key: "due_date", header: "Due" }, { key: "total", header: "Total" },
        { key: "status", header: "Status" },
        { key: "differences", header: "Differences", render: (i: any) => i.differences.join("; ") },
        { key: "id", header: "", render: (i: any) => ["mismatch", "unmatched"].includes(i.status) &&
          can("purchasing.approve") && <button type="button" className="secondary" aria-label={`Accept ${i.number}`}
            onClick={() => void action.run(async () => {
              await api(`/supplier-invoices/${i.id}/approve`, { body: {} });
              await Promise.all([invoices.reload(), reloadSuppliers()]);
            })}>Accept</button> },
      ]} />
      {adding && (
        <FormDialog title="Enter invoice" onClose={() => setAdding(false)} onSubmit={async (v, form) => {
          await api("/supplier-invoices", { body: {
            supplier_id: chosen, order_id: v.order_id || null, number: v.number, invoice_date: v.invoice_date,
            tax: v.tax || "0", total: v.total, lines: goodsLines(form),
          } });
          await Promise.all([invoices.reload(), reloadSuppliers()]);
        }}>
          <Select label="Supplier" value={chosen} options={options(suppliers)} onChange={(e) => setSupplier(e.target.value)} />
          <Select label="For order" name="order_id" options={[["", "No order"],
            ...(orders.data ?? []).filter((o) => o.supplier_id === chosen && o.status !== "requested")
              .map((o) => [o.id, o.number] as [string, string])]} />
          <Field label="Invoice number" name="number" required />
          <Field label="Invoice date" name="invoice_date" type="date" required />
          <Lines start={[{}]} render={(n, value) => <GoodsFields n={n} value={value} products={products} />} />
          <Field label="Tax" name="tax" inputMode="decimal" />
          <Field label="Invoice total" name="total" inputMode="decimal" required />
        </FormDialog>
      )}
    </>
  );
}
