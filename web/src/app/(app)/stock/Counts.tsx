"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAction, useData } from "@/lib/use";
import type { Shared } from "./Levels";

export function Counts({ places }: Shared) {
  const { can } = useSession();
  const rows = useData<any[]>("/stock/counts");
  const action = useAction();
  const [starting, setStarting] = useState(false);
  const [entering, setEntering] = useState<any>();
  const [reviewing, setReviewing] = useState<any>();
  return (
    <>
      {can("inventory.create") && <button type="button" onClick={() => setStarting(true)}>New count</button>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Counts" rows={rows.data} error={rows.error} columns={[
        { key: "number", header: "Number" }, { key: "warehouse", header: "Warehouse" },
        { key: "status", header: "Status" },
        { key: "id", header: "", render: (c: any) => <span className="row">
          {(c.status === "open" || c.status === "review") && can("inventory.create") && <button type="button"
            className="secondary" aria-label={`Enter figures for ${c.number}`} onClick={() => setEntering(c)}>Enter figures</button>}
          {c.status !== "open" && <button type="button" className="secondary" aria-label={`Review ${c.number}`}
            onClick={() => setReviewing(c)}>Review</button>}
        </span> },
      ]} />
      {starting && (
        <FormDialog title="New count" submitLabel="Start counting" onClose={() => setStarting(false)}
          onSubmit={async (v, form) => {
            await api("/stock/counts", { body: { warehouse_id: v.warehouse_id, blind: form.has("blind") } });
            await rows.reload();
          }}>
          <Select label="Warehouse" name="warehouse_id" options={places} />
          <label className="check"><input type="checkbox" name="blind" defaultChecked />
            Do not show expected figures while counting</label>
        </FormDialog>
      )}
      {entering && (
        <FormDialog title={`Count ${entering.number}`} submitLabel="Submit figures" onClose={() => setEntering(undefined)}
          onSubmit={async (_, form) => {
            const counted = form.getAll("counted");
            await api(`/stock/counts/${entering.id}/submit`, { body: {
              lines: entering.lines.map((l: any, i: number) => ({ product_id: l.product_id, counted: counted[i] })),
            } });
            await rows.reload();
          }}>
          {entering.lines.map((l: any) => <Field key={l.product_id} label={`Counted: ${l.name}`} name="counted"
            inputMode="decimal" required hint={l.expected === null ? undefined : `Expected ${l.expected}`} />)}
        </FormDialog>
      )}
      {reviewing && (
        <FormDialog title={`Variances on ${reviewing.number}`} onClose={() => setReviewing(undefined)}
          submitLabel={reviewing.status === "review" && can("inventory.approve") ? "Approve and post" : "Close"}
          onSubmit={async () => {
            if (reviewing.status !== "review" || !can("inventory.approve")) return;
            await api(`/stock/counts/${reviewing.id}/post`, { body: {} });
            await rows.reload();
          }}>
          <DataTable caption="Variances" rows={reviewing.lines.map((l: any) => ({ ...l, id: l.product_id }))} columns={[
            { key: "name", header: "Product" }, { key: "expected", header: "Expected" },
            { key: "counted", header: "Counted" }, { key: "variance", header: "Variance" }]} />
        </FormDialog>
      )}
    </>
  );
}
