"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const FIELDS: [string, string][] = [["phone", "Phone"], ["email", "Email"], ["address", "Address"],
  ["tax_number", "Tax number"], ["price_group", "Price group"]];

export default function Customers() {
  const { can } = useSession();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<any>();
  const rows = useData<any[]>(`/customers?search=${encodeURIComponent(search)}`);
  const action = useAction();
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.customers")}</h1>
        {can("customers.create") && <button type="button" onClick={() => setEditing({})}>Add customer</button>}
      </div>
      <form className="row end" onSubmit={action.submit(async (v) => setSearch(v.search))}>
        <Field label="Search" name="search" type="search" placeholder="Name or phone" />
        <button>Find</button>
      </form>
      {action.error && <Problem text={action.error} />}
      <section className="card">
        <DataTable caption={t("nav.customers")} rows={rows.data} error={rows.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "phone", header: "Phone" },
          { key: "price_group", header: "Price group" },
          { key: "credit", header: "Credit", render: (c) => Number(c.credit) ? c.credit : "" },
          { key: "tax_exempt", header: "Tax", render: (c) => c.tax_exempt ? <Badge>Exempt</Badge> : null },
          { key: "actions", header: t("common.actions"), render: (c) => can("customers.edit") ? (
            <span className="row">
              <button type="button" className="secondary" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}>
                {t("common.edit")}</button>
              <button type="button" className="secondary" aria-label={`Archive ${c.name}`} onClick={() => action.run(async () => {
                await api(`/customers/${c.id}/archive`, { method: "POST" });
                await rows.reload();
              })}>{t("common.archive")}</button>
            </span>
          ) : null },
        ]} />
      </section>
      {editing && (
        <FormDialog title={editing.id ? "Edit customer" : "Add customer"} onClose={() => setEditing(undefined)}
          onSubmit={async (v, form) => {
            const body = { name: v.name, tax_exempt: form.has("tax_exempt"),
              ...Object.fromEntries(FIELDS.map(([key]) => [key, v[key] || null])) };
            await api(editing.id ? `/customers/${editing.id}` : "/customers",
              { body, method: editing.id ? "PATCH" : "POST" });
            await rows.reload();
          }}>
          <Field label={t("common.name")} name="name" defaultValue={editing.name} required />
          {FIELDS.map(([key, label]) => <Field key={key} label={label} name={key} defaultValue={editing[key] ?? ""} />)}
          <label className="check">
            <input type="checkbox" name="tax_exempt" defaultChecked={editing.tax_exempt} />Tax exempt
          </label>
        </FormDialog>
      )}
    </>
  );
}
