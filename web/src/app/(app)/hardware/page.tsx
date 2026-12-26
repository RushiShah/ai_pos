"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const KINDS: [string, string][] = [["printer", "Receipt printer"], ["kitchen_printer", "Kitchen printer"],
  ["label_printer", "Label printer"], ["cash_drawer", "Cash drawer"], ["customer_display", "Customer display"],
  ["payment_terminal", "Payment terminal"], ["scale", "Weighing scale"], ["rfid", "RFID reader"]];
const BEHAVES: [string, string][] = [["ok", "Works"], ["offline", "Not connected"], ["paper_out", "Out of paper"]];
const STATUS: Record<string, string> = { not_tested: "Not tested", ready: "Ready", error: "Error" };

export default function Hardware() {
  const registers = useData<any[]>("/registers");
  const [chosen, setChosen] = useState("");
  const register = (registers.data ?? []).find((r) => r.id === chosen) ?? registers.data?.[0];
  return (
    <>
      <h1>{t("nav.hardware")}</h1>
      <p>Devices are simulated until a driver for your model is added. Set how each one behaves to rehearse faults.</p>
      {registers.error && <Problem text={registers.error} />}
      {registers.data && !registers.data.length && <Empty text="Add a register under Organisation first" />}
      {register && <>
        <Select label="Register" value={register.id} onChange={(e) => setChosen(e.target.value)}
          options={registers.data!.map((r): [string, string] => [r.id, r.name])} />
        <Devices key={register.id} register={register} />
      </>}
    </>
  );
}

function Devices({ register }: { register: any }) {
  const { can, modules } = useSession();
  const rows = useData<any[]>(`/hardware/devices?register_id=${register.id}`);
  const stations = useData<any[]>(modules.has("restaurant") && can("kitchen.view")
    ? `/restaurant/stations?branch_id=${register.branch_id}` : null);
  const action = useAction();
  const [kind, setKind] = useState("printer");
  const [job, setJob] = useState<any>();
  const edit = can("registers.edit");
  const run = (path: string, method = "POST", body?: unknown) => action.run(async () => {
    const got = await api<any>(path, { method, body });
    if (got?.attempts !== undefined) setJob(got);
    await rows.reload();
  });
  return (
    <section className="card stack">
      {edit && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/hardware/devices", { body: { register_id: register.id, kind, name: v.name,
          station_id: v.station_id || null } });
        (document.getElementById("add-device") as HTMLFormElement).reset();
        await rows.reload();
      })} id="add-device">
        <Select label="Kind of device" value={kind} onChange={(e) => setKind(e.target.value)} options={KINDS} />
        <Field label="Name for it" name="name" maxLength={200} required />
        {kind === "kitchen_printer" && !!stations.data?.length && <Select label="Prints for station" name="station_id"
          options={[["", "Everything else"], ...stations.data.map((s): [string, string] => [s.id, s.name])]} />}
        <button disabled={action.busy}>Add device</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      {job?.status === "failed" && <div className="row">
        <Problem text={job.error} />
        <button type="button" disabled={action.busy} onClick={() => run(`/hardware/jobs/${job.id}/retry`)}>Try again</button>
      </div>}
      {job?.status === "done" && <Notice text={`Done: ${job.content}`} />}
      <DataTable caption="Devices" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: "Device" },
        { key: "kind", header: "Kind", render: (d: any) => KINDS.find(([k]) => k === d.kind)?.[1] ?? d.kind },
        { key: "status", header: "Status", render: (d: any) =>
          `${STATUS[d.status] ?? d.status}${d.last_error ? `: ${d.last_error}` : ""}` },
        { key: "actions", header: t("common.actions"), render: (d: any) => edit ? <span className="row">
          <select aria-label={`How ${d.name} behaves`} value={d.simulate} disabled={action.busy}
            onChange={(e) => run(`/hardware/devices/${d.id}`, "PATCH", { simulate: e.target.value })}>
            {BEHAVES.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          </select>
          <button type="button" className="secondary" aria-label={`Test ${d.name}`} disabled={action.busy}
            onClick={() => run(`/hardware/devices/${d.id}/test`)}>Test</button>
          <button type="button" className="secondary" aria-label={`Remove ${d.name}`} disabled={action.busy}
            onClick={() => run(`/hardware/devices/${d.id}`, "DELETE")}>Remove</button>
        </span> : null },
      ]} />
    </section>
  );
}
