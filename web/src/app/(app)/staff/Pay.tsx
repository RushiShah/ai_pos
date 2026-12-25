"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo, hours } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

export function Commission() {
  const { can } = useSession();
  const rules = useData<any[]>("/commission-rules");
  const people = useData<any[]>("/employees");
  const products = useData<any[]>("/products");
  const categories = useData<any[]>("/categories");
  const action = useAction();
  const named = (rows: any[] | undefined, id: string) => rows?.find((r) => r.id === id)?.name;
  return (
    <section className="card stack">
      <p>Commission is a percentage of the sale value before tax and after discounts. The most specific rule wins.</p>
      {can("employees.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        const [kind, id] = v.on.split(":");
        await api("/commission-rules", { body: { name: v.name, percent: v.percent, user_id: v.user_id || null,
          product_id: kind === "p" ? id : null, category_id: kind === "c" ? id : null,
          monthly_target: v.monthly_target || null } });
        await rules.reload();
      })}>
        <Field label="Rule name" name="name" required maxLength={200} />
        <Field label="Percent" name="percent" inputMode="decimal" required />
        <Field label="Only above monthly sales of" name="monthly_target" inputMode="decimal" />
        <Select label="On" name="on" options={[["", "Everything"],
          ...(categories.data ?? []).map((c): [string, string] => [`c:${c.id}`, `Category: ${c.name}`]),
          ...(products.data ?? []).map((p): [string, string] => [`p:${p.id}`, productLabel(p)])]} />
        <Select label="For" name="user_id" options={[["", "Everyone"],
          ...(people.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
        <button disabled={action.busy}>Add rule</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Commission rules" rows={rules.data} error={rules.error} columns={[
        { key: "name", header: t("common.name") }, { key: "percent", header: "Percent" },
        { key: "monthly_target", header: "Target", render: (r) => r.monthly_target ? Number(r.monthly_target) : "" },
        { key: "on", header: "On", render: (r) => r.product_id ? named(products.data, r.product_id)
          : r.category_id ? named(categories.data, r.category_id) : "Everything" },
        { key: "for", header: "For", render: (r) => r.user_id ? named(people.data, r.user_id) : "Everyone" },
        { key: "actions", header: t("common.actions"), render: (r) => can("employees.edit") ?
          <button type="button" className="secondary" aria-label={`${r.active ? "Stop" : "Restart"} ${r.name}`}
            onClick={() => action.run(async () => {
              await api(`/commission-rules/${r.id}`, { method: "PATCH", body: { active: !r.active } });
              await rules.reload();
            })}>{r.active ? "Stop" : "Restart"}</button> : null },
      ]} />
    </section>
  );
}

export function Performance({ payroll }: { payroll: boolean }) {
  const [range, setRange] = useState({ start: daysAgo(30), end: day() });
  const query = `start=${range.start}&end=${range.end}`;
  const rows = useData<any[]>(`/performance?${query}`);
  return (
    <section className="card stack">
      <Period value={range} onChange={setRange} />
      <DataTable caption="Performance" rows={rows.data?.map((r) => ({ ...r, id: r.user_id }))} error={rows.error} columns={[
        { key: "name", header: t("common.name") }, { key: "sales", header: "Sales" }, { key: "total", header: "Sold" },
        { key: "commission", header: "Commission" }, { key: "tips", header: "Tips" },
        { key: "minutes", header: "Hours", render: (r) => hours(r.minutes) },
      ]} />
      {payroll && <p><a href={`/api/v1/payroll.csv?${query}`} download>Download payroll file (CSV)</a></p>}
    </section>
  );
}
