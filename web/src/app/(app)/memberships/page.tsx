"use client";
import { useState } from "react";
import { Tabs, useBranch } from "@/components/Branch";
import { CustomerPick } from "@/components/Pickers";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Memberships() {
  const { branchId, picker } = useBranch();
  const [tab, setTab] = useState("members");
  return (
    <>
      <h1>{t("nav.memberships")}</h1>
      {picker}
      <Tabs label="Membership sections" value={tab} onChange={setTab}
        tabs={[["members", "Members and door"], ["classes", "Classes"], ["plans", "Plans"]]} />
      {branchId && tab === "members" && <Members key={branchId} branchId={branchId} />}
      {branchId && tab === "classes" && <Classes key={branchId} branchId={branchId} />}
      {tab === "plans" && <Plans />}
    </>
  );
}

function Members({ branchId }: { branchId: string }) {
  const rows = useData<any[]>(`/gym/memberships?branch_id=${branchId}`);
  const plans = useData<any[]>("/gym/plans");
  const action = useAction();
  const [done, setDone] = useState("");
  const [door, setDoor] = useState<any>();

  const act = (id: string, path: string, body?: object) => action.run(async () => {
    setDone("");
    const got = await api<any>(`/gym/memberships/${id}/${path}`, { method: "POST", body });
    if (got.bill) setDone(`${got.bill.number} for ${got.bill.total} is waiting at the till.`);
    await rows.reload();
  });

  return (
    <section className="card stack">
      <h2>Door</h2>
      <form className="row end" onSubmit={action.submit(async (v) => {
        setDoor(undefined);
        setDoor(await api("/gym/checkin", { body: { branch_id: branchId, code: v.code } }));
      })}>
        <Field label="Member code or phone" name="code" required autoComplete="off" />
        <button disabled={action.busy}>Check in</button>
      </form>
      {door && (door.allowed ? <Notice text={`Welcome, ${door.name}. Door opened (simulated).`} />
        : <Problem text={`${door.name} cannot come in: ${door.reason}.`} />)}

      <h2>New member</h2>
      <form className="row end" onSubmit={action.submit(async (v) => {
        setDone("");
        const got = await api<any>("/gym/memberships", { body: { branch_id: branchId, customer_id: v.customer_id,
          plan_id: v.plan, auto_renew: !!v.auto } });
        setDone(`Member code ${got.code}. Take ${got.bill.total} on ${got.bill.number} at the till.`);
        await rows.reload();
      })}>
        <CustomerPick />
        <Select label="Plan" name="plan" required options={[["", "Choose"],
          ...(plans.data ?? []).map((p): [string, string] => [p.id, `${p.name} · ${p.price}`])]} />
        <label className="row"><input type="checkbox" name="auto" /> Renew automatically</label>
        <button disabled={action.busy}>Sign up</button>
      </form>
      {done && <Notice text={done} />}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Members" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: t("common.name") }, { key: "code", header: "Code" }, { key: "plan", header: "Plan" },
        { key: "state", header: "State" }, { key: "ends", header: "Until" },
        { key: "act", header: "Actions", render: (m: any) => m.state === "cancelled" ? "" : <span className="row">
          <button type="button" className="secondary" disabled={!!m.bill} onClick={() => act(m.id, "renew")}>Renew</button>
          <button type="button" className="secondary" disabled={m.state !== "active"}
            onClick={() => act(m.id, "freeze", { days: 14 })}>Freeze 14 days</button>
          <button type="button" className="secondary"
            onClick={() => act(m.id, "cancel", { reason: "Member asked to cancel" })}>Cancel</button>
        </span> },
      ]} />
    </section>
  );
}

function Classes({ branchId }: { branchId: string }) {
  const rows = useData<any[]>(`/gym/classes?branch_id=${branchId}`);
  const members = useData<any[]>(`/gym/memberships?branch_id=${branchId}`);
  const action = useAction();
  const run = (path: string, body?: object) => action.run(async () => {
    await api(path, { method: "POST", body });
    await rows.reload();
  });
  return (
    <section className="card stack">
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/gym/classes", { body: { branch_id: branchId, name: v.name,
          starts_at: new Date(v.at).toISOString(), minutes: Number(v.minutes), capacity: Number(v.capacity) } });
        await rows.reload();
      })}>
        <Field label="Class name" name="name" required maxLength={200} />
        <Field label="Date and time" name="at" type="datetime-local" required />
        <Field label="Minutes" name="minutes" type="number" min={5} defaultValue={45} required />
        <Field label="Places" name="capacity" type="number" min={1} defaultValue={12} required />
        <button disabled={action.busy}>Add class</button>
      </form>
      {(action.error || rows.error) && <Problem text={(action.error || rows.error)!} />}
      {rows.data?.map((c) => (
        <section key={c.id} className="stack" aria-label={c.name}>
          <h2>{c.name} · {new Date(c.starts_at).toLocaleString()} · {c.booked}/{c.capacity}</h2>
          <ul>{c.bookings.map((b: any) => <li key={b.id} className="row">{b.name} · {b.status}
            {b.status === "booked" && <>
              <button type="button" className="secondary" onClick={() => run(`/gym/bookings/${b.id}/attended`)}>Attended</button>
              <button type="button" className="secondary" onClick={() => run(`/gym/bookings/${b.id}/cancelled`)}>Remove</button>
            </>}</li>)}</ul>
          <Select label={`Book a member on ${c.name}`} value=""
            onChange={(e) => e.target.value && run(`/gym/classes/${c.id}/book`, { membership_id: e.target.value })}
            options={[["", "Choose"], ...(members.data ?? []).filter((m) => m.state === "active")
              .map((m): [string, string] => [m.id, m.name])]} />
        </section>
      ))}
    </section>
  );
}

function Plans() {
  const { can } = useSession();
  const plans = useData<any[]>("/gym/plans");
  const action = useAction();
  return (
    <section className="card stack">
      <DataTable caption="Membership plans" rows={plans.data} error={plans.error} columns={[
        { key: "name", header: t("common.name") }, { key: "price", header: "Price" },
        { key: "period_days", header: "Days" }, { key: "grace_days", header: "Grace days" },
      ]} />
      {can("settings.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/gym/plans", { body: { name: v.name, price: v.price, period_days: Number(v.days),
          grace_days: Number(v.grace) } });
        await plans.reload();
      })}>
        <Field label="Plan name" name="name" required maxLength={200} />
        <Field label="Price per period" name="price" inputMode="decimal" required />
        <Field label="Days in a period" name="days" type="number" min={1} defaultValue={30} required />
        <Field label="Days of grace" name="grace" type="number" min={0} defaultValue={3} required />
        <button disabled={action.busy}>Add plan</button>
      </form>}
      {action.error && <Problem text={action.error} />}
    </section>
  );
}
