"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";

export default function Roles() {
  const { can } = useSession();
  const roles = useData<any[]>("/roles");
  const permissions = useData<string[]>("/permissions");
  const [editing, setEditing] = useState<any>();
  const groups = (permissions.data ?? []).reduce<Record<string, string[]>>((all, p) => {
    (all[p.split(".")[0]] ??= []).push(p);
    return all;
  }, {});

  return (
    <>
      <div className="row spread">
        <h1>{t("nav.roles")}</h1>
        {can("roles.create") && <button type="button" onClick={() => setEditing({ permissions: [] })}>Add role</button>}
      </div>
      <section className="card">
        <DataTable caption={t("nav.roles")} rows={roles.data} error={roles.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "is_template", header: "Type", render: (r) => <Badge>{r.is_template ? "Built in" : "Custom"}</Badge> },
          { key: "permissions", header: "Permissions", render: (r) => String(r.permissions.length) },
          { key: "actions", header: t("common.actions"), render: (r) => !r.is_template && can("roles.edit") && (
            <button type="button" className="secondary" onClick={() => setEditing(r)}>{t("common.edit")}</button>
          ) },
        ]} />
      </section>
      {editing && (
        <FormDialog title={editing.id ? "Edit role" : "Add role"} onClose={() => setEditing(undefined)}
          onSubmit={async (values, form) => {
            await api(editing.id ? `/roles/${editing.id}` : "/roles", {
              method: editing.id ? "PUT" : "POST",
              body: { name: values.name, permissions: form.getAll("permission") },
            });
            void roles.reload();
          }}>
          <Field label={t("common.name")} name="name" defaultValue={editing.name} required />
          {Object.entries(groups).map(([resource, names]) => (
            <fieldset key={resource}>
              <legend>{resource.replace("_", " ")}</legend>
              {names.map((p) => (
                <label key={p} className="check">
                  <input type="checkbox" name="permission" value={p} defaultChecked={editing.permissions.includes(p)} />
                  {p.split(".")[1]}
                </label>
              ))}
            </fieldset>
          ))}
        </FormDialog>
      )}
    </>
  );
}
