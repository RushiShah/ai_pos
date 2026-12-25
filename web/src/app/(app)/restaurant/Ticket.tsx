"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";

export function TicketDialog({ id, branchId, tables, others, onClose }:
  { id: string; branchId: string; tables: any[]; others: any[]; onClose: () => void }) {
  const { can } = useSession();
  const ticket = useData<any>(`/restaurant/tickets/${id}`);
  const menu = useData<any[]>(`/restaurant/menu?branch_id=${branchId}`);
  const action = useAction();
  const [dishId, setDish] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [marked, setMarked] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [done, setDone] = useState("");
  const data = ticket.data;
  const dish = menu.data?.find((d) => d.id === dishId);
  const open = data?.status === "open";

  const call = (path: string, body?: object) => action.run(async () => {
    setDone("");
    const reply = await api<any>(`/restaurant/tickets/${id}${path}`, { method: "POST", body });
    if (reply.document_id) setDone(`${reply.number} for ${reply.total} is waiting at the till under Quotes and orders.`);
    setMarked([]);
    await ticket.reload();
  });

  return (
    <Dialog title={data ? `${data.table ?? data.number} · ${data.order_type.replace("_", " ")}` : "Order"} onClose={onClose}>
      {!data && !ticket.error && <Loading />}
      {(ticket.error || menu.error || action.error) && <Problem text={ticket.error || menu.error || action.error} />}
      {done && <Notice text={done} />}
      {data && <div className="stack">
        <p>Status: <strong>{data.status}</strong> · Total {data.total}</p>
        <ul className="stack" aria-label="Order lines">
          {data.items.map((i: any) => (
            <li key={i.id} className="stack">
              <span>
                {open && !i.billed && i.status !== "void" && <input type="checkbox" aria-label={`Choose ${i.name}`}
                  checked={marked.includes(i.id)}
                  onChange={(e) => setMarked(e.target.checked ? [...marked, i.id] : marked.filter((x) => x !== i.id))} />}
                {" "}<strong>{i.quantity} × {i.name}</strong> {i.amount} · {i.billed ? "billed" : i.status}
                {i.modifiers.length > 0 && ` · ${i.modifiers.join(", ")}`}{i.note && ` · ${i.note}`}
                {i.reason && ` · ${i.reason}`}
              </span>
              {open && !i.billed && i.status !== "void" && <span className="row">
                <button type="button" className="secondary" disabled={!reason || action.busy}
                  onClick={() => call(`/items/${i.id}/void`, { reason })}>Void {i.name}</button>
                {can("sales.approve") && <button type="button" className="secondary" disabled={!reason || action.busy}
                  onClick={() => call(`/items/${i.id}/comp`, { reason })}>Give {i.name} free</button>}
                {Number(i.quantity) > 1 && <button type="button" className="secondary" disabled={action.busy}
                  onClick={() => call(`/items/${i.id}/split`, { quantity: "1" })}>Split one {i.name} off</button>}
              </span>}
            </li>
          ))}
        </ul>
        {data.items.length === 0 && <p>Nothing ordered yet.</p>}
        {open && <>
          {data.items.length > 0 && <Field label="Reason for voiding or giving free" value={reason} maxLength={200}
            onChange={(e) => setReason(e.target.value)} />}
          <form className="stack" onSubmit={action.submit(async (v, form) => {
            const node = document.getElementById("add-item") as HTMLFormElement;
            await api(`/restaurant/tickets/${id}/items`, { body: { items: [{ id: uuid7(), product_id: v.dish,
              quantity: v.quantity, modifiers: picked, note: v.note }] } });
            node.reset();
            setDish("");
            setPicked([]);
            await ticket.reload();
          })} id="add-item">
            <Select label="Dish" name="dish" required value={dishId}
              onChange={(e) => { setDish(e.target.value); setPicked([]); }}
              options={[["", "Choose a dish"], ...(menu.data ?? []).map((d): [string, string] => [d.id, `${d.name} · ${d.price}`])]} />
            {dish?.groups.map((g: any) => (
              <fieldset key={g.name}>
                <legend>{g.name} (choose {g.min_select} to {g.max_select})</legend>
                {g.options.map((o: any) => (
                  <label key={o.id} className="row">
                    <input type="checkbox" checked={picked.includes(o.id)}
                      onChange={(e) => setPicked(e.target.checked ? [...picked, o.id] : picked.filter((x) => x !== o.id))} />
                    {o.name} · {o.price}
                  </label>
                ))}
              </fieldset>
            ))}
            <div className="row end">
              <Field label="Quantity" name="quantity" inputMode="decimal" defaultValue="1" required />
              <Field label="Note for the kitchen" name="note" maxLength={300} />
              <button disabled={action.busy}>Add to order</button>
            </div>
          </form>
          <div className="row">
            <button type="button" disabled={action.busy || !data.items.some((i: any) => i.status === "new")}
              onClick={() => call("/send")}>Send to kitchen</button>
            <button type="button" disabled={action.busy || !data.items.length}
              onClick={() => call("/bill", marked.length ? { items: marked } : undefined)}>
              {marked.length ? "Bill chosen lines" : "Bill everything"}
            </button>
          </div>
          <div className="row end">
            <Select label="Move to table" value="" onChange={(e) => e.target.value && call("/move", { table_id: e.target.value })}
              options={[["", "Choose"], ...tables.filter((x) => !x.ticket).map((x): [string, string] => [x.id, x.name])]} />
            {others.length > 0 && <Select label="Merge another order into this one" value=""
              onChange={(e) => e.target.value && call("/merge", { from_id: e.target.value })}
              options={[["", "Choose"], ...others.map((x): [string, string] => [x.id, x.table ?? x.number])]} />}
          </div>
        </>}
      </div>}
    </Dialog>
  );
}
