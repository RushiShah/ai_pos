"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const KINDS: [string, string][] = [["delivery", "Delivery app"], ["store", "Online store or marketplace"],
  ["courier", "Courier"], ["accounting", "Accounting software"], ["payroll", "Payroll service"]];

/** "Our account = Their account", one a line. */
const mapping = (text: string) => Object.fromEntries(text.split("\n").map((line) => line.split("="))
  .filter((pair) => pair.length === 2 && pair[0].trim() && pair[1].trim()).map(([a, b]) => [a.trim(), b.trim()]));

export default function Connections() {
  const links = useData<any[]>("/connections");
  const action = useAction();
  const [kind, setKind] = useState("delivery");
  return (
    <>
      <h1>{t("nav.connections")}</h1>
      <p>These services are simulated: nothing leaves this server. Use them to rehearse how orders, parcels, books and
        pay would flow, including what happens when a service does not answer.</p>
      <div className="card"><form className="row end" onSubmit={action.submit(async (v, form) => {
        await api("/connections", { body: { kind, name: v.name, accounts: mapping(String(form.get("accounts") ?? "")) } });
        (document.getElementById("connect") as HTMLFormElement).reset();
        await links.reload();
      })} id="connect">
        <Select label="Kind of service" value={kind} onChange={(e) => setKind(e.target.value)} options={KINDS} />
        <Field label="Name for the connection" name="name" maxLength={200} required />
        {kind === "accounting" && <TextArea label="Their account names (optional)" name="accounts" rows={3}
          hint="One a line: 4000 Sales = 200 Revenue" />}
        <button disabled={action.busy}>Connect</button>
      </form></div>
      {action.error && <Problem text={action.error} />}
      {links.error && <Problem text={links.error} />}
      {links.data && !links.data.length && <Empty text="Nothing is connected yet" />}
      {links.data?.map((link) => <Link key={link.id} link={link} reload={links.reload} />)}
    </>
  );
}

function Link({ link, reload }: { link: any; reload: () => Promise<void> }) {
  const runs = useData<any[]>(`/connections/${link.id}/runs`);
  const orders = useData<any[]>(link.kind === "courier" ? "/orders" : null);
  const action = useAction();
  const [period, setPeriod] = useState({ start: daysAgo(30), end: day() });
  const latest = runs.data?.[0];
  const slips = runs.data?.find((r) => r.detail.payslips)?.detail;
  const label = runs.data?.find((r) => r.detail.label)?.detail.label;
  const call = (path: string, body: unknown = {}) => action.run(async () => {
    await api(path, { body });
    await Promise.all([runs.reload(), reload(), orders.reload()]);
  });
  const act = (name: string, body?: unknown) => call(`/connections/${link.id}/${name}`, body);
  const button = (text: string, work: () => void) =>
    <button type="button" key={text} disabled={action.busy} onClick={work}>{text}</button>;
  // parcels still on their way, or waiting to be booked with someone
  const parcels = (orders.data ?? []).filter((o) => !o.test && o.fulfilment !== "collect"
    && !["delivered", "cancelled"].includes(o.status) && (!o.tracking || o.carrier === link.name));
  return (
    <section className="card stack" aria-labelledby={`c-${link.id}`}>
      <h2 id={`c-${link.id}`}>{link.name}</h2>
      <div className="row end">
        <span>{KINDS.find(([k]) => k === link.kind)?.[1]} (simulated)</span>
        <Select label="How it behaves" value={link.behaves} disabled={action.busy}
          options={[["ok", "Works"], ["down", "Not answering"]]}
          onChange={(e) => call(`/connections/${link.id}`, { behaves: e.target.value })} />
        {(link.kind === "delivery" || link.kind === "store") && button("Simulate an incoming order", () => act("receive"))}
        {link.kind === "store" && button("Send prices and stock", () => act("publish"))}
      </div>
      {(link.kind === "accounting" || link.kind === "payroll") && <div className="row end">
        <Period value={period} onChange={setPeriod} />
        {button(link.kind === "accounting" ? "Send journal" : "Send to payroll", () => act("send", period))}
      </div>}
      {link.kind === "courier" && (parcels.length ? <ul>
        {parcels.map((o) => <li key={o.id} className="row">
          <span>{o.number}: {o.status}{o.tracking ? `, ${o.tracking}` : ""}</span>
          {o.tracking ? button(`Check tracking for ${o.number}`, () => act("track", { order_id: o.id }))
            : button(`Book ${o.number}`, () => act("book", { order_id: o.id }))}
        </li>)}
      </ul> : <p>No orders are waiting to be sent</p>)}
      {action.error && <Problem text={action.error} />}
      {latest?.status === "failed" && !latest.retried && <div className="row">
        <Problem text={latest.error} />
        {button("Try again", () => call(`/connections/runs/${latest.id}/retry`))}
      </div>}
      {label && <pre aria-label="Shipping label" role="figure">{label}</pre>}
      {slips && <>
        <Notice text={slips.note} />
        <DataTable caption={`Payslips from ${link.name}`} rows={slips.payslips.map((s: any, i: number) => ({ ...s, id: i }))}
          columns={[{ key: "name", header: t("common.name") }, { key: "hours", header: "Hours" },
            { key: "gross", header: "Gross pay" }]} />
      </>}
      {!!runs.data?.length && <DataTable caption={`History of ${link.name}`} rows={runs.data} error={runs.error} columns={[
        { key: "created_at", header: "When", render: (r: any) => new Date(r.created_at).toLocaleString() },
        { key: "summary", header: "What happened" },
        { key: "status", header: "Result", render: (r: any) => r.status === "done" ? "Done" : `Failed: ${r.error}` },
      ]} />}
    </section>
  );
}
