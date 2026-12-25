"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const LIMITS: [string, string][] = [["branches", "Branches"], ["users", "Users"], ["registers", "Registers"],
  ["modules", "Industry modules"], ["storage_mb", "Image storage (MB)"], ["ai_requests", "Assistant questions a month"]];
const STATES: Record<string, string> = { trialing: "On trial", active: "Active", grace: "Trial ended: choose a plan",
  past_due: "Payment overdue", lapsed: "Ended: choose a plan to add anything new" };

export default function Billing() {
  const { canEverywhere } = useSession();
  const owner = canEverywhere("tenant.administer");
  const current = useData<any>("/subscription");
  const plans = useData<any[]>("/plans");
  const invoices = useData<any[]>(owner ? "/subscription/invoices" : null);
  const access = useData<any>(owner ? "/support-access" : null);
  const action = useAction();
  const [done, setDone] = useState("");
  const change = (label: string, path: string, options: { method?: string; body?: unknown }) => action.run(async () => {
    setDone("");
    await api(path, options);
    await Promise.all([current.reload(), invoices.reload(), access.reload()]);
    setDone(label);
  });
  if (current.error) return <Problem text={current.error} />;
  const now = current.data;
  if (!now || !plans.data) return <Loading />;

  return (
    <>
      <h1>{t("nav.billing")}</h1>
      {done && <Notice text={done} />}
      {action.error && <Problem text={action.error} />}
      <section className="card stack">
        <h2>{now.plan_name} plan</h2>
        <p><strong>{STATES[now.status]}</strong> · until {now.period_end}
          {now.cancel_at_period_end && " · will not renew"}. Your till keeps selling whatever the state.</p>
        <p>Payments are simulated until a payment provider is connected.</p>
        <DataTable caption="Use of your plan" rows={LIMITS.map(([id, name]) =>
          ({ id, name, used: now.usage[id], allowed: now.limits[id] }))}
          columns={[{ key: "name", header: "What" }, { key: "used", header: "Used" }, { key: "allowed", header: "Allowed" }]} />
      </section>
      <section className="card stack">
        <h2>Compare plans</h2>
        <DataTable caption="Plans" rows={plans.data.map((p) => ({ id: p.key, name: p.name,
          monthly: `${p.currency} ${p.monthly}`, annual: `${p.currency} ${p.annual}`, ...p.limits }))}
          columns={[{ key: "name", header: "Plan" }, { key: "monthly", header: "Monthly" }, { key: "annual", header: "Annual" },
            ...LIMITS.map(([key, header]) => ({ key, header }))]} />
        {owner && <form className="row end" onSubmit={action.submit(async (v) => {
          await change("Plan changed", "/subscription/change", { body: v });
        })}>
          <Select label="Plan" name="plan" defaultValue={now.plan}
            options={plans.data.map((p): [string, string] => [p.key, p.name])} />
          <Select label="Billed" name="cycle" options={[["monthly", "Monthly"], ["annual", "Annually"]]} />
          <Field label="Payment reference" name="payment_reference" required minLength={2} maxLength={100}
            hint="Simulated. A reference containing “decline” is refused." />
          <button disabled={action.busy}>Choose plan</button>
        </form>}
        {owner && now.status === "active" && !now.cancel_at_period_end && <button type="button" className="secondary"
          onClick={() => change("Will not renew", "/subscription/cancel", { method: "POST" })}>Do not renew</button>}
      </section>
      {owner && <>
        <section className="card stack">
          <h2>Invoices</h2>
          <DataTable caption="Subscription invoices" rows={invoices.data} error={invoices.error} columns={[
            { key: "number", header: "Invoice" }, { key: "period_start", header: "From" }, { key: "period_end", header: "To" },
            { key: "plan", header: "Plan" }, { key: "amount", header: "Amount" }, { key: "currency", header: "Currency" },
            { key: "status", header: "Status" }]} />
        </section>
        <section className="card stack">
          <h2>Support access</h2>
          <p>The service operator cannot see your records unless you allow it, and every look is written to your audit log.</p>
          {access.data?.granted ? <>
            <p>Allowed until {new Date(access.data.granted.expires_at).toLocaleString()}: {access.data.granted.reason}</p>
            <button type="button" className="secondary"
              onClick={() => change("Access withdrawn", "/support-access", { method: "DELETE" })}>Withdraw access</button>
          </> : <form className="row end" onSubmit={action.submit(async (v) => {
            await change("Access allowed", "/support-access", { body: { hours: Number(v.hours), reason: v.reason } });
          })}>
            <Field label="For how many hours" name="hours" type="number" min={1} max={72} defaultValue={4} required />
            <Field label="What should they look at?" name="reason" required minLength={3} maxLength={500} />
            <button className="secondary" disabled={action.busy}>Allow support access</button>
          </form>}
        </section>
      </>}
    </>
  );
}
