"use client";
import { useState } from "react";
import { Period } from "@/components/Period";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { day, daysAgo } from "@/lib/dates";
import { t } from "@/lib/i18n";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";

export function Accounts({ canManage }: { canManage: boolean }) {
  const accounts = useData<any[]>("/money-accounts");
  const settlements = useData<any[]>("/settlements");
  const action = useAction();
  const [ids, setIds] = useState({ transfer: uuid7(), settlement: uuid7() });
  const [done, setDone] = useState("");
  const options = (accounts.data ?? []).map((a): [string, string] => [a.id, a.name]);
  return (
    <section className="card stack">
      <DataTable caption="Cash and bank accounts" rows={accounts.data} error={accounts.error} columns={[
        { key: "name", header: t("common.name") }, { key: "kind", header: "Kind" }, { key: "balance", header: "Balance" },
      ]} />
      {canManage && <>
        <form className="row end" onSubmit={action.submit(async (v) => {
          await api("/money-accounts", { body: { name: v.name, kind: v.kind, opening_balance: v.opening || "0" } });
          await accounts.reload();
        })}>
          <Field label="Account name" name="name" required maxLength={200} />
          <Select label="Kind" name="kind" options={[["bank", "Bank"], ["cash", "Cash"]]} />
          <Field label="Opening balance" name="opening" inputMode="decimal" />
          <button className="secondary" disabled={action.busy}>Add account</button>
        </form>
        {options.length > 0 && <>
          <h2>Move money</h2>
          <form className="row end" onSubmit={action.submit(async (v) => {
            await api("/transfers-of-money", { body: { id: ids.transfer, from_id: v.from_id || null,
              to_id: v.to_id || null, amount: v.amount, on: v.on, note: v.note } });
            setIds({ ...ids, transfer: uuid7() });
            await accounts.reload();
          })}>
            <Select label="From" name="from_id" options={[["", "Outside (deposit)"], ...options]} />
            <Select label="To" name="to_id" options={[...options, ["", "Outside (withdrawal)"]]} />
            <Field label="Amount moved" name="amount" inputMode="decimal" required />
            <Field label="Moved on" name="on" type="date" defaultValue={day()} required />
            <Field label="Note" name="note" maxLength={300} />
            <button className="secondary" disabled={action.busy}>Move</button>
          </form>
          <h2>Check a settlement</h2>
          <p>Enter what the bank or payment provider actually paid; it is compared with what was taken, less fees.</p>
          <form className="row end" onSubmit={action.submit(async (v) => {
            setDone("");
            const got = await api<any>("/settlements", { body: { id: ids.settlement, ...v } });
            setIds({ ...ids, settlement: uuid7() });
            setDone(`Expected ${got.expected}, received ${got.received}, difference ${got.difference}`);
            await Promise.all([accounts.reload(), settlements.reload()]);
          })}>
            <Select label="Payment method" name="method" options={[["card", "Card"], ["qr", "QR / UPI"], ["bank", "Bank transfer"],
              ["terminal", "Card terminal (simulated)"], ["cash", "Cash"]]} />
            <Field label="Sales from" name="start" type="date" defaultValue={daysAgo(1)} required />
            <Field label="Sales to" name="end" type="date" defaultValue={daysAgo(1)} required />
            <Field label="Amount received" name="received" inputMode="decimal" required />
            <Field label="Received on" name="on" type="date" defaultValue={day()} required />
            <Select label="Into account" name="account_id" options={options} />
            <button disabled={action.busy}>Record settlement</button>
          </form>
        </>}
        {done && <Notice text={done} />}
      </>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Settlements" rows={settlements.data} error={settlements.error} columns={[
        { key: "on", header: "Received on" }, { key: "method", header: "Method" }, { key: "expected", header: "Expected" },
        { key: "received", header: "Received" }, { key: "difference", header: "Difference" },
      ]} />
    </section>
  );
}

export function Books() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: daysAgo(30), end: day() });
  const periods = useData("/periods");
  const action = useAction();
  return (
    <section className="card stack">
      <h2>Journal for your accounting system</h2>
      <p>Built from sales, payments, returns, purchases and expenses; every entry balances.</p>
      <Period value={range} onChange={setRange} />
      {can("expenses.export") && <p><a href={`/api/v1/journal.csv?start=${range.start}&end=${range.end}`} download>
        Download journal (CSV)</a></p>}
      <h2>Close a period</h2>
      <p role="status">{periods.data?.closed_through ? `Books are closed up to ${periods.data.closed_through}` : "No period is closed"}</p>
      {can("expenses.approve") && <form className="row end" onSubmit={action.submit(async (v) => {
        await api("/periods/close", { body: { through: v.through } });
        await periods.reload();
      })}>
        <Field label="Close up to" name="through" type="date" required />
        <button disabled={action.busy}>Close books</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      {periods.error && <Problem text={periods.error} />}
    </section>
  );
}
