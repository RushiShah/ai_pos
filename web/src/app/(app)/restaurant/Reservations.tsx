"use client";
import { Field, Select } from "@/components/ui/Field";
import { DataTable } from "@/components/ui/DataTable";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

export function Reservations({ branchId }: { branchId: string }) {
  const rows = useData<any[]>(`/restaurant/reservations?branch_id=${branchId}`);
  const tables = useData<any[]>(`/restaurant/tables?branch_id=${branchId}`);
  const action = useAction();
  const status = (id: string, value: string) => action.run(async () => {
    await api(`/restaurant/reservations/${id}/status`, { body: { status: value } });
    await rows.reload();
  });
  return (
    <section className="card stack">
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/restaurant/reservations", { body: { branch_id: branchId, table_id: v.table, name: v.name,
          phone: v.phone, covers: Number(v.covers), at: new Date(v.at).toISOString(), minutes: Number(v.minutes) } });
        await rows.reload();
      })}>
        <Field label="Guest name" name="name" required maxLength={200} />
        <Field label="Phone" name="phone" maxLength={50} />
        <Field label="People" name="covers" type="number" min={1} defaultValue={2} required />
        <Field label="Date and time" name="at" type="datetime-local" required />
        <Field label="Minutes" name="minutes" type="number" min={15} step={15} defaultValue={90} required />
        <Select label="Table" name="table" required
          options={(tables.data ?? []).map((x): [string, string] => [x.id, x.name])} />
        <button disabled={action.busy}>Reserve</button>
      </form>
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Reservations" rows={rows.data} error={rows.error} columns={[
        { key: "at", header: "When", render: (r: any) => new Date(r.at).toLocaleString() },
        { key: "name", header: "Guest" }, { key: "covers", header: "People" }, { key: "table", header: "Table" },
        { key: "status", header: "Status" },
        { key: "act", header: "Actions", render: (r: any) => r.status === "booked" ? <span className="row">
          {([["seated", "Seat"], ["cancelled", "Cancel"], ["no_show", "No show"]] as const).map(([value, label]) =>
            <button key={value} type="button" className="secondary" disabled={action.busy}
              onClick={() => status(r.id, value)}>{label}</button>)}
        </span> : "" },
      ]} />
    </section>
  );
}
