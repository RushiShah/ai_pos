"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Badge, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { productLabel } from "../products/ProductDialog";

const KINDS: [string, string][] = [["percent", "Percent off"], ["amount", "Amount off"], ["buy_get", "Buy some, get some"],
  ["bundle", "Set of products for one price"]];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const CHANNELS: [string, string][] = [["in_store", "In store"], ["self_checkout", "Self-checkout"], ["phone", "Phone order"], ["delivery", "Delivery"],
  ["online", "Online"]];
const local = (iso?: string | null) => (iso ? new Date(new Date(iso).getTime() - new Date(iso).getTimezoneOffset() * 60000)
  .toISOString().slice(0, 16) : "");
const instant = (value: string) => (value ? new Date(value).toISOString() : null);

function Picker({ label, name, options, chosen }: { label: string; name: string; options: [string, string][]; chosen: string[] }) {
  if (!options.length) return null;
  return <Select label={label} name={name} multiple size={Math.min(options.length, 6)} defaultValue={chosen} options={options}
    hint="Choose none for all" />;
}

function PromotionForm({ row, onClose, onSaved }: { row: any; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const [kind, setKind] = useState<string>(row.kind ?? "percent");
  const products = useData<any[]>("/products");
  const categories = useData<any[]>("/categories");
  const branches = useData<any[]>("/branches");
  const value = { percent: "Percent off", amount: "Amount off", buy_get: "Percent off the free ones (100 is free)",
    bundle: "Price of the set" }[kind]!;
  return (
    <FormDialog title={row.id ? "Edit offer" : "Add offer"} onClose={onClose} onSubmit={async (v, form) => {
      const body = {
        name: v.name, kind, value: v.value, apply_to: v.apply_to ?? "line", priority: Number(v.priority),
        stackable: form.has("stackable"), active: form.has("active"), code: v.code.trim() || null,
        product_ids: form.getAll("product_ids"), category_ids: form.getAll("category_ids"),
        branch_ids: form.getAll("branch_ids"), channels: form.getAll("channels"),
        weekdays: form.getAll("weekdays").map(Number),
        customer_groups: v.customer_groups.split(",").map((s) => s.trim()).filter(Boolean),
        time_from: v.time_from || null, time_to: v.time_to || null,
        starts_at: instant(v.starts_at), ends_at: instant(v.ends_at),
        min_quantity: v.min_quantity || "0", min_total: v.min_total || "0",
        buy: Number(v.buy || 0), get: Number(v.get || 0),
        usage_limit: v.usage_limit ? Number(v.usage_limit) : null,
        per_customer_limit: v.per_customer_limit ? Number(v.per_customer_limit) : null,
      };
      await api(row.id ? `/promotions/${row.id}` : "/promotions", { body, method: row.id ? "PATCH" : "POST" });
      await onSaved();
    }}>
      <Field label="Name on the receipt" name="name" defaultValue={row.name} required maxLength={200} />
      <Select label="Kind of offer" value={kind} onChange={(e) => setKind(e.target.value)} options={KINDS} />
      <Field label={value} name="value" inputMode="decimal" defaultValue={row.value} required />
      {kind === "amount" && <Select label="Taken off" name="apply_to" defaultValue={row.apply_to}
        options={[["line", "Each item"], ["order", "The whole sale"]]} />}
      {kind === "buy_get" && <div className="row">
        <Field label="Buy" name="buy" type="number" min={1} defaultValue={row.buy || 1} required />
        <Field label="Get" name="get" type="number" min={1} defaultValue={row.get || 1} required />
      </div>}
      {products.data && <Picker label="Products" name="product_ids" chosen={row.product_ids ?? []}
        options={products.data.map((p) => [p.id, productLabel(p)])} />}
      {categories.data && <Picker label="Categories" name="category_ids" chosen={row.category_ids ?? []}
        options={categories.data.map((c) => [c.id, c.name])} />}
      {branches.data && <Picker label="Branches" name="branch_ids" chosen={row.branch_ids ?? []}
        options={branches.data.map((b) => [b.id, b.name])} />}
      <Picker label="Order types" name="channels" chosen={row.channels ?? []} options={CHANNELS} />
      <Picker label="Days of the week" name="weekdays" chosen={(row.weekdays ?? []).map(String)}
        options={DAYS.map((d, i) => [String(i), d])} />
      <Field label="Customer groups" name="customer_groups" defaultValue={(row.customer_groups ?? []).join(", ")}
        hint="Price group names, comma separated. Empty for everyone" />
      <div className="row">
        <Field label="From time" name="time_from" type="time" defaultValue={row.time_from ?? ""} />
        <Field label="To time" name="time_to" type="time" defaultValue={row.time_to ?? ""} />
      </div>
      <div className="row">
        <Field label="Starts" name="starts_at" type="datetime-local" defaultValue={local(row.starts_at)} />
        <Field label="Ends" name="ends_at" type="datetime-local" defaultValue={local(row.ends_at)} />
      </div>
      <Field label="Minimum quantity" name="min_quantity" inputMode="decimal" defaultValue={Number(row.min_quantity) ? row.min_quantity : ""} />
      <Field label="Minimum sale value" name="min_total" inputMode="decimal" defaultValue={Number(row.min_total) ? row.min_total : ""} />
      <Field label="Coupon code" name="code" defaultValue={row.code ?? ""} hint="Empty if the offer applies by itself" />
      <Field label="Times it can be used" name="usage_limit" type="number" min={1} defaultValue={row.usage_limit ?? ""} />
      <Field label="Times per customer" name="per_customer_limit" type="number" min={1} defaultValue={row.per_customer_limit ?? ""} />
      <Field label="Priority" name="priority" type="number" min={0} defaultValue={row.priority ?? 100} required
        hint="Lowest number applies first" />
      <label className="check"><input type="checkbox" name="stackable" defaultChecked={row.stackable ?? true} />
        Can combine with other offers</label>
      <label className="check"><input type="checkbox" name="active" defaultChecked={row.active ?? true} />Running</label>
    </FormDialog>
  );
}

function Campaigns() {
  const { can } = useSession();
  const past = useData<any[]>("/campaigns");
  const action = useAction();
  const [done, setDone] = useState("");
  return (
    <section className="card stack">
      <h2>Campaigns</h2>
      <p>Messages go only to customers who agreed to receive them. Sending is simulated.</p>
      {can("promotions.create") && <form className="stack" onSubmit={action.submit(async (v) => {
        setDone("");
        const segment = { group: v.group || null, birthday_month: v.month ? Number(v.month) : null,
          inactive_days: v.inactive ? Number(v.inactive) : null };
        const sent = await api<any>("/campaigns", { body: { name: v.name, channel: v.channel, message: v.message, segment } });
        setDone(`Sent to ${sent.recipients} customer(s)`);
        await past.reload();
      })}>
        <Field label="Campaign name" name="name" required maxLength={200} />
        <Select label="Send by" name="channel" options={[["email", "Email"], ["sms", "SMS"]]} />
        <TextArea label="Message" name="message" required maxLength={1000} />
        <Field label="Only this price group" name="group" />
        <Field label="Only birthdays in month (1 to 12)" name="month" type="number" min={1} max={12} />
        <Field label="Only not seen for days" name="inactive" type="number" min={1} />
        {action.error && <Problem text={action.error} />}
        {done && <Notice text={done} />}
        <button disabled={action.busy}>Send campaign</button>
      </form>}
      <DataTable caption="Sent campaigns" rows={past.data} error={past.error} columns={[
        { key: "name", header: t("common.name") }, { key: "channel", header: "By" },
        { key: "recipients", header: "Sent to" },
        { key: "created_at", header: "When", render: (c) => new Date(c.created_at).toLocaleString() },
      ]} />
    </section>
  );
}

export default function Promotions() {
  const { can } = useSession();
  const rows = useData<any[]>("/promotions");
  const [editing, setEditing] = useState<any>();
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.promotions")}</h1>
        {can("promotions.create") && <button type="button" onClick={() => setEditing({})}>Add offer</button>}
      </div>
      <section className="card">
        <DataTable caption={t("nav.promotions")} rows={rows.data} error={rows.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "kind", header: "Kind", render: (p) => KINDS.find(([k]) => k === p.kind)?.[1] },
          { key: "value", header: "Value" },
          { key: "code", header: "Coupon" },
          { key: "used", header: "Used" },
          { key: "given", header: "Given away" },
          { key: "active", header: "State", render: (p) => <Badge tone={p.active ? "good" : "warn"}>{p.active ? "Running" : "Stopped"}</Badge> },
          { key: "actions", header: t("common.actions"), render: (p) => can("promotions.edit") ?
            <button type="button" className="secondary" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>
              {t("common.edit")}</button> : null },
        ]} />
      </section>
      <Campaigns />
      {editing && <PromotionForm row={editing} onClose={() => setEditing(undefined)} onSaved={rows.reload} />}
    </>
  );
}
