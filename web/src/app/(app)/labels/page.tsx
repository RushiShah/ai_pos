"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import { code128 } from "@/lib/barcode";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";

function Barcode({ value }: { value: string }) {
  const widths = code128(value);
  if (!widths) return null;
  let x = 10; // the quiet zone a scanner needs
  const bars = [...widths].map((w, i) => {
    const at = x;
    x += Number(w);
    return i % 2 ? null : <rect key={i} x={at} width={Number(w)} height="40" />;
  });
  return (
    <svg className="barcode" viewBox={`0 0 ${x + 10} 40`} preserveAspectRatio="none" role="img"
      aria-label={`Barcode ${value}`}>{bars}</svg>
  );
}

export default function Labels() {
  const { tenant } = useSession();
  const products = useData<any[]>("/products?limit=1000");
  const [chosen, setChosen] = useState<string[]>([]);
  const [copies, setCopies] = useState("1");
  const sheet = (products.data ?? []).filter((p) => chosen.includes(p.id))
    .flatMap((p) => Array.from({ length: Math.min(Math.max(Number(copies) || 0, 0), 100) }, (_, n) => ({ p, n })));
  return (
    <>
      <h1>{t("nav.labels")}</h1>
      {products.error && <Problem text={products.error} />}
      <div className="card stack no-print">
        <Select label="Products to label" multiple size={10} value={chosen}
          onChange={(e) => setChosen([...e.target.selectedOptions].map((o) => o.value))}
          options={(products.data ?? []).map((p): [string, string] => [p.id, p.name])} />
        <div className="row end">
          <Field label="Copies of each" type="number" min={1} max={100} value={copies}
            onChange={(e) => setCopies(e.target.value)} />
          <button type="button" disabled={!sheet.length} onClick={() => window.print()}>Print labels</button>
        </div>
      </div>
      {!sheet.length && <Empty text="Choose products to see their labels" />}
      <div className="labels" aria-label="Label sheet">
        {sheet.map(({ p, n }) => (
          <div key={`${p.id}-${n}`} className="label">
            <strong>{p.name}</strong>
            <span className="price">{tenant.currency} {Number(p.price).toFixed(2)}</span>
            <Barcode value={p.barcodes[0] ?? p.sku ?? ""} />
            <small>{p.barcodes[0] ?? p.sku}</small>
          </div>
        ))}
      </div>
    </>
  );
}
