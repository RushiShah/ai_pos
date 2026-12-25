"use client";
import { DataTable } from "@/components/ui/DataTable";
import { Empty, Loading, Problem } from "@/components/ui/States";
import { Dialog } from "@/components/ui/Dialog";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

export function KeyUsage({ apiKey, onClose }: { apiKey: any; onClose: () => void }) {
  const rows = useData<any[]>(`/api-keys/${apiKey.id}/usage`);
  return (
    <Dialog title={`Use of ${apiKey.name}`} onClose={onClose}>
      {rows.error && <Problem text={rows.error} />}
      {!rows.data ? <Loading /> : !rows.data.length ? <Empty text="No calls yet" />
        : <ul>{rows.data.map((r) => <li key={r.day}>{r.day}: {r.calls} call(s)</li>)}</ul>}
    </Dialog>
  );
}

/** Webhooks and messages that were given up on. */
export function DeadLetters() {
  const rows = useData<any[]>("/dead-letters");
  const action = useAction();
  return (
    <section className="card stack">
      <h2>Not delivered</h2>
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Not delivered" rows={rows.data} error={rows.error} columns={[
        { key: "at", header: "When", render: (d: any) => new Date(d.at).toLocaleString() },
        { key: "to", header: "To" }, { key: "what", header: "What" }, { key: "error", header: "Problem" },
        { key: "act", header: "Actions", render: (d: any) => <button type="button" className="secondary"
          aria-label={`Try ${d.what} to ${d.to} again`} onClick={() => action.run(async () => {
            await api(`/dead-letters/${d.kind}/${d.id}/retry`, { method: "POST" });
            await rows.reload();
          })}>Try again</button> },
      ]} />
    </section>
  );
}
