"use client";
import { useState } from "react";
import { Tabs, useBranch } from "@/components/Branch";
import { CustomerPick, StaffPick } from "@/components/Pickers";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { Setup } from "./Setup";

const time = (value: string) => new Date(value).toLocaleString([], { weekday: "short", day: "numeric",
  month: "short", hour: "2-digit", minute: "2-digit" });

export default function Appointments() {
  const { can } = useSession();
  const { branchId, picker } = useBranch();
  const [tab, setTab] = useState("diary");
  return (
    <>
      <h1>{t("nav.appointments")}</h1>
      {picker}
      <Tabs label="Appointment sections" value={tab} onChange={setTab}
        tabs={[["diary", "Diary"], ...(can("settings.edit") ? [["setup", "Setup"] as [string, string]] : [])]} />
      {branchId && tab === "diary" && <Diary key={branchId} branchId={branchId} />}
      {branchId && tab === "setup" && <Setup key={branchId} branchId={branchId} />}
    </>
  );
}

function Diary({ branchId }: { branchId: string }) {
  const [from, setFrom] = useState(day());
  const to = day(new Date(new Date(from || day()).getTime() + 6 * 86400000));
  const rows = useData<any[]>(from ? `/salon/appointments?branch_id=${branchId}&start=${from}&end=${to}` : null);
  const services = useData<any[]>("/salon/services");
  const resources = useData<any[]>(`/salon/resources?branch_id=${branchId}`);
  const action = useAction();
  const [done, setDone] = useState("");
  const [moving, setMoving] = useState("");

  const status = (id: string, value: string, extra = {}) => action.run(async () => {
    setDone("");
    const got = await api<any>(`/salon/appointments/${id}/status`, { body: { status: value, ...extra } });
    if (got.bill) setDone(`${got.bill.number} for ${got.bill.total} is waiting at the till.`);
    await rows.reload();
  });

  return (
    <section className="card stack">
      <h2>Book</h2>
      <form className="row end" onSubmit={action.submit(async (v) => {
        setDone("");
        const made = await api<any[]>("/salon/appointments", { body: { branch_id: branchId,
          customer_id: v.customer_id, product_id: v.service, staff_id: v.staff_id, resource_id: v.resource || null,
          starts_at: new Date(v.at).toISOString(), notes: v.notes, repeat_weeks: Number(v.every),
          times: Number(v.every) ? Number(v.times) : 1 } });
        setDone(`Booked ${made.length > 1 ? `${made.length} visits` : "one visit"}.`
          + (made[0].bill ? ` Take the deposit of ${made[0].deposit_due} on ${made[0].bill.number} at the till.` : ""));
        setFrom(day(new Date(v.at)));
        await rows.reload();
      })}>
        <CustomerPick />
        <Select label="Service" name="service" required options={[["", "Choose"],
          ...(services.data ?? []).map((s): [string, string] => [s.product_id, `${s.name} · ${s.duration_minutes} min`])]} />
        <StaffPick label="With" name="staff_id" />
        <Select label="Room or chair" name="resource" options={[["", "None"],
          ...(resources.data ?? []).map((r): [string, string] => [r.id, r.name])]} />
        <Field label="Date and time" name="at" type="datetime-local" required />
        <Select label="Repeat" name="every" options={[["0", "No"], ["1", "Every week"], ["2", "Every 2 weeks"],
          ["4", "Every 4 weeks"]]} />
        <Field label="Visits" name="times" type="number" min={1} max={26} defaultValue={1} />
        <Field label="Notes and preferences" name="notes" maxLength={500} />
        <button disabled={action.busy}>Book appointment</button>
      </form>
      {done && <Notice text={done} />}
      {(action.error || services.error) && <Problem text={(action.error || services.error)!} />}
      <Field label="Week starting" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
      <DataTable caption="Appointments" rows={rows.data} error={rows.error} columns={[
        { key: "starts_at", header: "When", render: (a: any) => time(a.starts_at) },
        { key: "customer", header: "Customer" }, { key: "service", header: "Service" },
        { key: "staff", header: "With" },
        { key: "status", header: "Status", render: (a: any) => `${a.status.replace("_", " ")}${a.payment && ` · ${a.payment}`}` },
        { key: "act", header: "Actions", render: (a: any) => ["booked", "arrived"].includes(a.status) ? <span className="row">
          {a.status === "booked" && <button type="button" className="secondary" onClick={() => status(a.id, "arrived")}>Arrived</button>}
          <button type="button" className="secondary" onClick={() => status(a.id, "completed")}>Complete and bill</button>
          <button type="button" className="secondary" onClick={() => status(a.id, "completed", { use_package: true })}>Complete on package</button>
          <button type="button" className="secondary" onClick={() => setMoving(a.id)}>Move</button>
          <button type="button" className="secondary" onClick={() => status(a.id, "cancelled")}>Cancel</button>
          <button type="button" className="secondary" onClick={() => status(a.id, "no_show")}>No show</button>
        </span> : "" },
      ]} />
      {moving && <form className="row end" onSubmit={action.submit(async (v) => {
        await api(`/salon/appointments/${moving}/reschedule`, { body: { starts_at: new Date(v.at).toISOString() } });
        setMoving("");
        await rows.reload();
      })}>
        <Field label="New date and time" name="at" type="datetime-local" required />
        <button disabled={action.busy}>Move appointment</button>
        <button type="button" className="secondary" onClick={() => setMoving("")}>Keep as it is</button>
      </form>}
    </section>
  );
}
