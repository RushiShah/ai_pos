"use client";
import { useEffect, useState } from "react";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";
import { TicketDialog } from "./Ticket";

export function Floor({ branchId }: { branchId: string }) {
  const floor = useData<any[]>(`/restaurant/floor?branch_id=${branchId}`);
  const tickets = useData<any[]>(`/restaurant/tickets?branch_id=${branchId}`);
  const [open, setOpen] = useState("");
  const action = useAction();
  const reload = async () => { await Promise.all([floor.reload(), tickets.reload()]); };
  // other people are taking orders too
  useEffect(() => {
    const timer = setInterval(() => void reload(), 15000);
    return () => clearInterval(timer);
  });

  const start = (body: object) => action.run(async () => {
    const made = await api<any>("/restaurant/tickets", { body: { id: uuid7(), branch_id: branchId, ...body } });
    setOpen(made.id);
    await reload();
  });
  const elsewhere = (tickets.data ?? []).filter((x) => !x.table_id && x.status === "open");
  return (
    <section className="card stack">
      {(floor.error || tickets.error || action.error) && <Problem text={floor.error || tickets.error || action.error} />}
      <h2>Tables</h2>
      <div className="tiles" role="group" aria-label="Tables">
        {floor.data?.map((table) => (
          <button key={table.id} type="button" className="secondary tile" disabled={action.busy}
            onClick={() => table.ticket ? setOpen(table.ticket.id)
              : void start({ order_type: "dine_in", table_id: table.id })}>
            <span>{table.name}{table.area && ` · ${table.area}`}</span>
            <strong>{table.ticket ? table.ticket.total : "Free"}</strong>
          </button>
        ))}
      </div>
      {floor.data?.length === 0 && <p>No tables yet. Add them under Setup.</p>}
      <h2>Takeaway, pickup and delivery</h2>
      <div className="row">
        {([["takeaway", "New takeaway"], ["pickup", "New pickup"], ["delivery", "New delivery"]] as const)
          .map(([order_type, label]) => <button key={order_type} type="button" className="secondary"
            disabled={action.busy} onClick={() => void start({ order_type })}>{label}</button>)}
        <button type="button" className="secondary" disabled={action.busy} onClick={() => action.run(async () => {
          await api("/restaurant/delivery/simulate", { body: { branch_id: branchId } });
          await reload();
        })}>Simulate a delivery partner order</button>
      </div>
      <div className="tiles" role="group" aria-label="Open orders">
        {elsewhere.map((x) => (
          <button key={x.id} type="button" className="secondary tile" onClick={() => setOpen(x.id)}>
            <span>{x.number} · {x.order_type}{x.simulated && " (simulated)"}</span>
            <strong>{x.total}</strong>
          </button>
        ))}
      </div>
      {open && <TicketDialog id={open} branchId={branchId} tables={floor.data ?? []}
        others={(tickets.data ?? []).filter((x) => x.id !== open && x.status === "open")}
        onClose={() => { setOpen(""); void reload(); }} />}
    </section>
  );
}
