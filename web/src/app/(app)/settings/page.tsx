"use client";
import { MESSAGE_LANGUAGES } from "@/lib/languages";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { toDataUrl } from "@/lib/files";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { BusinessData } from "./BusinessData";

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
        "security.email_sign_in": v.link === "yes",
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
      <Select label="Sign in by emailed link" name="link" defaultValue={value("security.email_sign_in") ? "yes" : "no"}
        options={[["no", "No"], ["yes", "Yes"]]} />
      <Field label="Allowed networks" name="allow" defaultValue={value("security.ip_allowlist").join(", ")}
        hint="Comma separated, for example 203.0.113.0/24. Empty allows any." />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save security</button>
    </form>
  );
}

function SalesRules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  const onOff: [string, string][] = [["off", "Off"], ["on", "On"]];
  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      setSaved(false);
      const next: Record<string, unknown> = {
        "pos.discount_limit_percent": Number(v.limit),
        "pos.sale_fields": v.fields.split(",").map((s) => s.trim()).filter(Boolean),
        "sales.orders_enabled": v.orders === "on",
        "sales.invoices_enabled": v.invoices === "on",
        "sales.quote_valid_days": Number(v.days),
        "messages.language": v.language,
        "invoice.footer": v.footer,
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (JSON.stringify(wanted) !== JSON.stringify(value(key)))
          await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Sales</h2>
      <Field label="Discount a cashier may give without approval (%)" name="limit" type="number" min={0} max={100}
        defaultValue={value("pos.discount_limit_percent")} required />
      <Field label="Extra sale fields" name="fields" hint="Comma separated, for example Table, Vehicle number"
        defaultValue={value("pos.sale_fields").join(", ")} />
      <Field label="Keep quoted prices for (days)" name="days" type="number" min={1} max={365}
        defaultValue={value("sales.quote_valid_days")} required />
      <Select label="Sales orders" name="orders" options={onOff}
        defaultValue={value("sales.orders_enabled") ? "on" : "off"} />
      <Select label="Invoices" name="invoices" options={onOff}
        defaultValue={value("sales.invoices_enabled") ? "on" : "off"} />
      <Field label="Text at the foot of invoices" name="footer" maxLength={500} defaultValue={value("invoice.footer")} />
      <Select label="Language of messages to customers" name="language" defaultValue={value("messages.language")}
        options={MESSAGE_LANGUAGES} />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save sales rules</button>
    </form>
  );
}

const METHODS: [string, string][] = [["cash", "Cash"], ["card", "Card (shop's own machine)"], ["qr", "QR / UPI"],
  ["bank", "Bank transfer"], ["gift_card", "Gift card"], ["credit", "Customer credit"],
  ["terminal", "Card terminal (simulated)"]];

