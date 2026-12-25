"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";

const readFile = (file: File) => new Promise<string>((done, failed) => {
  const reader = new FileReader();
  reader.onload = () => done(String(reader.result));
  reader.onerror = failed;
  reader.readAsDataURL(file);
});

export function Expenses() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: daysAgo(30), end: day() });
  const rows = useData<any[]>(`/expenses?start=${range.start}&end=${range.end}`);
  const categories = useData<any[]>("/expense-categories");
  const branches = useData<any[]>("/branches");
  const accounts = useData<any[]>(can("expenses.approve") ? "/money-accounts" : null);
  const [adding, setAdding] = useState<string>();
  const [reversing, setReversing] = useState<any>();
  const action = useAction();
  return (
    <section className="card stack">
      <Period value={range} onChange={setRange} />
      {can("expenses.create") && <>
        <form className="row end" onSubmit={action.submit(async (v) => {
          await api("/expense-categories", { body: { name: v.name, account: v.account || "6100 Expenses" } });
          await categories.reload();
        })}>
          <Field label="New category" name="name" required maxLength={200} />
          <Field label="Ledger account" name="account" placeholder="6100 Expenses" maxLength={60} />
          <button className="secondary" disabled={action.busy}>Add category</button>
        </form>
        <p><button type="button" disabled={!categories.data?.length || !branches.data?.length}
          onClick={() => setAdding(uuid7())}>Add expense</button></p>
      </>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Expenses" rows={rows.data} error={rows.error} columns={[
        { key: "spent_on", header: "Day" }, { key: "category", header: "Category" }, { key: "supplier", header: "Paid to" },
        { key: "note", header: "Note" }, { key: "amount", header: "Amount" }, { key: "tax_amount", header: "Of which tax" },
        { key: "actions", header: t("common.actions"), render: (e) => <span className="row">
          {e.attachment && <a href={`/api/v1/expenses/${e.id}/attachment`}>{e.attachment}</a>}
          {e.reversed ? "Reversed" : !e.reverses && can("expenses.approve") &&
            <button type="button" className="secondary" aria-label={`Reverse ${e.amount} ${e.category}`}
              onClick={() => setReversing(e)}>Reverse</button>}
        </span> },
      ]} />
      {adding && <FormDialog title="Add expense" onClose={() => setAdding(undefined)} onSubmit={async (v, form) => {
        const file = form.get("file") as File;
        await api("/expenses", { body: { id: adding, branch_id: v.branch_id, category_id: v.category_id, amount: v.amount,
          tax_amount: v.tax_amount || "0", supplier: v.supplier, note: v.note, spent_on: v.spent_on,
          account_id: v.account_id || null,
          attachment: file?.size ? { name: file.name, data_url: await readFile(file) } : null } });
        await rows.reload();
      }}>
        <Select label="Branch" name="branch_id" options={(branches.data ?? []).map((b) => [b.id, b.name])} />
        <Select label="Category" name="category_id" options={(categories.data ?? []).map((c) => [c.id, c.name])} />
        <Field label="Amount including tax" name="amount" inputMode="decimal" required />
        <Field label="Tax included" name="tax_amount" inputMode="decimal" />
        <Field label="Paid to" name="supplier" maxLength={200} />
        <Field label="Note" name="note" maxLength={500} />
        <Field label="Day spent" name="spent_on" type="date" defaultValue={day()} required />
        <Select label="Paid from" name="account_id"
          options={[["", "Not yet paid"], ...(accounts.data ?? []).map((a): [string, string] => [a.id, a.name])]} />
        <Field label="Receipt file (up to 5 MB)" name="file" type="file" />
      </FormDialog>}
      {reversing && <FormDialog title="Reverse this expense" submitLabel="Reverse" onClose={() => setReversing(undefined)}
        onSubmit={async (v) => {
          await api(`/expenses/${reversing.id}/reverse`, { body: { reason: v.reason } });
          await rows.reload();
        }}>
        <Field label="Reason" name="reason" required maxLength={300} />
      </FormDialog>}
    </section>
  );
}
