"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Field } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";

export function BusinessData() {
  const { can } = useSession();
  const router = useRouter();
  const action = useAction();
  const [closing, setClosing] = useState(false);

  const download = () => action.run(async () => {
    const data = await api("/tenant/export", { method: "POST" });
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: "business-data.json" });
    link.click();
    URL.revokeObjectURL(url);
  });

  return (
    <section className="card stack">
      <h2>Business data</h2>
      {action.error && <Problem text={action.error} />}
      {can("tenant.export") &&
        <button type="button" className="secondary" disabled={action.busy} onClick={download}>Download all data</button>}
      {can("tenant.administer") &&
        <button type="button" className="danger" onClick={() => setClosing(true)}>Close business</button>}
      {closing && (
        <FormDialog title="Close business" submitLabel="Close permanently" onClose={() => setClosing(false)}
          onSubmit={async (v) => {
            await api("/tenant/close", { body: v });
            router.replace("/login");
          }}>
          <p>Everyone is signed out and no one can sign in again. Download your data first.</p>
          <Field label="Your password" name="password" type="password" required />
        </FormDialog>
      )}
    </section>
  );
}
