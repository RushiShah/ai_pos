"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";
import { Batches, Valuation } from "./Batches";
import { Counts } from "./Counts";
import { Levels } from "./Levels";
import { Transfers } from "./Transfers";

export default function Stock() {
  const { can } = useSession();
  const warehouses = useData<any[]>("/warehouses");
  const products = useData<any[]>("/products?limit=1000");
  const [tab, setTab] = useState("levels");
  const places: [string, string][] = (warehouses.data ?? []).map((w) => [w.id, w.name]);
  const stocked = (products.data ?? []).filter((p) => p.track_stock && !p.has_variants);
  const tabs = [["levels", "Stock levels"], ["transfers", "Transfers"], ["counts", "Counts"], ["batches", "Batches"],
    ...(can("costs.view") ? [["value", "Valuation"]] : [])];
  const shared = { places, stocked };
  return (
    <>
      <h1>{t("nav.stock")}</h1>
      <div className="row" role="group" aria-label="Stock sections">
        {tabs.map(([key, label]) => <button key={key} type="button" className={tab === key ? undefined : "secondary"}
          aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "levels" && <Levels {...shared} />}
      {tab === "transfers" && <Transfers {...shared} />}
      {tab === "counts" && <Counts {...shared} />}
      {tab === "batches" && <Batches />}
      {tab === "value" && <Valuation />}
    </>
  );
}
