"use client";
import { CsvPanel } from "@/components/ui/CsvPanel";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { MESSAGE_LANGUAGES } from "@/lib/languages";
import { useAction, useData } from "@/lib/use";
import { Duplicates, Profile } from "./Profile";

const FIELDS: [string, string][] = [["phone", "Phone"], ["email", "Email"], ["address", "Address"],
  ["tax_number", "Tax number"], ["price_group", "Price group"], ["credit_limit", "Credit limit"]];

export default function Customers() {
  const { can } = useSession();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<any>();
  const [viewing, setViewing] = useState<string>();
  const [merging, setMerging] = useState(false);
  const rows = useData<any[]>(`/customers?search=${encodeURIComponent(search)}`);
  const action = useAction();
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.customers")}</h1>
        <span className="row">
          {can("customers.edit") && <button type="button" className="secondary" onClick={() => setMerging(true)}>
            Find duplicates</button>}
          {can("customers.create") && <button type="button" onClick={() => setEditing({})}>Add customer</button>}
        </span>
      </div>
      <form className="row end" onSubmit={action.submit(async (v) => setSearch(v.search))}>
        <Field label="Search" name="search" type="search" placeholder="Name or phone" />
        <button>Find</button>
      </form>
      {action.error && <Problem text={action.error} />}
      <section className="card">
        <DataTable caption={t("nav.customers")} rows={rows.data} error={rows.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "points", header: "Points" },
          { key: "owed", header: "Owes", render: (c) => Number(c.owed) ? c.owed : "" },
          { key: "phone", header: "Phone" },
          { key: "price_group", header: "Price group" },
          { key: "credit", header: "Credit", render: (c) => Number(c.credit) ? c.credit : "" },
          { key: "tax_exempt", header: "Tax", render: (c) => c.tax_exempt ? <Badge>Exempt</Badge> : null },
          { key: "actions", header: t("common.actions"), render: (c) => (
            <span className="row">
              <button type="button" className="secondary" aria-label={`Open ${c.name}`} onClick={() => setViewing(c.id)}>
                Open</button>
              {can("customers.edit") && <>
              <button type="button" className="secondary" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}>
                {t("common.edit")}</button>
              <button type="button" className="secondary" aria-label={`Archive ${c.name}`} onClick={() => action.run(async () => {
                await api(`/customers/${c.id}/archive`, { method: "POST" });
                await rows.reload();
              })}>{t("common.archive")}</button>
              </>}
            </span>
          ) },
        ]} />
      </section>
      {can("customers.export") && <CsvPanel kind="customers" canImport={can("customers.create") && can("customers.edit")}
        onDone={rows.reload} />}
      {viewing && <Profile id={viewing} onClose={() => setViewing(undefined)} onChange={rows.reload} />}
      {merging && <Duplicates onClose={() => setMerging(false)} onChange={rows.reload} />}
      {editing && (
        <FormDialog title={editing.id ? "Edit customer" : "Add customer"} onClose={() => setEditing(undefined)}
          onSubmit={async (v, form) => {
            const body = { name: v.name, tax_exempt: form.has("tax_exempt"),
              reverse_charge: form.has("reverse_charge"), region: v.region.trim(), language: v.language,
              marketing_email: form.has("marketing_email"), marketing_sms: form.has("marketing_sms"),
              birthday: v.birthday || null, referred_by: v.referred_by || null,
              ...Object.fromEntries(FIELDS.map(([key]) => [key, v[key] || null])) };
            await api(editing.id ? `/customers/${editing.id}` : "/customers",
              { body, method: editing.id ? "PATCH" : "POST" });
            await rows.reload();
          }}>
          <Field label={t("common.name")} name="name" defaultValue={editing.name} required />
          {FIELDS.map(([key, label]) => <Field key={key} label={label} name={key} defaultValue={editing[key] ?? ""} />)}
          <Field label="Birthday" name="birthday" type="date" defaultValue={editing.birthday ?? ""} />
          <Select label="Referred by" name="referred_by" defaultValue={editing.referred_by ?? ""}
            options={[["", "Nobody"], ...(rows.data ?? []).filter((c) => c.id !== editing.id)
              .map((c): [string, string] => [c.id, c.name])]} />
          <label className="check">
            <input type="checkbox" name="tax_exempt" defaultChecked={editing.tax_exempt} />Tax exempt
          </label>
          <label className="check">
            <input type="checkbox" name="reverse_charge" defaultChecked={editing.reverse_charge} />
            Reverse charge: they account for the tax
          </label>
          <Field label="State or region code" name="region" defaultValue={editing.region ?? ""} maxLength={20}
            hint="Only where tax depends on it, for example India" />
          <Select label="Language for messages" name="language" defaultValue={editing.language ?? ""}
            options={[["", "The business's language"], ...MESSAGE_LANGUAGES]} />
          <label className="check"><input type="checkbox" name="marketing_email" defaultChecked={editing.marketing_email} />
            Agrees to offers by email</label>
          <label className="check"><input type="checkbox" name="marketing_sms" defaultChecked={editing.marketing_sms} />
            Agrees to offers by SMS</label>
        </FormDialog>
      )}
    </>
  );
}
