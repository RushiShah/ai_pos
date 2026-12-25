"use client";
import { useEffect, useState } from "react";
import { Tabs } from "@/components/Branch";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api, setCsrf } from "@/lib/api";
import { useAction, useData } from "@/lib/use";
import { Settings, Tickets } from "./Support";

/** The service operator's console. Separate accounts from any business, made on the server's command line. */
export default function Platform() {
  const [email, setEmail] = useState<string | null>(); // undefined while finding out
  useEffect(() => {
    api("/platform/me").then((me) => { setCsrf(me.csrf_token); setEmail(me.email); }, () => setEmail(null));
  }, []);
  if (email === undefined) return <Loading />;
  return <main id="content" className="platform">{email ? <Console email={email} onOut={() => setEmail(null)} />
    : <SignIn onIn={setEmail} />}</main>;
}

function SignIn({ onIn }: { onIn: (email: string) => void }) {
  const action = useAction();
  return (
    <form className="card stack" onSubmit={action.submit(async (v) => {
      const me = await api("/platform/login", { body: v });
      setCsrf(me.csrf_token);
      onIn(me.email);
    })}>
      <h1>Platform console</h1>
      <Field label="Operator email" name="email" type="email" required autoComplete="username" />
      <Field label="Password" name="password" type="password" required autoComplete="current-password" />
      {action.error && <Problem text={action.error} />}
      <button disabled={action.busy}>Sign in</button>
    </form>
  );
}

function Console({ email, onOut }: { email: string; onOut: () => void }) {
  const [tab, setTab] = useState("tenants");
  return (
    <>
      <div className="row spread">
        <h1>Platform console</h1>
        <span>{email} <button type="button" className="secondary"
          onClick={async () => { await api("/platform/logout", { method: "POST" }); onOut(); }}>Sign out</button></span>
      </div>
      <Tabs label="Console sections" value={tab} onChange={setTab}
        tabs={[["tenants", "Businesses"], ["support", "Support"], ["settings", "Settings"], ["plans", "Plans and switches"], ["health", "Health"], ["audit", "Operator log"]]} />
      {tab === "tenants" && <Tenants />}
      {tab === "support" && <Tickets />}
      {tab === "settings" && <Settings />}
      {tab === "plans" && <Plans />}
      {tab === "health" && <Health />}
      {tab === "audit" && <Audit />}
    </>
  );
}

const PAGE = 20; // the table's own page size, so it adds no second pager

function Tenants() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const rows = useData<any[]>(
    `/platform/tenants?search=${encodeURIComponent(search.trim())}&limit=${PAGE}&offset=${page * PAGE}`);
  const action = useAction();
  const [view, setView] = useState<any>();
  const setStatus = (id: string, status: string) => action.run(async () => {
    await api(`/platform/tenants/${id}/status`, { body: { status } });
    await rows.reload();
  });
  return (
    <section className="card stack">
      {action.error && <Problem text={action.error} />}
      <Field label="Find a business" type="search" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} />
      <DataTable caption="Businesses" rows={rows.data} error={rows.error} columns={[
        { key: "name", header: "Business" }, { key: "country", header: "Country" }, { key: "status", header: "Status" },
        { key: "plan", header: "Plan", render: (r: any) => `${r.plan} · ${r.subscription}` },
        { key: "usage", header: "Use", render: (r: any) =>
          `${r.usage.users} users, ${r.usage.branches} branches, ${r.usage.ai_requests} questions this month` },
        { key: "act", header: "Actions", render: (r: any) => <span className="row">
          {r.status === "active" && <button type="button" className="secondary"
            onClick={() => setStatus(r.id, "suspended")}>Suspend {r.name}</button>}
          {r.status === "suspended" && <button type="button" className="secondary"
            onClick={() => setStatus(r.id, "active")}>Resume {r.name}</button>}
          <button type="button" className="secondary" onClick={() => action.run(async () => {
            setView(undefined);
            setView({ name: r.name, ...(await api(`/platform/tenants/${r.id}/support-view`)) });
          })}>Support view of {r.name}</button>
        </span> },
      ]} />
      <div className="row">
        <button type="button" className="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page + 1}</span>
        <button type="button" className="secondary" disabled={(rows.data?.length ?? 0) < PAGE}
          onClick={() => setPage(page + 1)}>Next</button>
      </div>
      {view && <div className="stack" role="status">
        <h2>{view.name}: support view</h2>
        <p>Granted for: {view.reason}. Users {view.users}; sales in 30 days {view.sales_30_days}, of which flagged{" "}
          {view.flagged_sales_30_days}.</p>
        <ul aria-label="Recent activity">{view.recent_activity.map((a: any, i: number) =>
          <li key={i}>{new Date(a.at).toLocaleString()} · {a.action}</li>)}</ul>
      </div>}
    </section>
  );
}

