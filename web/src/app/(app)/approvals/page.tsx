"use client";
import { useState } from "react";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useData } from "@/lib/use";

export default function Approvals() {
  const pending = useData<any[]>("/approvals");
  const [deciding, setDeciding] = useState<any>();
  return (
    <>
      <h1>{t("nav.approvals")}</h1>
      <section className="card">
        <DataTable caption="Waiting for approval" rows={pending.data} error={pending.error} columns={[
          { key: "action", header: "Action" },
          { key: "payload", header: "Details", render: (a) => <code>{JSON.stringify(a.payload)}</code> },
          { key: "created_at", header: "Asked", render: (a) => new Date(a.created_at).toLocaleTimeString() },
          { key: "actions", header: t("common.actions"), render: (a) =>
            <button type="button" onClick={() => setDeciding(a)}>Decide</button> },
        ]} />
      </section>
      {deciding && (
        <FormDialog title="Manager decision" onClose={() => setDeciding(undefined)} onSubmit={async (v) => {
          await api(`/approvals/${deciding.id}/decide`, { body: v });
          void pending.reload();
        }}>
          <Select label="Decision" name="decision" options={[["approve", "Approve"], ["reject", "Reject"]]} />
          <Field label="Manager email" name="approver_email" type="email" required />
          <Field label="Manager PIN" name="pin" type="password" inputMode="numeric" required />
        </FormDialog>
      )}
    </>
  );
}
