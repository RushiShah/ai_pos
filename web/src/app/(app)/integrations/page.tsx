"use client";
import { useState } from "react";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";
import { DeadLetters, KeyUsage } from "./Operations";

const SCOPES = [["catalog:read", "Read products, prices and availability"], ["orders:write", "Place and follow orders"],
  ["orders:read", "Read orders"]];
const EVENTS = [["order.created", "Order received"], ["order.status", "Order status changed"],
  ["sale.completed", "Sale completed"]];

export default function Integrations() {
  const keys = useData<any[]>("/api-keys");
  const hooks = useData<any[]>("/webhooks");
  const deliveries = useData<any[]>("/webhooks/deliveries");
  const action = useAction();
  const [secret, setSecret] = useState("");
  const [using, setUsing] = useState<any>();
  return (
    <>
      <h1>{t("nav.integrations")}</h1>
      {secret && <Notice text={secret} />}
      {action.error && <Problem text={action.error} />}
      <section className="card stack">
        <h2>API keys</h2>
        <p>Online shops and other systems use a key to read products and send orders. See the{" "}
          <a href="/api/v1/docs" target="_blank" rel="noreferrer">API documentation</a>. Send an{" "}
          <code>Idempotency-Key</code> header with each order so that a retry cannot place it twice. A test key places orders that
          reserve no stock and take no money.</p>
        <DataTable caption="API keys" rows={keys.data} error={keys.error} columns={[
          { key: "name", header: t("common.name") },
          { key: "scopes", header: "May", render: (k: any) => k.scopes.join(", ") },
          { key: "sandbox", header: "Mode", render: (k: any) => k.sandbox ? "Test" : "Live" },
          { key: "calls", header: "Calls" },
          { key: "last_used_at", header: "Last used", render: (k: any) => k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never" },
          { key: "use", header: "History", render: (k: any) => <button type="button" className="secondary"
            onClick={() => setUsing(k)}>Use of {k.name}</button> },
          { key: "act", header: "Actions", render: (k: any) => k.revoked ? "Revoked" :
            <button type="button" className="secondary" onClick={() => action.run(async () => {
              await api(`/api-keys/${k.id}/revoke`, { method: "POST" });
              await keys.reload();
            })}>Revoke {k.name}</button> },
        ]} />
        <form className="stack" onSubmit={action.submit(async (v, form) => {
          const made = await api<any>("/api-keys", { body: { name: v.name, scopes: form.getAll("scope"),
            sandbox: !!v.sandbox } });
          setSecret(`Copy this key now; it is not shown again: ${made.key}`);
          await keys.reload();
        })}>
          <Field label="Key name" name="name" required maxLength={200} />
          <fieldset><legend>Allow</legend>{SCOPES.map(([value, label]) => <label key={value} className="row">
            <input type="checkbox" name="scope" value={value} /> {label}</label>)}</fieldset>
          <label className="row"><input type="checkbox" name="sandbox" /> Test key</label>
          <button disabled={action.busy}>Create key</button>
        </form>
      </section>
      <section className="card stack">
        <h2>Webhooks</h2>
        <p>We post a signed message to your address when something happens. Messages are sent by the jobs
          process, which should run every minute (see the README).</p>
        <ul aria-label="Webhooks">{hooks.data?.map((h) => <li key={h.id} className="row">{h.url} · {h.events.join(", ")}
          <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/webhooks/${h.id}`, { method: "DELETE" });
            await hooks.reload();
          })}>Remove</button></li>)}</ul>
        <form className="stack" onSubmit={action.submit(async (v, form) => {
          const made = await api<any>("/webhooks", { body: { url: v.url, events: form.getAll("event") } });
          setSecret(`Signing secret, shown once: ${made.secret}`);
          await hooks.reload();
        })}>
          <Field label="Address" name="url" type="url" required maxLength={500} />
          <fieldset><legend>Events</legend>{EVENTS.map(([value, label]) => <label key={value} className="row">
            <input type="checkbox" name="event" value={value} /> {label}</label>)}</fieldset>
          <button disabled={action.busy}>Add webhook</button>
        </form>
        <DataTable caption="Deliveries" rows={deliveries.data} error={deliveries.error} columns={[
          { key: "at", header: "When", render: (d: any) => new Date(d.at).toLocaleString() },
          { key: "event", header: "Event" }, { key: "status", header: "Status" }, { key: "attempts", header: "Attempts" },
          { key: "error", header: "Problem" },
          { key: "act", header: "Actions", render: (d: any) => d.status !== "delivered" &&
            <button type="button" className="secondary" onClick={() => action.run(async () => {
              await api(`/webhooks/deliveries/${d.id}/retry`, { method: "POST" });
              await deliveries.reload();
            })}>Send again</button> },
        ]} />
      </section>
      <DeadLetters />
      {using && <KeyUsage apiKey={using} onClose={() => setUsing(undefined)} />}
    </>
  );
}
