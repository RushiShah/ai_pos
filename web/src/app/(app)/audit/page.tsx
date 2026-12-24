"use client";
import { useEffect, useState } from "react";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";

export default function Audit() {
  const [type, setType] = useState("");
  const [rows, setRows] = useState<any[]>();
  const [cursor, setCursor] = useState<string | null>(null);
  const action = useAction();

  const load = (entity: string, from: string | null) => action.run(async () => {
    const query = new URLSearchParams({ limit: "100" });
    if (entity) query.set("entity_type", entity);
    if (from) query.set("cursor", from);
    const page = await api(`/audit?${query}`);
    setRows((old) => (from && old ? [...old, ...page.items] : page.items));
    setCursor(page.next_cursor);
  });
  useEffect(() => {
    void load("", null);
  }, []);

  return (
    <>
      <h1>{t("nav.audit")}</h1>
      <form className="row end" onSubmit={action.submit(async (v) => { setType(v.type); void load(v.type, null); })}>
        <Field label="Record type" name="type" placeholder="user, branch…" />
        <button>{t("common.filter")}</button>
      </form>
      <section className="card stack">
        <DataTable caption={t("nav.audit")} error={action.error || undefined}
          rows={rows?.map((r) => ({ ...r, when: new Date(r.created_at).toLocaleString() }))}
          columns={[{ key: "when", header: "When" }, { key: "action", header: "Action" },
            { key: "entity_type", header: "Record type" },
            { key: "after", header: "Details", render: (r) => r.after && <code>{JSON.stringify(r.after).slice(0, 160)}</code> }]} />
        {cursor && <button type="button" className="secondary" onClick={() => load(type, cursor)}>Load older</button>}
      </section>
    </>
  );
}
