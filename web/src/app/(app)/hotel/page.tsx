"use client";
import { useState } from "react";
import { Tabs, useBranch } from "@/components/Branch";
import { CustomerPick } from "@/components/Pickers";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const words = (value: string) => value.replaceAll("_", " ");

export default function Hotel() {
  const { branchId, picker } = useBranch();
  const [tab, setTab] = useState("stays");
  return (
    <>
      <h1>{t("nav.hotel")}</h1>
      {picker}
      <Tabs label="Hotel sections" value={tab} onChange={setTab} tabs={[["stays", "Bookings"], ["rooms", "Rooms"]]} />
      {branchId && tab === "stays" && <Stays key={branchId} branchId={branchId} />}
      {branchId && tab === "rooms" && <Rooms key={branchId} branchId={branchId} />}
    </>
  );
}

function Stays({ branchId }: { branchId: string }) {
  const { can } = useSession();
  const rows = useData<any[]>(`/hotel/stays?branch_id=${branchId}`);
  const [arrives, setArrives] = useState(day());
  const [departs, setDeparts] = useState(day(new Date(Date.now() + 86400000)));
  const free = useData<any[]>(arrives && departs > arrives
    ? `/hotel/availability?branch_id=${branchId}&arrives=${arrives}&departs=${departs}` : null);
  const action = useAction();
  const [open, setOpen] = useState<string>();
  return (
    <section className="card stack">
      {can("sales.create") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/hotel/stays", { body: { branch_id: branchId, customer_id: v.customer_id,
          room_type_id: v.room_type_id, arrives, departs, adults: Number(v.adults) } });
        await Promise.all([rows.reload(), free.reload()]);
      })}>
        <Field label="Arrives" type="date" value={arrives} onChange={(e) => setArrives(e.target.value)} required />
        <Field label="Leaves" type="date" value={departs} onChange={(e) => setDeparts(e.target.value)} required />
        <CustomerPick label="Guest" />
        <Select label="Room type" name="room_type_id" required options={[["", "Choose"],
          ...(free.data ?? []).map((r): [string, string] => [r.id, `${r.name} · ${r.rate} a night · ${r.free} free`])]} />
        <Field label="Adults" name="adults" type="number" min={1} max={20} defaultValue={1} />
        <button disabled={action.busy}>Book stay</button>
      </form>}
      {(action.error || free.error) && <Problem text={(action.error || free.error)!} />}
      <DataTable caption="Bookings" rows={rows.data} error={rows.error} columns={[
        { key: "number", header: "Booking" }, { key: "customer", header: "Guest" },
        { key: "room_type", header: "Room type" }, { key: "room", header: "Room" },
        { key: "arrives", header: "Arrives" }, { key: "departs", header: "Leaves" },
        { key: "status", header: "Status", render: (s: any) => `${words(s.status)}${s.payment ? ` · ${s.payment}` : ""}` },
        { key: "actions", header: t("common.actions"), render: (s: any) =>
          <button type="button" className="secondary" aria-label={`Open ${s.number}`}
            onClick={() => setOpen(s.id)}>Open</button> },
      ]} />
      {open && <Stay id={open} branchId={branchId} onClose={() => setOpen(undefined)}
        onChange={() => Promise.all([rows.reload(), free.reload()])} />}
    </section>
  );
}

