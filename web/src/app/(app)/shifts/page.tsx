"use client";
import { useState } from "react";
import { ShiftReport } from "@/components/ShiftReport";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Loading, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

function Detail({ id, onClose, onChange }: { id: string; onClose: () => void; onChange: () => Promise<unknown> }) {
  const { can, tenant } = useSession();
  const shift = useData(`/shifts/${id}`);
  const action = useAction();
  const s = shift.data;
  const done = () => Promise.all([shift.reload(), onChange()]);
  return (
    <Dialog title={s ? `${s.register}, ${new Date(s.opened_at).toLocaleDateString()}` : "Shift"} onClose={onClose} drawer>
      {shift.error && <Problem text={shift.error} />}
      {!s ? <Loading /> : <div className="stack">
        <ShiftReport report={s} currency={tenant.currency} />
        {s.approved_by && <p>Signed off by {s.approved_by}{s.note && `: ${s.note}`}</p>}
        {!s.approved_by && s.note && <p>Note: {s.note}</p>}
        {!s.closed_at && can("shifts.approve") && <form className="stack" onSubmit={action.submit(async (v) => {
          await api(`/shifts/${id}/close`, { body: v });
          await done();
        })}>
          <p>Close from here only if the till cannot.</p>
          <Field label="Cash counted" name="counted" inputMode="decimal" required />
          <button disabled={action.busy}>Close shift</button>
        </form>}
        {s.closed_at && !s.approved_by && can("shifts.approve") && <form className="stack"
          onSubmit={action.submit(async (v) => {
            await api(`/shifts/${id}/approve`, { body: v });
            await done();
          })}>
          <Field label="Explanation" name="note" maxLength={500} />
          <button disabled={action.busy}>Sign off</button>
        </form>}
        {action.error && <Problem text={action.error} />}
        <button type="button" className="secondary" onClick={() => print()}>Print report</button>
      </div>}
    </Dialog>
  );
}

export default function Shifts() {
  const shifts = useData("/shifts");
  const [open, setOpen] = useState<string>();
  const when = (value: string | null) => (value ? new Date(value).toLocaleString() : "Open");
  return (
    <>
      <h1>Shifts</h1>
      <DataTable caption="Shifts" rows={shifts.data} error={shifts.error} columns={[
        { key: "register", header: "Register" },
        { key: "opened_at", header: "Opened", render: (s: any) => when(s.opened_at) },
        { key: "closed_at", header: "Closed", render: (s: any) => when(s.closed_at) },
        { key: "expected", header: "Expected" },
        { key: "counted", header: "Counted" },
        { key: "difference", header: "Difference" },
        { key: "approved_by", header: "Signed off by" },
        { key: "id", header: "", render: (s: any) => <button type="button" className="secondary"
          aria-label={`View ${s.register} ${when(s.opened_at)}`} onClick={() => setOpen(s.id)}>View</button> },
      ]} />
      {open && <Detail id={open} onClose={() => setOpen(undefined)} onChange={shifts.reload} />}
    </>
  );
}
