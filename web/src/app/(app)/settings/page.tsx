"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { BusinessData } from "./BusinessData";

const toDataUrl = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result as string);
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

function Appearance() {
  const { tenant, can, refresh } = useSession();
  const action = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <form className="card" onSubmit={action.submit(async (v, form) => {
      setSaved(false);
      const logo = form.get("logo") as File;
      await api("/tenant", { method: "PATCH", body: { branding: {
        theme: v.theme,
        ...(v.accent ? { accent: v.accent } : {}),
        ...(logo.size ? { logo: await toDataUrl(logo) } : {}),
      } } });
      await refresh();
      setSaved(true);
    })}>
      <h2>Appearance</h2>
      <Select label="Theme" name="theme" defaultValue={tenant.branding?.theme ?? "fresh"}
        options={[["fresh", "Fresh Green"], ["modern", "Modern Green"], ["orange", "Warm Orange"]]} />
      <Field label="Accent colour (optional)" name="accent" placeholder="#1D4ED8" pattern="#[0-9A-Fa-f]{6}"
        defaultValue={tenant.branding?.accent ?? ""} hint="Dark enough for white text" />
      <Field label="Logo (PNG or JPEG, under 200 KB)" name="logo" type="file" accept="image/png,image/jpeg" />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      {can("tenant.edit") && <button disabled={action.busy}>Save appearance</button>}
    </form>
  );
}

function SecurityRules() {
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
        "security.mfa_required": v.mfa === "yes",
        "security.idle_minutes": Number(v.idle),
        "security.ip_allowlist": v.allow.split(",").map((s) => s.trim()).filter(Boolean),
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (JSON.stringify(wanted) !== JSON.stringify(value(key)))
          await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Sign-in security</h2>
      <Select label="Require two-step sign-in" name="mfa" defaultValue={value("security.mfa_required") ? "yes" : "no"}
        options={[["no", "No"], ["yes", "Yes, for everyone"]]} />
      <Field label="Sign out after idle minutes" name="idle" type="number" min={5} max={1440}
        defaultValue={value("security.idle_minutes")} required />
      <Field label="Allowed networks" name="allow" defaultValue={value("security.ip_allowlist").join(", ")}
        hint="Comma separated, for example 203.0.113.0/24. Empty allows any." />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save security</button>
    </form>
  );
}

export default function Settings() {
  const { can } = useSession();
  return (
    <>
      <h1>{t("nav.settings")}</h1>
      <div className="cards">
        <Appearance />
        {can("security.administer") && <SecurityRules />}
        {(can("tenant.export") || can("tenant.administer")) && <BusinessData />}
      </div>
    </>
  );
}
