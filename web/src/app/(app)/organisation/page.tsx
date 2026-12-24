"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { BusinessProfile } from "./BusinessProfile";
import { HoursDialog, TaxDialog } from "./details";

type Kind = {
  path: string; permission: string; title: string; one: string; code?: [string, string];
  parent?: { field: string; path: string; label: string };
};
const BRANCH = { field: "branch_id", path: "branches", label: "Branch" };
const KINDS: Kind[] = [
  { path: "branches", permission: "branches", title: "Branches", one: "branch", code: ["code", "Code"],
    parent: { field: "legal_entity_id", path: "legal-entities", label: "Legal entity" } },
  { path: "registers", permission: "registers", title: "Registers", one: "register", code: ["code", "Code"], parent: BRANCH },
  { path: "warehouses", permission: "warehouses", title: "Warehouses", one: "warehouse", parent: BRANCH },
  { path: "devices", permission: "devices", title: "Devices", one: "device", code: ["device_code", "Device code"],
    parent: { field: "register_id", path: "registers", label: "Register" } },
  { path: "legal-entities", permission: "legal_entities", title: "Legal entities", one: "legal entity" },
];

const EXTRA: Record<string, { label: string }> = {
  branches: { label: "Hours" },
  "legal-entities": { label: "Tax registrations" },
};

function Section({ kind, version, changed }: { kind: Kind; version: number; changed: () => void }) {
  const { can } = useSession();
  const rows = useData<any[]>(`/${kind.path}?v=${version}`);
  const parents = useData<any[]>(kind.parent ? `/${kind.parent.path}?v=${version}` : null);
  const [editing, setEditing] = useState<any>();
  const [detail, setDetail] = useState<any>();
  const action = useAction();
  // reload before a dialog closes, so reopening it never shows the old values
  const saved = async () => { await rows.reload(); changed(); };
  const parentName = (id: string) => parents.data?.find((p) => p.id === id)?.name ?? "";
  const isNew = editing && !editing.id;

  return (
    <section className="card stack">
      <div className="row spread">
        <h2>{kind.title}</h2>
        {can(`${kind.permission}.create`) && (!kind.parent || !!parents.data?.length) &&
          <button type="button" onClick={() => setEditing({})}>{t("common.add")} {kind.one}</button>}
      </div>
      {action.error && <Problem text={action.error} />}
      <DataTable caption={kind.title} rows={rows.data} error={rows.error} columns={[
        { key: "name", header: t("common.name") },
        ...(kind.code ? [{ key: kind.code[0], header: kind.code[1] }] : []),
        ...(kind.parent && kind.parent.path !== "legal-entities"
          ? [{ key: kind.parent.field, header: kind.parent.label, render: (r: any) => parentName(r[kind.parent!.field]) }]
          : []),
        ...(can(`${kind.permission}.edit`) ? [{ key: "actions", header: t("common.actions"), render: (r: any) => (
          <span className="row">
            {EXTRA[kind.path] && (
              <button type="button" className="secondary" aria-label={`${EXTRA[kind.path].label} for ${r.name}`}
                onClick={() => setDetail(r)}>{EXTRA[kind.path].label}</button>
            )}
            <button type="button" className="secondary" aria-label={`${t("common.edit")} ${r.name}`}
              onClick={() => setEditing(r)}>{t("common.edit")}</button>
            <button type="button" className="secondary" aria-label={`${t("common.archive")} ${r.name}`}
              onClick={() => action.run(async () => { await api(`/${kind.path}/${r.id}/archive`, { method: "POST" }); changed(); })}>
              {t("common.archive")}
            </button>
          </span>
        ) }] : []),
      ]} />
      {detail && (kind.path === "branches"
        ? <HoursDialog branch={detail} onClose={() => setDetail(undefined)} onSaved={saved} />
        : <TaxDialog entity={detail} onClose={() => setDetail(undefined)} onSaved={saved} />)}
      {editing && (
        <FormDialog title={`${isNew ? t("common.add") : t("common.edit")} ${kind.one}`} onClose={() => setEditing(undefined)}
          onSubmit={async (values) => {
            await api(isNew ? `/${kind.path}` : `/${kind.path}/${editing.id}`,
              { body: values, method: isNew ? "POST" : "PATCH" });
            await saved();
          }}>
          {isNew && kind.parent && <Select label={kind.parent.label} name={kind.parent.field}
            options={(parents.data ?? []).map((p) => [p.id, p.name])} />}
          <Field label={t("common.name")} name="name" defaultValue={editing.name} required />
          {kind.code && (isNew || kind.code[0] === "code") &&
            <Field label={kind.code[1]} name={kind.code[0]} defaultValue={editing[kind.code[0]]} required />}
        </FormDialog>
      )}
    </section>
  );
}

export default function Organisation() {
  const { can } = useSession();
  const [version, setVersion] = useState(0);
  return (
    <>
      <h1>{t("nav.organisation")}</h1>
      {can("tenant.edit") && <BusinessProfile />}
      {KINDS.filter((k) => can(`${k.permission}.view`)).map((k) =>
        <Section key={k.path} kind={k} version={version} changed={() => setVersion((v) => v + 1)} />)}
    </>
  );
}
