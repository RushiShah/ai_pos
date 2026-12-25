"use client";
import { useState } from "react";
import { Field } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

/** A private link that shows one customer or supplier their own orders. Shown once, when made. */
export function PortalLinks({ kind, subjectId, branchId }:
  { kind: "customer" | "supplier"; subjectId: string; branchId?: string }) {
  const links = useData<any[]>(`/portal-links?kind=${kind}&subject_id=${subjectId}`);
  const action = useAction();
  const [made, setMade] = useState("");
  const live = (links.data ?? []).filter((l) => !l.revoked && new Date(l.expires_at) > new Date());
  return (
    <section className="stack">
      <h3>Their own page</h3>
      {live.map((l) => <div key={l.id} className="row spread">
        <span>Link until {new Date(l.expires_at).toLocaleDateString()}
          {l.last_used_at ? `, last used ${new Date(l.last_used_at).toLocaleDateString()}` : ", not used yet"}</span>
        <button type="button" className="secondary" onClick={() => action.run(async () => {
          await api(`/portal-links/${l.id}/revoke`, { method: "POST" });
          setMade("");
          await links.reload();
        })}>Switch off</button>
      </div>)}
      <button type="button" className="secondary" disabled={action.busy} onClick={() => action.run(async () => {
        const got = await api("/portal-links", { body: { kind, subject_id: subjectId, branch_id: branchId ?? null } });
        setMade(`${location.origin}/portal#${got.token}`);
        await links.reload();
      })}>Make a private link</button>
      {made && <Field label="Private link" readOnly value={made} onFocus={(e) => e.target.select()}
        hint="Send it to them now: it cannot be shown again. Anyone who has it can use it." />}
      {(action.error || links.error) && <Problem text={(action.error || links.error)!} />}
    </section>
  );
}
