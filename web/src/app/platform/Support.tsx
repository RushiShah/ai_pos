"use client";
import { useState } from "react";
import { Field, TextArea } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

export function Tickets() {
  const tickets = useData<any[]>("/platform/tickets");
  const action = useAction();
  return (
    <section className="stack">
      {(tickets.error || action.error) && <Problem text={(tickets.error || action.error)!} />}
      {tickets.data && !tickets.data.length && <Empty text="Nothing waiting" />}
      {tickets.data?.map((ticket) => <form key={ticket.id} className="card stack" aria-label={ticket.subject}
        onSubmit={action.submit(async (v) => {
          await api(`/platform/tickets/${ticket.tenant_id}/${ticket.id}/reply`,
            { body: { message: v.message, close: !!v.close } });
          await tickets.reload();
        })}>
        <h2>{ticket.subject}</h2>
        <p>{ticket.business} · {ticket.status}</p>
        {ticket.messages.map((m: any, i: number) => <p key={i}><strong>{m.from === "you" ? "Business" : "Support"}</strong>:{" "}
          {m.text}</p>)}
        <TextArea label="Reply" name="message" required maxLength={4000} />
        <label className="check"><input type="checkbox" name="close" />Close it</label>
        <button disabled={action.busy}>Send reply</button>
      </form>)}
    </section>
  );
}

export function Settings() {
  const settings = useData<any>("/platform/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  const s = settings.data;
  if (settings.error) return <Problem text={settings.error} />;
  if (!s) return null;
  return (
    <>
      <form className="card stack" onSubmit={action.submit(async (v) => {
        setSaved(false);
        await api("/platform/settings", { method: "PUT", body: v });
        await settings.reload();
        setSaved(true);
      })}>
        <h2>Shown to every business</h2>
        <Field label="Support email address" name="support_email" type="email" defaultValue={s.support_email} />
        <Field label="Notice shown to every business" name="announcement" maxLength={500} defaultValue={s.announcement} />
        {action.error && <Problem text={action.error} />}
        {saved && <Notice text="Saved" />}
        <button disabled={action.busy}>Save settings</button>
      </form>
      <section className="card stack">
        <h2>Outside services</h2>
        <p>Set on the server, not here, so that keys never pass through a browser.</p>
        <ul>{Object.entries(s.providers).map(([name, state]) => <li key={name}>{name}: <strong>{String(state)}</strong></li>)}</ul>
      </section>
    </>
  );
}
