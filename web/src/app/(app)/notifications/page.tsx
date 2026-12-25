"use client";
import Link from "next/link";
import { MESSAGE_LANGUAGES } from "@/lib/languages";
import { useState } from "react";
import { Tabs } from "@/components/Branch";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Notifications() {
  const { can } = useSession();
  const [tab, setTab] = useState("inbox");
  return (
    <>
      <h1>{t("nav.notifications")}</h1>
      <Tabs label="Notification sections" value={tab} onChange={setTab} tabs={[["inbox", "For you"], ["choices", "My choices"],
        ...(can("settings.view") ? [["wording", "Customer messages"], ["log", "Message log"]] as [string, string][] : [])]} />
      {tab === "inbox" && <Inbox />}
      {tab === "choices" && <Choices />}
      {tab === "wording" && <Wording />}
      {tab === "log" && <Log />}
    </>
  );
}

function Inbox() {
  const rows = useData<any[]>("/notifications");
  const action = useAction();
  const read = (path: string) => action.run(async () => { await api(path, { method: "POST" }); await rows.reload(); });
  return (
    <section className="card stack">
      {(rows.error || action.error) && <Problem text={(rows.error || action.error)!} />}
      {rows.data?.length === 0 && <Empty text="Nothing to tell you" />}
      {rows.data?.some((n) => !n.read) && <button type="button" className="secondary"
        onClick={() => read("/notifications/read-all")}>Mark all as read</button>}
      <ul className="stack" aria-label="Notifications">
        {rows.data?.map((n) => <li key={n.id} className="row">
          <span>{n.read ? n.title : <strong>{n.title}</strong>} · {n.body} · {new Date(n.at).toLocaleString()}</span>
          <Link href={n.link}>Open</Link>
          {!n.read && <button type="button" className="secondary" onClick={() => read(`/notifications/${n.id}/read`)}>
            Mark read</button>}
        </li>)}
      </ul>
    </section>
  );
}

function Choices() {
  const rows = useData<any[]>("/notifications/preferences");
  const action = useAction();
  const set = (kind: string, row: any, change: object) => action.run(async () => {
    await api("/notifications/preferences", { method: "PUT", body: { [kind]: { app: row.app, email: row.email, push: row.push, ...change } } });
    await rows.reload();
  });
  return (
    <section className="card stack">
      {(rows.error || action.error) && <Problem text={(rows.error || action.error)!} />}
      {rows.data?.map((r) => <fieldset key={r.kind}><legend>{r.label}</legend><div className="row">
        <label className="row"><input type="checkbox" checked={r.app} onChange={(e) => set(r.kind, r, { app: e.target.checked })} />
          In the app</label>
        <label className="row"><input type="checkbox" checked={r.email} onChange={(e) => set(r.kind, r, { email: e.target.checked })} />
          By email</label>
        <label className="row"><input type="checkbox" checked={r.push} onChange={(e) => set(r.kind, r, { push: e.target.checked })} />
          Push (simulated)</label>
      </div></fieldset>)}
    </section>
  );
}

function Wording() {
  const [language, setLanguage] = useState("");
  const rows = useData<any[]>(`/message-templates${language ? `?language=${language}` : ""}`);
  const action = useAction();
  const [saved, setSaved] = useState("");
  return (
    <section className="card stack">
      <p>Write each message in your customers' language. Words in braces are filled in when it is sent.</p>
      <Select label="Language of the wording" value={language || rows.data?.[0]?.language || "en"}
        options={MESSAGE_LANGUAGES} onChange={(e) => setLanguage(e.target.value)} />
      {saved && <Notice text={saved} />}
      {(rows.error || action.error) && <Problem text={(rows.error || action.error)!} />}
      {rows.data?.map((m) => <form key={`${m.language}-${m.key}`} className="stack" onSubmit={action.submit(async (v) => {
        setSaved("");
        await api(`/message-templates/${m.key}?language=${m.language}`, { method: "PUT", body: { subject: v.subject, body: v.body } });
        setSaved(`Saved ${m.key}`);
      })}>
        <h2>{m.key.replace(".", ": ")}</h2>
        <Field label={`Subject of ${m.key}`} name="subject" defaultValue={m.subject} required maxLength={200} />
        <TextArea label={`Text of ${m.key}`} name="body" defaultValue={m.body} required maxLength={1000}
          hint={`You can use ${m.fields.map((f: string) => `{${f}}`).join(" ")}`} />
        <button className="secondary" disabled={action.busy}>Save {m.key}</button>
      </form>)}
    </section>
  );
}

function Log() {
  const rows = useData<any[]>("/messages");
  return (
    <section className="card stack">
      <p>Email, SMS and WhatsApp are simulated until real providers are connected.</p>
      <DataTable caption="Messages sent" rows={rows.data} error={rows.error} columns={[
        { key: "at", header: "When", render: (m: any) => new Date(m.at).toLocaleString() },
        { key: "channel", header: "By" }, { key: "to", header: "To" }, { key: "body", header: "Message" },
        { key: "status", header: "Status" }, { key: "attempts", header: "Attempts" }, { key: "error", header: "Problem" },
      ]} />
    </section>
  );
}
