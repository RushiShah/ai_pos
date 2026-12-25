"use client";
import { Field, Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";

export function Setup({ branchId }: { branchId: string }) {
  const tables = useData<any[]>(`/restaurant/tables?branch_id=${branchId}`);
  const stations = useData<any[]>(`/restaurant/stations?branch_id=${branchId}`);
  const groups = useData<any[]>("/restaurant/modifier-groups");
  const categories = useData<any[]>("/categories");
  const products = useData<any[]>("/products?limit=1000");
  const action = useAction();
  const items = (products.data ?? []).map((p): [string, string] => [p.id, p.name]);
  const name = new Map(items);
  const failed = action.error || tables.error || stations.error || groups.error || products.error;
  return (
    <section className="card stack">
      {failed && <Problem text={failed} />}
      <h2>Tables</h2>
      <ul aria-label="Tables set up">
        {tables.data?.map((x) => <li key={x.id} className="row">{x.name} · {x.seats} seats{x.area && ` · ${x.area}`}
          <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/restaurant/tables/${x.id}/archive`, { method: "POST" });
            await tables.reload();
          })}>Remove {x.name}</button></li>)}
      </ul>
      <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/restaurant/tables", { body: { branch_id: branchId, name: v.name, area: v.area,
          seats: Number(v.seats) } });
        await tables.reload();
      })}>
        <Field label="Table name" name="name" required maxLength={200} />
        <Field label="Area" name="area" maxLength={100} />
        <Field label="Seats" name="seats" type="number" min={1} defaultValue={4} required />
        <button disabled={action.busy}>Add table</button>
      </form>

      <h2>Kitchen stations</h2>
      <p>Dishes go to the station that holds their category. A station with no category takes the rest.</p>
      <ul aria-label="Stations">
        {stations.data?.map((s) => <li key={s.id} className="row">{s.name}
          <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/restaurant/stations/${s.id}`, { method: "DELETE" });
            await stations.reload();
          })}>Remove {s.name}</button></li>)}
      </ul>
      <form className="row end" onSubmit={action.submit(async (v, form) => {
        await api("/restaurant/stations", { body: { branch_id: branchId, name: v.name,
          category_ids: form.getAll("categories") } });
        await stations.reload();
      })}>
        <Field label="Station name" name="name" required maxLength={200} />
        <Select label="Categories" name="categories" multiple
          options={(categories.data ?? []).map((c): [string, string] => [c.id, c.name])} />
        <button disabled={action.busy}>Add station</button>
      </form>

      <h2>Choices and add-ons</h2>
      <p>Each choice is a product, so it has its own price and stock. Recipes are products of type kit.</p>
      <ul aria-label="Choice groups">
        {groups.data?.map((g) => <li key={g.id} className="row">
          {g.name}: {g.option_ids.map((id: string) => name.get(id)).join(", ")} on {g.product_ids.length} dishes
          <button type="button" className="secondary" onClick={() => action.run(async () => {
            await api(`/restaurant/modifier-groups/${g.id}`, { method: "DELETE" });
            await groups.reload();
          })}>Remove {g.name}</button></li>)}
      </ul>
      <form className="row end" onSubmit={action.submit(async (v, form) => {
        await api("/restaurant/modifier-groups", { body: { name: v.name, min_select: Number(v.min),
          max_select: Number(v.max), option_ids: form.getAll("options"), product_ids: form.getAll("dishes") } });
        await groups.reload();
      })}>
        <Field label="Group name" name="name" required maxLength={200} />
        <Field label="Fewest choices" name="min" type="number" min={0} defaultValue={0} required />
        <Field label="Most choices" name="max" type="number" min={1} defaultValue={1} required />
        <Select label="Choices offered" name="options" multiple required options={items} />
        <Select label="On these dishes" name="dishes" multiple required options={items} />
        <button disabled={action.busy}>Add group</button>
      </form>
    </section>
  );
}
