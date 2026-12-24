"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Problem } from "@/components/ui/States";
import { api, ApiError, setCsrf } from "@/lib/api";
import { useAction } from "@/lib/use";

export type Device = { id: string; token: string };

/** A person who may manage devices turns this browser into a till, then is signed out of it. */
export function Enrol({ onDone }: { onDone: (device: Device) => Promise<void> }) {
  const [registers, setRegisters] = useState<[string, string][]>();
  const [signedOut, setSignedOut] = useState(false);
  const [failed, setFailed] = useState("");
  const action = useAction();

  useEffect(() => {
    void (async () => {
      try {
        const me = await api("/auth/me");
        setCsrf(me.csrf_token);
        const [rows, branches] = await Promise.all([api("/registers"), api("/branches")]);
        const branch = new Map(branches.map((b: any) => [b.id, b.name]));
        setRegisters(rows.filter((r: any) => !r.archived_at).map((r: any) => [r.id, `${branch.get(r.branch_id)} · ${r.name}`]));
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) setSignedOut(true);
        else setFailed(e instanceof ApiError ? e.message : "Connect to the internet to set up this till.");
      }
    })();
  }, []);

  return (
    <main className="auth">
      <div className="card stack">
        <h1>Set up this till</h1>
        {signedOut ? <p><Link href="/login">Sign in</Link> as someone who manages devices, then open <code>/pos</code> again.</p>
          : failed ? <Problem text={failed} />
          : !registers ? <Loading />
          : !registers.length ? <p>Add a register first under <Link href="/organisation">Organisation</Link>.</p>
          : (
            <form onSubmit={action.submit(async (v) => {
              const device = await api("/pos/devices", { body: v });
              await api("/auth/logout", { method: "POST" });
              await onDone({ id: device.id, token: device.token });
            })}>
              <Select label="Register" name="register_id" options={registers} required />
              <Field label="Name of this device" name="name" defaultValue="Till tablet" required />
              <p>You will be signed out on this device. Cashiers unlock it with their till PIN.</p>
              {action.error && <Problem text={action.error} />}
              <button disabled={action.busy}>Set up till</button>
            </form>
          )}
      </div>
    </main>
  );
}
