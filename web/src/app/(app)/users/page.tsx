"use client";
import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Notice } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { assignment, useScopes } from "@/lib/scopes";
import { useData } from "@/lib/use";

function InviteDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const roles = useData<any[]>("/roles");
  const scopes = useScopes();
  return (
    <FormDialog title="Invite user" submitLabel="Send invitation" onClose={onClose} onSubmit={async (v) => {
      await api("/users/invite", { body: { name: v.name, email: v.email, assignments: [assignment(v.role, v.scope)] } });
      onDone();
    }}>
      <Field label={t("common.name")} name="name" required />
      <Field label={t("common.email")} name="email" type="email" required />
      <Select label="Role" name="role" options={(roles.data ?? []).map((r) => [r.id, r.name])} required />
      <Select label="Where" name="scope" options={scopes} />
    </FormDialog>
  );
}

export default function Users() {
  const { can } = useSession();
  const users = useData<any[]>("/users");
  const [inviting, setInviting] = useState(false);
  const [sent, setSent] = useState(false);
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.users")}</h1>
        {can("users.create") && <button type="button" onClick={() => setInviting(true)}>Invite user</button>}
      </div>
      {sent && <Notice text={`Invitation sent. ${t("auth.devOutbox")}`} />}
      <section className="card">
        <DataTable caption={t("nav.users")} rows={users.data} error={users.error} columns={[
          { key: "name", header: t("common.name"), render: (u) => <Link href={`/users/${u.id}`}>{u.name}</Link> },
          { key: "email", header: t("common.email") },
          { key: "status", header: t("common.status"), render: (u) =>
            <Badge tone={u.status === "active" ? "good" : u.status === "invited" ? "warn" : "bad"}>{u.status}</Badge> },
        ]} />
      </section>
      {inviting && <InviteDialog onClose={() => setInviting(false)}
        onDone={() => { setSent(true); void users.reload(); }} />}
    </>
  );
}
