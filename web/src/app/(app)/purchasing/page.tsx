"use client";
import { useState } from "react";
import { useData } from "@/lib/use";
import { Invoices } from "./Invoices";
import { Orders } from "./Orders";
import { Suppliers } from "./Suppliers";

export type Shared = { suppliers: any[]; warehouses: any[]; products: any[]; reloadSuppliers: () => Promise<unknown> };

export default function Purchasing() {
  const suppliers = useData<any[]>("/suppliers");
  const warehouses = useData<any[]>("/warehouses");
  const products = useData<any[]>("/products?limit=1000");
  const [tab, setTab] = useState("orders");
  const shared: Shared = {
    suppliers: suppliers.data ?? [], warehouses: warehouses.data ?? [],
    products: (products.data ?? []).filter((p) => p.track_stock && !p.has_variants),
    reloadSuppliers: suppliers.reload,
  };
  return (
    <>
      <h1>Purchasing</h1>
      <div className="row" role="group" aria-label="Purchasing sections">
        {[["orders", "Orders and receipts"], ["invoices", "Invoices"], ["suppliers", "Suppliers"]].map(([key, label]) =>
          <button key={key} type="button" className={tab === key ? undefined : "secondary"} aria-pressed={tab === key}
            onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "orders" && <Orders {...shared} />}
      {tab === "invoices" && <Invoices {...shared} />}
      {tab === "suppliers" && <Suppliers {...shared} />}
    </>
  );
}
