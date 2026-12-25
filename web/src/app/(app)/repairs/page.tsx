"use client";
import { useState } from "react";
import { useBranch } from "@/components/Branch";
import { CustomerPick, StaffPick } from "@/components/Pickers";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const STEPS: Record<string, [string, string][]> = {
  received: [["diagnosing", "Start diagnosis"], ["cancelled", "Cancel job"]],
  diagnosing: [["cancelled", "Cancel job"]],
  awaiting_approval: [["approved", "Customer approved"], ["declined", "Customer declined"]],
  approved: [["in_repair", "Start repair"], ["cancelled", "Cancel job"]],
  declined: [["collected", "Handed back"]],
  in_repair: [["ready", "Ready and bill"], ["cancelled", "Cancel job"]],
  ready: [["collected", "Collected"]],
};
const words = (s: string) => s.replace(/_/g, " ");

export default function Repairs() {
  const { branchId, picker } = useBranch();
  const [search, setSearch] = useState("");
  const rows = useData<any[]>(branchId ? `/repairs?branch_id=${branchId}&search=${encodeURIComponent(search)}` : null);
  const action = useAction();
  const [open, setOpen] = useState("");
  return (
    <>
      <h1>{t("nav.repairs")}</h1>
      {picker}
      <section className="card stack">
        <h2>Take in a job</h2>
        <form className="row end" onSubmit={action.submit(async (v) => {
          const job = await api<any>("/repairs", { body: { branch_id: branchId, customer_id: v.customer_id,
            device: v.device, serial: v.serial, problem: v.problem, technician_id: v.technician || null } });
          setOpen(job.id);
          await rows.reload();
        })}>
          <CustomerPick />
          <Field label="Device or equipment" name="device" required maxLength={200} />
          <Field label="Serial number" name="serial" maxLength={100} />
          <Field label="Problem reported" name="problem" required maxLength={1000} />
          <StaffPick label="Technician" name="technician" none="Not yet" />
          <button disabled={action.busy}>Take in</button>
        </form>
        {action.error && <Problem text={action.error} />}
      </section>
      <section className="card stack">
        <Field label="Find by job, serial or device" type="search" value={search}
          onChange={(e) => setSearch(e.target.value)} />
        <DataTable caption="Repair jobs" rows={rows.data} error={rows.error} columns={[
          { key: "number", header: "Job", render: (j: any) =>
            <button type="button" className="secondary" onClick={() => setOpen(j.id)}>{j.number}</button> },
          { key: "customer", header: "Customer" }, { key: "device", header: "Device" },
          { key: "status", header: "Status", render: (j: any) => words(j.status) },
          { key: "technician", header: "Technician" },
        ]} />
      </section>
      {open && <Job id={open} onClose={() => { setOpen(""); void rows.reload(); }} />}
    </>
  );
}

function Job({ id, onClose }: { id: string; onClose: () => void }) {
  const job = useData<any>(`/repairs/${id}`);
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  const [lines, setLines] = useState<{ product_id: string; name: string; quantity: string; unit_price?: string }[]>();
  const [part, setPart] = useState({ product_id: "", quantity: "1", free: false });
  const data = job.data;
  const editable = data && ["received", "diagnosing", "awaiting_approval", "approved", "in_repair"].includes(data.status);
  const chosen = lines ?? data?.lines ?? [];
  return (
    <Dialog title={data ? `${data.number} · ${data.device}` : "Job"} onClose={onClose} drawer>
      {!data && !job.error && <Loading />}
      {(job.error || action.error) && <Problem text={job.error || action.error} />}
      {data && <div className="stack">
        <p>{data.customer} · {data.serial || "no serial"} · <strong>{words(data.status)}</strong></p>
        <p>{data.problem}</p>
        {data.under_warranty && <Notice text="This serial number is still under warranty from an earlier repair." />}
        {data.bill && <Notice text={`${data.bill.number} for ${data.bill.total} is waiting at the till.`} />}
        {data.warranty_until && <p>Warranty until {data.warranty_until}</p>}
        <h3>Estimate: {data.estimate_total}</h3>
        <ul aria-label="Parts and labour">
          {chosen.map((l: any, n: number) => <li key={n} className="row">{l.quantity} × {l.name}
            {l.unit_price !== undefined && ` @ ${Number(l.unit_price).toFixed(2)}`}
            {editable && <button type="button" className="secondary"
              onClick={() => setLines(chosen.filter((_: any, i: number) => i !== n))}>Remove {l.name}</button>}</li>)}
        </ul>
        {editable && <>
          <div className="row end">
            <Select label="Part or labour" value={part.product_id}
              onChange={(e) => setPart({ ...part, product_id: e.target.value })}
              options={[["", "Choose"], ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />
            <Field label="Quantity" inputMode="decimal" value={part.quantity}
              onChange={(e) => setPart({ ...part, quantity: e.target.value })} />
            <label className="row"><input type="checkbox" checked={part.free}
              onChange={(e) => setPart({ ...part, free: e.target.checked })} /> No charge (warranty)</label>
            <button type="button" className="secondary" disabled={!part.product_id} onClick={() => {
              const name = products.data!.find((p) => p.id === part.product_id)!.name;
              setLines([...chosen, { product_id: part.product_id, name, quantity: part.quantity,
                ...(part.free ? { unit_price: "0" } : {}) }]);
              setPart({ product_id: "", quantity: "1", free: false });
            }}>Add line</button>
          </div>
          <form className="stack" onSubmit={action.submit(async (v) => {
            await api(`/repairs/${id}/estimate`, { body: { diagnosis: v.diagnosis, lines: chosen.map((l: any) =>
              ({ product_id: l.product_id, quantity: l.quantity, unit_price: l.unit_price ?? null })) } });
            setLines(undefined);
            await job.reload();
          })}>
            <TextArea label="Diagnosis" name="diagnosis" required defaultValue={data.diagnosis} maxLength={2000} />
            <button disabled={action.busy}>Save estimate</button>
          </form>
        </>}
        {STEPS[data.status] && <form className="row end" onSubmit={(e) => e.preventDefault()}>
          <Field label="Note" id="note" name="note" maxLength={500} />
          {data.status === "in_repair" && <Field label="Warranty days" name="warranty" type="number" min={0} defaultValue={90} />}
          {STEPS[data.status].map(([status, label]) => (
            <button key={status} type="button" className="secondary" disabled={action.busy} onClick={(e) => {
              const form = new FormData(e.currentTarget.form!);
              void action.run(async () => {
                await api(`/repairs/${id}/status`, { body: { status, note: String(form.get("note") ?? ""),
                  warranty_days: Number(form.get("warranty") ?? 0) } });
                await job.reload();
              });
            }}>{label}</button>
          ))}
        </form>}
        <h3>History of this job</h3>
        <ul>{data.events.map((e: any, n: number) => <li key={n}>{new Date(e.at).toLocaleString()} · {words(e.status)} ·
          {" "}{e.by}{e.note && ` · ${e.note}`}</li>)}</ul>
        {data.history.length > 0 && <>
          <h3>Earlier repairs of this serial</h3>
          <ul>{data.history.map((h: any) => <li key={h.id}>{h.number} · {h.problem} · {words(h.status)}</li>)}</ul>
        </>}
      </div>}
    </Dialog>
  );
}
