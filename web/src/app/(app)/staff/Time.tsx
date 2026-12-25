"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { daysAgo, daysAhead, day, hours } from "@/lib/dates";
import { useAction, useData } from "@/lib/use";

const PROBLEMS: Record<string, string> = { not_clocked_out: "No clock-out", not_clocked_in: "No clock-in",
  break_not_ended: "Break not ended" };
const names = (rows?: any[]): [string, string][] => (rows ?? []).map((r) => [r.id, r.name]);

export function Timesheets() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: daysAgo(14), end: day() });
  const rows = useData<any[]>(`/timesheets?start=${range.start}&end=${range.end}`);
  const [fixing, setFixing] = useState<any>();
  return (
    <section className="card stack">
      <Period value={range} onChange={setRange} />
      <DataTable caption="Timesheets" rows={rows.data?.map((r) => ({ ...r, id: `${r.day}${r.user_id}${r.branch_id}` }))}
        error={rows.error} columns={[
          { key: "day", header: "Day" }, { key: "name", header: t("common.name") },
          { key: "in", header: "In" }, { key: "out", header: "Out" },
          { key: "break_minutes", header: "Break (min)" },
          { key: "worked_minutes", header: "Worked", render: (r) => hours(r.worked_minutes) },
          { key: "problems", header: "Notes", render: (r) =>
            [...r.problems.map((p: string) => PROBLEMS[p] ?? p), r.corrected && `Corrected: ${r.corrected}`].filter(Boolean).join(", ") },
          { key: "actions", header: t("common.actions"), render: (r) => can("employees.edit") ?
            <button type="button" className="secondary" aria-label={`Correct ${r.name} on ${r.day}`}
              onClick={() => setFixing(r)}>Correct</button> : null },
        ]} />
      {fixing && <FormDialog title={`${fixing.name}, ${fixing.day}`} onClose={() => setFixing(undefined)}
        onSubmit={async (v) => {
          await api("/timesheets/corrections", { body: { user_id: fixing.user_id, branch_id: fixing.branch_id,
            day: fixing.day, worked_minutes: Math.round(Number(v.hours) * 60), reason: v.reason } });
          await rows.reload();
        }}>
        <Field label="Hours worked" name="hours" type="number" step="0.01" min={0} max={24} required
          defaultValue={(fixing.worked_minutes / 60).toFixed(2)} />
        <Field label="Reason" name="reason" required maxLength={300} />
      </FormDialog>}
    </section>
  );
}

export function Rota() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: day(), end: daysAhead(13) });
  const rows = useData<any[]>(`/rota?start=${range.start}&end=${range.end}`);
  const people = useData<any[]>("/employees");
  const branches = useData<any[]>("/branches");
  const action = useAction();
  return (
    <section className="card stack">
      <Period value={range} onChange={setRange} />
      {can("employees.create") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/rota", { body: v });
        await rows.reload();
      })}>
        <Select label="Employee" name="user_id" options={names(people.data)} />
        <Select label="Branch" name="branch_id" options={names(branches.data)} />
        <Field label="Day" name="day" type="date" defaultValue={day()} required />
        <Field label="Starts" name="starts" type="time" defaultValue="09:00" required />
        <Field label="Ends" name="ends" type="time" defaultValue="17:00" required />
        <button disabled={action.busy || !people.data || !branches.data}>Add to rota</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Rota" rows={rows.data} error={rows.error} columns={[
        { key: "day", header: "Day" }, { key: "name", header: t("common.name") },
        { key: "starts", header: "Starts" }, { key: "ends", header: "Ends" },
        { key: "actions", header: t("common.actions"), render: (r) => can("employees.edit") ?
          <button type="button" className="secondary" aria-label={`Remove ${r.name} on ${r.day}`}
            onClick={() => action.run(async () => {
              await api(`/rota/${r.id}`, { method: "DELETE" });
              await rows.reload();
            })}>Remove</button> : null },
      ]} />
    </section>
  );
}

export function People() {
  const { can } = useSession();
  const rows = useData<any[]>("/employees");
  const [editing, setEditing] = useState<any>();
  return (
    <section className="card stack">
      <p>Accounts, roles and branches are managed under Users.</p>
      <DataTable caption="Employees" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: t("common.name") }, { key: "job_title", header: "Job title" },
        { key: "status", header: "Status" }, { key: "hourly_rate", header: "Hourly rate" },
        { key: "actions", header: t("common.actions"), render: (r) => can("employees.edit") ?
          <button type="button" className="secondary" aria-label={`Edit ${r.name}`} onClick={() => setEditing(r)}>
            {t("common.edit")}</button> : null },
      ]} />
      {editing && <FormDialog title={editing.name} onClose={() => setEditing(undefined)} onSubmit={async (v) => {
        await api(`/employees/${editing.id}`, { method: "PUT", body: { ...v, hourly_rate: v.hourly_rate || null,
          hired_on: v.hired_on || null } });
        await rows.reload();
      }}>
        <Field label="Job title" name="job_title" defaultValue={editing.job_title} maxLength={100} />
        <Select label="Status" name="status" defaultValue={editing.status}
          options={[["active", "Active"], ["on_leave", "On leave"], ["left", "Left"]]} />
        <Field label="Payroll reference" name="pay_reference" defaultValue={editing.pay_reference} maxLength={100} />
        <Field label="Hourly rate" name="hourly_rate" inputMode="decimal" defaultValue={editing.hourly_rate ?? ""} />
        <Field label="Hired on" name="hired_on" type="date" defaultValue={editing.hired_on ?? ""} />
      </FormDialog>}
    </section>
  );
}
