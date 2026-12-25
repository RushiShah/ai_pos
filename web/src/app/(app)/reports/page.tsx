"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { ReportTable, type ReportData } from "@/components/ReportTable";
import { useSession } from "@/components/ui/AppShell";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

type Info = { key: string; title: string; description: string; grouped: boolean; groups: string[] };
const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

function Details({ query, onClose }: { query: string; onClose: () => void }) {
  const data = useData<ReportData>(`/reports/transactions?${query}`);
  return (
    <Dialog title="Sales behind this figure" onClose={onClose} drawer>
      {data.error && <Problem text={data.error} />}
      {data.data ? <ReportTable data={data.data} caption="Sales behind this figure" /> : <Loading />}
    </Dialog>
  );
}

export default function Reports() {
  const { can, user } = useSession();
  const catalogue = useData<Info[]>("/reports");
  const views = useData<any[]>("/report-views");
  const schedules = useData<any[]>("/report-schedules");
  const [range, setRange] = useState({ start: daysAgo(30), end: day() });
  // a dashboard figure links straight to its report
  const [key, setKey] = useState(() => (typeof window === "undefined" ? "" :
    new URLSearchParams(window.location.search).get("report")) || "sales");
  const [group, setGroup] = useState("day");
  const [then, setThen] = useState("");
  const [compare, setCompare] = useState(false);
  const [drill, setDrill] = useState<any>();
  const [done, setDone] = useState("");
  const action = useAction();
  const info = catalogue.data?.find((r) => r.key === key);
  const params: Record<string, string> = info?.grouped ? { group, ...(then ? { then } : {}) } : {};
  const period = `start=${range.start}&end=${range.end}`;
  const query = `${period}&${new URLSearchParams(params)}`;
  const data = useData<ReportData>(`/reports/${key}?${query}${compare ? "&compare=1" : ""}`);
  if (catalogue.error) return <Problem text={catalogue.error} />;
  if (!catalogue.data) return <Loading />;
  const groups: [string, string][] = (info?.groups ?? []).map((g) => [g, capital(g)]);
  return (
    <>
      <h1>{t("nav.reports")}</h1>
      <section className="card stack no-print">
        <div className="row end">
          <Select label="Report" value={key} onChange={(e) => setKey(e.target.value)}
            options={catalogue.data.map((r) => [r.key, r.title])} />
          {info?.grouped && <>
            <Select label="Group by" value={group} onChange={(e) => setGroup(e.target.value)} options={groups} />
            <Select label="Then by" value={then} onChange={(e) => setThen(e.target.value)} options={[["", "Nothing"], ...groups]} />
          </>}
        </div>
        <Period value={range} onChange={setRange} />
        <label className="check"><input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
          Compare with the period before</label>
        {views.data && views.data.length > 0 && <div className="row" role="group" aria-label="Saved views">
          {views.data.map((v) => <button key={v.id} type="button" className="secondary" onClick={() => {
            setKey(v.report);
            setGroup(v.params.group ?? "day");
            setThen(v.params.then ?? "");
          }}>{v.name}</button>)}
        </div>}
      </section>
      <section className="card stack">
        <h2>{info?.title} <small>{range.start} to {range.end}</small></h2>
        <p>{info?.description}</p>
        {data.error && <Problem text={data.error} />}
        {data.data ? <ReportTable data={data.data} caption={info?.title ?? "Report"} onDrill={setDrill} /> : <Loading />}
        {can("reports.export") && <div className="row no-print">
          <a href={`/api/v1/reports/${key}?${query}&format=csv`} download>Download CSV</a>
          <a href={`/api/v1/reports/${key}?${query}&format=xlsx`} download>Download Excel</a>
          <button type="button" className="secondary" onClick={() => print()}>Print or save as PDF</button>
        </div>}
      </section>
      <section className="card stack no-print">
        <h2>Keep this view</h2>
        <form className="row end" onSubmit={action.submit(async (v) => {
          await api("/report-views", { body: { report: key, name: v.name, params } });
          await views.reload();
        })}>
          <Field label="View name" name="name" required maxLength={200} />
          <button disabled={action.busy}>Save view</button>
        </form>
        {can("reports.export") && <form className="row end" onSubmit={action.submit(async (v) => {
          setDone("");
          await api("/report-schedules", { body: { report: key, name: v.name, frequency: v.frequency, email: v.email, params } });
          setDone("Scheduled. Sending is simulated.");
          await schedules.reload();
        })}>
          <Field label="Schedule name" name="name" required maxLength={200} />
          <Select label="How often" name="frequency" options={[["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"]]} />
          <Field label="Send to" name="email" type="email" defaultValue={user.email} required />
          <button disabled={action.busy}>Schedule email</button>
        </form>}
        {action.error && <Problem text={action.error} />}
        {done && <Notice text={done} />}
        <ul aria-label="Schedules">{(schedules.data ?? []).map((s) => <li key={s.id} className="row">
          {s.name}: {s.frequency} to {s.email}
          <button type="button" className="secondary" aria-label={`Stop ${s.name}`} onClick={() => action.run(async () => {
            await api(`/report-schedules/${s.id}`, { method: "DELETE" });
            await schedules.reload();
          })}>Stop</button></li>)}</ul>
      </section>
      {drill && <Details query={`${period}&dim=${drill.drill.dim}&value=${encodeURIComponent(drill.drill.value)}`}
        onClose={() => setDrill(undefined)} />}
    </>
  );
}
