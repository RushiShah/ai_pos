"use client";
import { StaffPick } from "@/components/Pickers";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

export function Setup({ branchId }: { branchId: string }) {
  const products = useData<any[]>("/products?limit=1000");
  const services = useData<any[]>("/salon/services");
  const resources = useData<any[]>(`/salon/resources?branch_id=${branchId}`);
  const packages = useData<any[]>("/salon/packages");
  const action = useAction();
  const items: [string, string][] = [["", "Choose"],
    ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])];
  const booked: [string, string][] = [["", "Choose"],
    ...(services.data ?? []).map((s): [string, string] => [s.product_id, s.name])];
  return (
    <section className="card stack">
      {action.error && <Problem text={action.error} />}
      <h2>Bookable services</h2>
      <ul aria-label="Services set up">
        {services.data?.map((s) => <li key={s.product_id}>{s.name} · {s.duration_minutes} min · {s.price}
          {Number(s.deposit) > 0 && ` · deposit ${s.deposit}`}{s.staff_ids.length > 0 && " · chosen staff only"}</li>)}
      </ul>
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api(`/salon/services/${v.product}`, { method: "PUT", body: { duration_minutes: Number(v.minutes),
          deposit: v.deposit || "0", staff_ids: v.only ? [v.only] : [] } });
        await services.reload();
      })}>
        <Select label="Product" name="product" required options={items} />
        <Field label="Length in minutes" name="minutes" type="number" min={5} step={5} defaultValue={60} required />
        <Field label="Deposit" name="deposit" inputMode="decimal" />
        <StaffPick label="Only this person" name="only" none="Anyone" />
        <button disabled={action.busy}>Save service</button>
      </form>
      <h2>Rooms and chairs</h2>
      <ul aria-label="Rooms">{resources.data?.map((r) => <li key={r.id}>{r.name}</li>)}</ul>
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/salon/resources", { body: { branch_id: branchId, name: v.name } });
        await resources.reload();
      })}>
        <Field label="Name of room or chair" name="name" required maxLength={200} />
        <button className="secondary" disabled={action.busy}>Add</button>
      </form>
      <h2>Packages</h2>
      <p>Selling the package product to a named customer gives them the sessions.</p>
      <ul aria-label="Packages">{packages.data?.map((p) => <li key={p.id}>{p.name}: {p.sessions} × {p.service},
        valid {p.valid_days} days</li>)}</ul>
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/salon/packages", { body: { product_id: v.product, service_id: v.service,
          sessions: Number(v.sessions), valid_days: Number(v.days) } });
        await packages.reload();
      })}>
        <Select label="Package product" name="product" required options={items} />
        <Select label="Gives sessions of" name="service" required options={booked} />
        <Field label="Sessions" name="sessions" type="number" min={1} defaultValue={5} required />
        <Field label="Valid for days" name="days" type="number" min={1} defaultValue={180} required />
        <button disabled={action.busy}>Add package</button>
      </form>
    </section>
  );
}
