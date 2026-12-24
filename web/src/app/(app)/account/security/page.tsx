"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

function TwoStep() {
  const { refresh } = useSession();
  const [secret, setSecret] = useState<{ secret: string; uri: string }>();
  const [on, setOn] = useState(false);
  const action = useAction();
  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      if (!secret) setSecret(await api("/me/mfa/setup", { body: v }));
      else {
        await api("/me/mfa/confirm", { body: v });
        setOn(true);
        await refresh();
      }
    })}>
      <h2>Two-step sign-in</h2>
      {on ? <Notice text="Two-step sign-in is on" /> : secret ? <>
        <p>Add this key to your authenticator app, then enter the code it shows: <code>{secret.secret}</code></p>
        <Field key="code" label={t("auth.code")} name="code" inputMode="numeric" required />
      </> : <Field key="password" label={t("common.password")} name="password" type="password" required />}
      {action.error && <Problem text={action.error} />}
      {!on && <button disabled={action.busy}>{secret ? "Confirm" : "Set up"}</button>}
    </form>
  );
}

function ManagerPin() {
  const action = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      setSaved(false);
      await api("/me/pin", { method: "PUT", body: v });
      setSaved(true);
    })}>
      <h2>Approval PIN</h2>
      <Field label="New PIN (4 to 8 digits)" name="pin" type="password" inputMode="numeric" pattern="\d{4,8}" required />
      <Field label="Your password" name="password" type="password" required />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Set PIN</button>
    </form>
  );
}

function TillPin() {
  const action = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      setSaved(false);
      await api("/me/till-pin", { method: "PUT", body: v });
      setSaved(true);
    })}>
      <h2>Till PIN</h2>
      <Field label="New till PIN (6 to 12 digits)" name="pin" type="password" inputMode="numeric" pattern="\d{6,12}" required />
      <Field label="Your account password" name="password" type="password" required />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Set till PIN</button>
    </form>
  );
}

export default function Security() {
  const sessions = useData<any[]>("/me/sessions");
  const action = useAction();
  return (
    <>
      <h1>{t("nav.security")}</h1>
      <div className="cards">
        <TwoStep />
        <ManagerPin />
        <TillPin />
      </div>
      <section className="card stack">
        <h2>Where you are signed in</h2>
        {action.error && <Problem text={action.error} />}
        <DataTable caption="Sessions" rows={sessions.data} error={sessions.error} columns={[
          { key: "user_agent", header: "Device", render: (s) => (s.user_agent ?? "Unknown").slice(0, 60) },
          { key: "ip", header: "Address" },
          { key: "last_seen_at", header: "Last used", render: (s) => new Date(s.last_seen_at).toLocaleString() },
          { key: "actions", header: t("common.actions"), render: (s) => s.current ? "This device" : (
            <button type="button" className="secondary" onClick={() => action.run(async () => {
              await api(`/sessions/${s.id}`, { method: "DELETE" });
              await sessions.reload();
            })}>Sign out</button>
          ) },
        ]} />
      </section>
    </>
  );
}
