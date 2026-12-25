"use client";
import { useState } from "react";
import { useBranch } from "@/components/Branch";
import { PortalLinks } from "@/components/PortalLinks";
import { useSession } from "@/components/ui/AppShell";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Empty, Loading, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";

export function Profile({ id, onClose, onChange }: { id: string; onClose: () => void; onChange: () => Promise<unknown> }) {
  const { can, modules } = useSession();
  const { branchId, picker } = useBranch();
  const customer = useData(`/customers/${id}`);
  const action = useAction();
  const [redeemId, setRedeemId] = useState(uuid7); // the same id if it has to be sent again
  const c = customer.data;
  return (
    <Dialog title={c?.name ?? "Customer"} onClose={onClose} drawer>
      {customer.error && <Problem text={customer.error} />}
      {!c ? <Loading /> : <div className="stack">
        <p><strong>Spent {c.spent}</strong> in {c.visits} visit(s). Owes {c.owed}. Credit {c.credit}.<br />
          {c.points} points{c.tier && `, ${c.tier} tier`}</p>
        {[c.address, ...c.addresses.map((a: any) => `${a.label}: ${a.text}`)].filter(Boolean).map((a: string) =>
          <p key={a}>{a}</p>)}
        {can("customers.edit") && Number(c.points) > 0 && <form className="row end" onSubmit={action.submit(async (v) => {
          await api(`/customers/${id}/redeem`, { body: { id: redeemId, points: Number(v.points) } });
          setRedeemId(uuid7());
          await Promise.all([customer.reload(), onChange()]);
        })}>
          <Field label="Points to turn into credit" name="points" type="number" min={1} max={Number(c.points)} required />
          <button disabled={action.busy}>Redeem</button>
        </form>}
        {c.favourites.length > 0 && <>
          <h3>Buys most</h3>
          <ul>{c.favourites.map((f: any) => <li key={f.name}>{f.quantity} × {f.name}</li>)}</ul>
        </>}
        <h3>Purchases</h3>
        {!c.sales.length && <Empty text="Nothing yet" />}
        <ul aria-label="Purchases">{c.sales.map((s: any) =>
          <li key={s.id}>{new Date(s.sold_at).toLocaleDateString()} {s.number} {s.total}</li>)}</ul>
        <h3>Notes and feedback</h3>
        <ul aria-label="Notes">{c.notes.map((n: any) =>
          <li key={n.id}><strong>{n.kind}</strong>{n.rating && ` ${n.rating}/5`} {n.text}</li>)}</ul>
        {can("customers.edit") && <form className="stack" onSubmit={action.submit(async (v, form) => {
          await api(`/customers/${id}/notes`, { body: { kind: v.kind, text: v.text, rating: v.rating ? Number(v.rating) : null } });
          await customer.reload();
          (document.getElementById("note-form") as HTMLFormElement | null)?.reset();
        })} id="note-form">
          <Select label="Kind" name="kind" options={[["note", "Note"], ["feedback", "Feedback"], ["support", "Support"]]} />
          <TextArea label="What happened" name="text" required />
          <Field label="Rating out of 5 (optional)" name="rating" type="number" min={1} max={5} />
          <button className="secondary" disabled={action.busy}>Add note</button>
        </form>}
        {can("customers.edit") && modules.has("wholesale") && <>
          {picker}
          {branchId && <PortalLinks kind="customer" subjectId={id} branchId={branchId} />}
        </>}
        {(can("customers.export") || can("tenant.administer")) && <>
          <h3>Their data</h3>
          {can("customers.export") && <a href={`/api/v1/customers/${id}/data`} download="customer-data.json">
            Download everything held about them</a>}
          {can("tenant.administer") && <form className="row end" onSubmit={action.submit(async (v) => {
            await api(`/customers/${id}/erase`, { body: { confirm: v.confirm } });
            await onChange();
            onClose();
          })}>
            <Field label="Type their name to erase their personal data" name="confirm" required />
            <button className="danger" disabled={action.busy}>Erase for good</button>
          </form>}
          <p>Erasing removes name, contact details and notes. Sales and invoices stay, as accounts must.</p>
        </>}
        {action.error && <Problem text={action.error} />}
      </div>}
    </Dialog>
  );
}

export function Duplicates({ onClose, onChange }: { onClose: () => void; onChange: () => Promise<unknown> }) {
  const groups = useData<any[][]>("/customers/duplicates");
  const action = useAction();
  return (
    <Dialog title="Possible duplicates" onClose={onClose} drawer>
      {groups.error && <Problem text={groups.error} />}
      {action.error && <Problem text={action.error} />}
      {groups.data && !groups.data.length && <Empty text="No duplicates found" />}
      {groups.data?.map((group) => (
        <ul key={group[0].id} className="line">
          {group.map((c, i) => (
            <li key={c.id} className="row spread">
              <span>{c.name} {c.phone} {c.email}</span>
              {i > 0 ? <button type="button" className="secondary" disabled={action.busy}
                aria-label={`Merge ${c.name} into ${group[0].name}`} onClick={() => action.run(async () => {
                  await api(`/customers/${group[0].id}/merge`, { body: { from_id: c.id } });
                  await Promise.all([groups.reload(), onChange()]);
                })}>Merge into {group[0].name}</button> : <span>Kept</span>}
            </li>
          ))}
        </ul>
      ))}
    </Dialog>
  );
}