function Stay({ id, branchId, onClose, onChange }:
  { id: string; branchId: string; onClose: () => void; onChange: () => Promise<unknown> }) {
  const { can } = useSession();
  const stay = useData(`/hotel/stays/${id}`);
  const rooms = useData<any[]>(`/hotel/rooms?branch_id=${branchId}`);
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  const s = stay.data;
  const send = (path: string, body: unknown = {}) => action.run(async () => {
    await api(`/hotel/stays/${id}/${path}`, { body });
    await Promise.all([stay.reload(), rooms.reload(), onChange()]);
  });
  return (
    <Dialog title={s ? `${s.number} · ${s.customer}` : "Booking"} onClose={onClose} drawer>
      {stay.error && <Problem text={stay.error} />}
      {!s ? <Loading /> : <div className="stack">
        <p>{s.room_type}{s.room && `, room ${s.room}`} · {s.arrives} to {s.departs} ({s.nights} night(s) at {s.rate})<br />
          <strong>Total {s.total}</strong> · {words(s.status)}</p>
        {s.status === "booked" && can("sales.create") && <form className="row end" onSubmit={action.submit(async (v) => {
          await send("check-in", { room_id: v.room_id });
        })}>
          <Select label="Room" name="room_id" required options={[["", "Choose"], ...(rooms.data ?? [])
            .filter((r) => r.room_type_id === s.room_type_id && !r.occupied && r.housekeeping === "clean")
            .map((r): [string, string] => [r.id, r.number])]} />
          <button disabled={action.busy}>Check in</button>
          <button type="button" className="secondary" onClick={() => send("cancel")}>Cancel booking</button>
          <button type="button" className="secondary" onClick={() => send("no-show")}>Did not come</button>
        </form>}
        {s.charges.length > 0 && <ul aria-label="Charges">{s.charges.map((c: any) => <li key={c.id}>
          {c.quantity} × {c.name} at {c.unit_price}{c.void_reason && ` (removed: ${c.void_reason})`}
          {!c.void_reason && s.status === "in_house" && can("sales.void") &&
            <button type="button" className="secondary" aria-label={`Remove ${c.name}`} onClick={() => {
              const reason = prompt("Why is this being removed?");
              if (reason) void send(`charges/${c.id}/void`, { reason });
            }}>Remove</button>}
        </li>)}</ul>}
        {s.status === "in_house" && can("sales.create") && <>
          <form className="row end" onSubmit={action.submit(async (v) => {
            await send("charges", { product_id: v.product_id, quantity: v.quantity });
          })}>
            <Select label="Item" name="product_id" required options={[["", "Choose"],
              ...(products.data ?? []).filter((p) => !p.has_variants).map((p): [string, string] => [p.id, p.name])]} />
            <Field label="How many" name="quantity" inputMode="decimal" defaultValue="1" required />
            <button className="secondary" disabled={action.busy}>Add to bill</button>
          </form>
          <button type="button" disabled={action.busy} onClick={() => send("check-out")}>Check out</button>
        </>}
        {s.bill && <Notice text={`${s.bill.number} for ${s.bill.total} is waiting at the till.`} />}
        {action.error && <Problem text={action.error} />}
      </div>}
    </Dialog>
  );
}

function Rooms({ branchId }: { branchId: string }) {
  const { can } = useSession();
  const rooms = useData<any[]>(`/hotel/rooms?branch_id=${branchId}`);
  const types = useData<any[]>("/hotel/room-types");
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  return (
    <section className="card stack">
      {can("products.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/hotel/room-types", { body: { name: v.name, product_id: v.product_id, sleeps: Number(v.sleeps) } });
        await types.reload();
      })}>
        <Field label="Name of the room type" name="name" required />
        <Select label="Charged per night as" name="product_id" required options={[["", "Choose"],
          ...(products.data ?? []).filter((p) => p.type === "service").map((p): [string, string] => [p.id, p.name])]} />
        <Field label="Sleeps" name="sleeps" type="number" min={1} max={20} defaultValue={2} />
        <button disabled={action.busy}>Add room type</button>
      </form>}
      {can("branches.edit") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/hotel/rooms", { body: { branch_id: branchId, number: v.number, room_type_id: v.room_type_id } });
        await rooms.reload();
      })}>
        <Field label="Room number" name="number" maxLength={20} required />
        <Select label="Of type" name="room_type_id"
          options={(types.data ?? []).map((r): [string, string] => [r.id, r.name])} />
        <button disabled={action.busy}>Add room</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Rooms" rows={rooms.data} error={rooms.error} columns={[
        { key: "number", header: "Room" }, { key: "room_type", header: "Type" },
        { key: "occupied", header: "Guest in", render: (r: any) => (r.occupied ? "Yes" : "") },
        { key: "housekeeping", header: "Housekeeping", render: (r: any) => can("sales.create")
          ? <select aria-label={`Housekeeping for room ${r.number}`} value={r.housekeeping} onChange={(e) =>
              action.run(async () => {
                await api(`/hotel/rooms/${r.id}/housekeeping`, { body: { state: e.target.value } });
                await rooms.reload();
              })}>
              <option value="clean">clean</option><option value="dirty">dirty</option>
              <option value="out_of_service">out of service</option>
            </select>
          : words(r.housekeeping) },
      ]} />
    </section>
  );
}
