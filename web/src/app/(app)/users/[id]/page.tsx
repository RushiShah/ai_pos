"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Loading, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { assignment, useScopes } from "@/lib/scopes";
import { useAction, useData } from "@/lib/use";

export default function UserPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const users = useData<any[]>("/users");
  const roles = useData<any[]>("/roles");
  const assigned = useData<any[]>(`/users/${id}/assignments`);
  const access = useData<any[]>(`/users/${id}/effective-access`);
  const scopes = useScopes();
  const [dialog, setDialog] = useState<"role" | "elevate">();
  const action = useAction();

  const user = users.data?.find((u) => u.id === id);
  if (users.error) return <Problem text={users.error} />;
  if (!users.data) return <Loading />;
  if (!user) return <Problem text="User not found" />;

  const manage = can("users.administer");
  const roleName = (roleId: string) => roles.data?.find((r) => r.id === roleId)?.name ?? "";
  const scopeName = (type: string, scopeId: string | null) =>
    scopes.find(([v]) => v === (scopeId ? `${type}:${scopeId}` : type))?.[1] ?? type;
  const reload = () => { void assigned.reload(); void access.reload(); void users.reload(); };
  const replace = async (next: any[]) => { await api(`/users/${id}/assignments`, { method: "PUT", body: next }); reload(); };
  const roleOptions = (roles.data ?? []).map((r): [string, string] => [r.id, r.name]);

  return (
    <>
      <h1>{user.name}</h1>
      <div className="row">
        <span>{user.email}</span>
        <Badge tone={user.status === "active" ? "good" : "warn"}>{user.status}</Badge>
        {manage && (
          <button type="button" className={user.status === "inactive" ? "secondary" : "danger"}
            onClick={() => action.run(async () => {
              await api(`/users/${id}/${user.status === "inactive" ? "activate" : "deactivate"}`, { method: "POST" });
              reload();
            })}>
            {user.status === "inactive" ? "Activate" : "Deactivate"}
          </button>
        )}
      </div>
      {action.error && <Problem text={action.error} />}

      <section className="card stack">
        <div className="row spread">
          <h2>Roles</h2>
          {manage && (
            <span className="row">
              <button type="button" onClick={() => setDialog("role")}>Add role</button>
              <button type="button" className="secondary" onClick={() => setDialog("elevate")}>Temporary access</button>
            </span>
          )}
        </div>
        <DataTable caption="Roles" rows={assigned.data?.map((a, i) => ({ ...a, id: i }))} error={assigned.error} columns={[
          { key: "role_id", header: "Role", render: (a) => roleName(a.role_id) },
          { key: "scope_type", header: "Where", render: (a) => scopeName(a.scope_type, a.scope_id) },
          { key: "expires_at", header: "Expires", render: (a) => a.expires_at ? new Date(a.expires_at).toLocaleString() : "Never" },
          ...(manage ? [{ key: "actions", header: t("common.actions"), render: (a: any) => (
            <button type="button" className="secondary" onClick={() => action.run(() =>
              replace(assigned.data!.filter((_, i) => i !== a.id)))}>Remove</button>
          ) }] : []),
        ]} />
      </section>

      <section className="card stack">
        <h2>Effective access</h2>
        <DataTable caption="Effective access" error={access.error}
          rows={access.data?.map((a, i) => ({ ...a, id: i, where: scopeName(a.scope_type, a.scope_id) }))}
          columns={[{ key: "permission", header: "Permission" }, { key: "where", header: "Where" },
            { key: "via_role", header: "From role" }]} />
      </section>

      {dialog && (
        <FormDialog title={dialog === "role" ? "Add role" : "Temporary access"} onClose={() => setDialog(undefined)}
          onSubmit={async (v) => {
            const wanted = assignment(v.role, v.scope);
            if (dialog === "role") return replace([...(assigned.data ?? []), wanted]);
            await api("/elevations", { body: { ...wanted, user_id: id, minutes: Number(v.minutes), reason: v.reason } });
            reload();
          }}>
          <Select label="Role" name="role" options={roleOptions} />
          <Select label="Where" name="scope" options={scopes} />
          {dialog === "elevate" && <>
            <Field label="Minutes" name="minutes" type="number" min={1} max={480} defaultValue={60} required />
            <Field label="Reason" name="reason" required />
          </>}
        </FormDialog>
      )}
    </>
  );
}