function Plans() {
  const plans = useData<any[]>("/platform/plans");
  const flags = useData<any[]>("/platform/flags");
  const action = useAction();
  const [saved, setSaved] = useState("");
  return (
    <section className="card stack">
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={saved} />}
      {plans.data?.map((p) => <form key={p.key} className="stack" onSubmit={action.submit(async (v) => {
        setSaved("");
        const { monthly, annual, ...limits } = v;
        await api(`/platform/plans/${p.key}`, { method: "PUT", body: { monthly, annual,
          limits: Object.fromEntries(Object.entries(limits).map(([k, n]) => [k, Number(n)])) } });
        await plans.reload();
        setSaved(`Saved ${p.name}`);
      })}>
        <h2>{p.name}</h2>
        <div className="row">
          <Field label={`${p.name} monthly (${p.currency})`} name="monthly" inputMode="decimal" defaultValue={p.monthly} required />
          <Field label={`${p.name} annual (${p.currency})`} name="annual" inputMode="decimal" defaultValue={p.annual} required />
          {Object.entries(p.limits).map(([key, value]) => <Field key={key} label={`${p.name} ${key.replace("_", " ")}`}
            name={key} type="number" min={0} defaultValue={String(value)} required />)}
        </div>
        <button className="secondary" disabled={action.busy}>Save {p.name}</button>
      </form>)}
      <h2>Switches for every business</h2>
      {flags.data?.map((f) => <label key={f.key} className="row"><input type="checkbox" checked={f.enabled}
        onChange={(e) => action.run(async () => {
          await api(`/platform/flags/${f.key}`, { method: "PUT", body: { enabled: e.target.checked } });
          await flags.reload();
        })} /> {f.name}</label>)}
    </section>
  );
}

function Health() {
  const health = useData<any>("/platform/health");
  return (
    <section className="card stack">
      {health.error && <Problem text={health.error} />}
      {health.data && <ul aria-label="Health">{Object.entries(health.data).filter(([key]) => key !== "recent_errors")
        .map(([key, value]) => <li key={key}>{key.replace("_", " ")}: <strong>{String(value)}</strong></li>)}</ul>}
      {health.data?.recent_errors.length > 0 && <>
        <h2>Unexpected failures</h2>
        <ul aria-label="Unexpected failures">{health.data.recent_errors.map((e: any) => <li key={e.request_id}>
          {new Date(e.at).toLocaleString()} · {e.type} in {e.where || "a library"} · {e.path} · request {e.request_id}</li>)}
        </ul>
      </>}
      <button type="button" className="secondary" onClick={() => void health.reload()}>Check again</button>
    </section>
  );
}

function Audit() {
  const rows = useData<any[]>("/platform/audit");
  return (
    <section className="card stack">
      <DataTable caption="Operator log" rows={rows.data?.map((r, i) => ({ ...r, id: i }))} error={rows.error} columns={[
        { key: "at", header: "When", render: (r: any) => new Date(r.at).toLocaleString() },
        { key: "action", header: "Action" }, { key: "tenant", header: "Business" }]} />
    </section>
  );
}