function PaymentRules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  const on: string[] = value("payments.methods");
  const custom = on.filter((m) => !METHODS.some(([key]) => key === m));
  const fees = Object.entries(value("payments.fees")).map(([k, v]) => `${k}: ${v}`).join(", ");
  const list = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);
  return (
    <form className="card" onSubmit={action.submit(async (v, form) => {
      setSaved(false);
      const next: Record<string, unknown> = {
        "payments.methods": [...form.getAll("method"), ...list(v.custom)],
        "payments.require_reference": list(v.references),
        "payments.fees": Object.fromEntries(list(v.fees).map((f) => f.split(":").map((s) => s.trim()))),
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (JSON.stringify(wanted) !== JSON.stringify(value(key)))
          await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Payments</h2>
      <fieldset className="stack">
        <legend>Ways to pay</legend>
        {METHODS.map(([key, label]) => (
          <label className="check" key={key}>
            <input type="checkbox" name="method" value={key} defaultChecked={on.includes(key)} />{label}
          </label>
        ))}
      </fieldset>
      <Field label="Other ways to pay" name="custom" defaultValue={custom.join(", ")}
        hint="Comma separated, for example Meal voucher" />
      <Field label="Ask for a reference" name="references" defaultValue={value("payments.require_reference").join(", ")}
        hint="Method keys, for example card, bank" />
      <Field label="Fees in percent" name="fees" defaultValue={fees} hint="For example card: 2.5, qr: 1" />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save payment rules</button>
    </form>
  );
}

function ShiftRules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  return (
    <form className="card" onSubmit={action.submit(async (_, form) => {
      setSaved(false);
      for (const key of ["pos.require_shift", "pos.blind_count"]) {
        const wanted = form.get(key) === "on";
        if (wanted !== value(key)) await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Shifts</h2>
      <label className="check">
        <input type="checkbox" name="pos.require_shift" defaultChecked={value("pos.require_shift")} />
        A shift must be open before selling
      </label>
      <label className="check">
        <input type="checkbox" name="pos.blind_count" defaultChecked={value("pos.blind_count")} />
        Cashiers count before seeing the expected cash
      </label>
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save shift rules</button>
    </form>
  );
}

function ReturnRules() {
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
        "returns.window_days": Number(v.days), "returns.cashier_limit": v.limit.trim(),
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (wanted !== value(key)) await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Returns</h2>
      <Field label="Days to return" name="days" type="number" min={0} defaultValue={value("returns.window_days")}
        hint="0 means no limit. Later returns need a manager." />
      <Field label="Cashier may refund up to" name="limit" inputMode="decimal"
        defaultValue={value("returns.cashier_limit")} hint="For cashiers without the refund permission" />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save return rules</button>
    </form>
  );
}

function StockRules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  return (
    <form className="card" onSubmit={action.submit(async (v, form) => {
      setSaved(false);
      const next: Record<string, unknown> = {
        "inventory.costing_method": v.costing, "inventory.allow_negative": form.has("negative"),
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (wanted !== value(key)) await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Stock</h2>
      <Select label="Value stock by" name="costing" defaultValue={value("inventory.costing_method")}
        options={[["average", "Weighted average cost"], ["fifo", "First in, first out"],
          ["specific", "Actual cost of each serial number"]]} />
      <label className="check"><input type="checkbox" name="negative" defaultChecked={value("inventory.allow_negative")} />
        Allow stock to go below zero when recording movements</label>
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save stock rules</button>
    </form>
  );
}

function LoyaltyRules() {
  const settings = useData("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return <Loading />;
  const value = (key: string) =>
    settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  const tiers = value("loyalty.tiers").map((t: any) => `${t.name}: ${t.min_spend}: ${t.multiplier}`).join(", ");
  return (
    <form className="card" onSubmit={action.submit(async (v, form) => {
      setSaved(false);
      const next: Record<string, unknown> = {
        "loyalty.enabled": form.has("enabled"), "loyalty.earn_rate": v.rate.trim(),
        "loyalty.point_value": v.value.trim(), "loyalty.referral_points": Number(v.referral),
        "loyalty.tiers": v.tiers.split(",").map((s) => s.trim()).filter(Boolean).map((s) => {
          const [name, min_spend = "0", multiplier = "1"] = s.split(":").map((part) => part.trim());
          return { name, min_spend, multiplier };
        }),
      };
      for (const [key, wanted] of Object.entries(next)) {
        if (JSON.stringify(wanted) !== JSON.stringify(value(key)))
          await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Loyalty</h2>
      <label className="check"><input type="checkbox" name="enabled" defaultChecked={value("loyalty.enabled")} />
        Customers earn points</label>
      <Field label="Points per unit spent" name="rate" inputMode="decimal" defaultValue={value("loyalty.earn_rate")} />
      <Field label="Value of one point" name="value" inputMode="decimal" defaultValue={value("loyalty.point_value")} />
      <Field label="Referral bonus points" name="referral" type="number" min={0}
        defaultValue={value("loyalty.referral_points")} />
      <Field label="Tiers" name="tiers" defaultValue={tiers}
        hint="Name: spend in a year: earning multiplier. For example Gold: 1000: 2" />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save loyalty rules</button>
    </form>
  );
}

const PREFIXES: [string, string][] = [["receipt", "Till receipts"], ["quote", "Quotes"], ["order", "Sales orders"],
  ["invoice", "Invoices"], ["credit_note", "Credit notes"]];

function Numbering() {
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
      const keys = [...PREFIXES.map(([key]) => `numbering.${key}_prefix`), "tax.region"];
      for (const key of keys) {
        const wanted = v[key].trim();
        if (wanted !== value(key)) await api(`/settings/${key}`, { method: "PUT", body: { value: wanted } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Document numbers</h2>
      {PREFIXES.map(([key, label]) => <Field key={key} label={`${label} start with`} name={`numbering.${key}_prefix`}
        maxLength={10} defaultValue={value(`numbering.${key}_prefix`)} />)}
      <Field label="Your state or region code" name="tax.region" maxLength={10} defaultValue={value("tax.region")}
        hint="Customers elsewhere are charged IGST instead of CGST and SGST" />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save numbering</button>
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
        {can("settings.edit") && <SalesRules />}
        {can("settings.edit") && <Numbering />}
        {can("settings.edit") && <PaymentRules />}
        {can("settings.edit") && <ShiftRules />}
        {can("settings.edit") && <ReturnRules />}
        {can("settings.edit") && <StockRules />}
        {can("settings.edit") && <LoyaltyRules />}
        {can("security.administer") && <SecurityRules />}
        {(can("tenant.export") || can("tenant.administer")) && <BusinessData />}
      </div>
    </>
  );
}
