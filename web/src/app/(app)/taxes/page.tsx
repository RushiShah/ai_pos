"use client";
import { Government } from "./Government";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api, ApiError } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

/** "VAT: 16" or "PST: 10 compound", one per line. */
function parseTaxes(text: string) {
  return text.split("\n").map((l) => l.trim()).filter(Boolean).map((line) => {
    const match = /^(.+?):\s*([\d.]+)\s*%?\s*(compound)?$/i.exec(line);
    if (!match) throw new ApiError(422, "tax", `Write "name: rate" for: ${line}`);
    return { name: match[1].trim(), rate: match[2], compound: !!match[3] };
  });
}
const describe = (components: any[]) =>
  components.map((c) => `${c.name} ${Number(c.rate)}%${c.compound ? " (compound)" : ""}`).join(", ") || "No tax";

function Rules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;

  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      setSaved(false);
      const next: Record<string, unknown> = {
        "tax.prices_include_tax": v.inclusive === "yes", "tax.rounding_mode": v.mode,
        "tax.rounding_level": v.level, "tax.cash_rounding_step": v.step,
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (wanted !== value(key)) await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Tax rules</h2>
      <Select label="Prices include tax" name="inclusive" defaultValue={value("tax.prices_include_tax") ? "yes" : "no"}
        options={[["no", "No, tax is added"], ["yes", "Yes"]]} />
      <Select label="Rounding" name="mode" defaultValue={value("tax.rounding_mode")}
        options={[["half_up", "Half up"], ["half_even", "Half to even"]]} />
      <Select label="Round tax" name="level" defaultValue={value("tax.rounding_level")}
        options={[["line", "On each line"], ["total", "On the total"]]} />
      <Field label="Round cash totals to" name="step" inputMode="decimal" defaultValue={value("tax.cash_rounding_step")}
        hint="For example 0.05. Use 0 for none." />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save tax rules</button>
    </form>
  );
}

function CountryPack({ done }: { done: () => void }) {
  const packs = useData<any[]>("/country-packs");
  const action = useAction();
  const [chosen, setChosen] = useState("");
  const [added, setAdded] = useState<number>();
  if (packs.error) return <Problem text={packs.error} />;
  if (!packs.data) return <Loading />;
  const code = chosen || packs.data.find((p) => p.suggested)?.code || packs.data[0].code;
  const pack = packs.data.find((p) => p.code === code)!;
  return (
    <section className="card stack">
      <h2>Start from a country</h2>
      <p>{pack.warning}</p>
      <Select label="Country pack" value={code} onChange={(e) => { setChosen(e.target.value); setAdded(undefined); }}
        options={packs.data.map((p): [string, string] => [p.code, p.country])} />
      <p>Adds: {pack.categories.join(", ")}. Invoices are titled “{pack.invoice_title}”, tax numbers are labelled
        “{pack.number_label}”, and prices {pack.prices_include_tax ? "include" : "do not include"} tax.</p>
      {action.error && <Problem text={action.error} />}
      {added !== undefined && <Notice text={`Applied. ${added} tax categories added.`} />}
      <button type="button" className="secondary" disabled={action.busy} onClick={() => action.run(async () => {
        setAdded((await api(`/country-packs/${code}/apply`, { method: "POST" })).added);
        done();
      })}>Apply this pack</button>
    </section>
  );
}

export default function Taxes() {
  const { can } = useSession();
  const categories = useData<any[]>("/tax-categories");
  const [editing, setEditing] = useState<any>();
  const today = new Date().toLocaleDateString("en-CA");
  const current = (rates: any[]) => [...rates].reverse().find((r) => r.effective_from <= today);

  return (
    <>
      <div className="row spread">
        <h1>{t("nav.taxes")}</h1>
        {can("taxes.edit") && <button type="button" onClick={() => setEditing({})}>Add tax category</button>}
      </div>
      <p>Set the taxes your country requires. Check them with your accountant.</p>
      <section className="card">
        <DataTable caption={t("nav.taxes")} rows={categories.data} error={categories.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "now", header: "Charged today", render: (c) => describe(current(c.rates)?.components ?? []) },
          { key: "next", header: "Changes", render: (c) => c.rates.filter((r: any) => r.effective_from > today)
            .map((r: any) => `${r.effective_from}: ${describe(r.components)}`).join("; ") || "None planned" },
          ...(can("taxes.edit") ? [{ key: "actions", header: t("common.actions"), render: (c: any) => (
            <button type="button" className="secondary" aria-label={`New rate for ${c.name}`}
              onClick={() => setEditing(c)}>New rate</button>
          ) }] : []),
        ]} />
      </section>
      {can("taxes.edit") && can("settings.edit") && <CountryPack done={() => void categories.reload()} />}
      {can("settings.edit") && can("settings.view") && <Rules />}
      {can("taxes.view") && <Government />}
      {editing && (
        <FormDialog title={editing.id ? `New rate: ${editing.name}` : "Add tax category"}
          onClose={() => setEditing(undefined)} onSubmit={async (v) => {
            const body = { effective_from: v.effective_from, components: parseTaxes(v.taxes) };
            await api(editing.id ? `/tax-categories/${editing.id}/rates` : "/tax-categories",
              { body: editing.id ? body : { ...body, name: v.name } });
            await categories.reload();
          }}>
          {!editing.id && <Field label={t("common.name")} name="name" required />}
          <TextArea label="Taxes" name="taxes" hint="One per line, as name: rate. Add 'compound' to tax the taxes above." />
          <Field label="Applies from" name="effective_from" type="date" defaultValue={today} required />
        </FormDialog>
      )}
    </>
  );
}
