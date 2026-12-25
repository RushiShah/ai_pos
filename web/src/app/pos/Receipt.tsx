"use client";
import { useState } from "react";
import { Field, Select } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import type { TillData } from "@/lib/pos/catalog";
import { deviceApi } from "@/lib/pos/device";
import { useAction } from "@/lib/use";
import type { Device } from "./Enrol";

export function Receipt({ data, device, sale, cashier, sync, onNew }: {
  data: TillData; device: Device; sale: any; cashier: string; sync: () => Promise<void>; onNew: () => void;
}) {
  const action = useAction();
  const [sent, setSent] = useState(false);
  const branding = data.tenant.branding ?? {};
  return (
    <main className="auth stack">
      <p role="status" className="notice no-print">Sale complete. Change: {data.tenant.currency} {sale.change}</p>
      <section className="card receipt" aria-label="Receipt">
        <h2>{branding.receipt_header || data.tenant.name}</h2>
        <p>{data.branch.name}{Object.values(data.branch.address ?? {}).length > 0 && <><br />{Object.values(data.branch.address).join(", ")}</>}<br />
          Receipt {sale.number}<br />{new Date(sale.sold_at).toLocaleString(data.tenant.locale)}<br />Served by {cashier}{sale.customer?.name && <><br />Customer: {sale.customer.name}</>}
          {Object.entries(sale.fields ?? {}).map(([k, v]) => <span key={k}><br />{k}: {String(v)}</span>)}</p>
        <table>
          <tbody>
            {sale.lines.map((line: any, i: number) => (
              <tr key={i}><td>{line.quantity} × {line.name}</td><td>{sale.lineTotals[i].gross}</td></tr>
            ))}
            {(sale.promotions ?? []).map((p: any, i: number) => (
              <tr key={`offer-${i}`}><td>Includes {p.name}</td><td>-{p.amount}</td></tr>
            ))}
            {Object.entries(sale.totals.taxes).map(([name, value]) => (
              <tr key={name}><td>{name}</td><td>{String(value)}</td></tr>
            ))}
            <tr><th scope="row">Total {data.tenant.currency}</th><td><strong>{sale.totals.payable}</strong></td></tr>
            {Number(sale.deposit) > 0 && <tr><td>Deposit paid</td><td>{sale.deposit}</td></tr>}
            {sale.payments.map((p: any) => (
              <tr key={p.id}><td>{sale.methods.find((m: any) => m.key === p.method)?.name ?? p.method}
                {p.reference && ` (${p.reference})`}</td><td>{p.amount}</td></tr>
            ))}
            {Number(sale.tendered) > 0 && <><tr><td>Cash received</td><td>{sale.tendered}</td></tr>
              <tr><td>Change</td><td>{sale.change}</td></tr></>}
            {Number(sale.balance) > 0 && <tr><th scope="row">Balance due</th><td><strong>{sale.balance}</strong></td></tr>}
          </tbody>
        </table>
        {branding.receipt_footer && <p>{branding.receipt_footer}</p>}
      </section>
      <div className="row no-print">
        <button type="button" autoFocus onClick={onNew}>New sale</button>
        <button type="button" className="secondary" onClick={() => print()}>Print</button>
      </div>
      <form className="card no-print" onSubmit={action.submit(async (v) => {
        setSent(false);
        await sync(); // the server can only send a sale it has
        await deviceApi(device.token, `/pos/sales/${sale.id}/receipt`, v);
        setSent(true);
      })}>
        <Select label="Send by" name="channel" options={[["email", "Email"], ["sms", "SMS"], ["whatsapp", "WhatsApp"]]} />
        <Field label="Email or phone number" name="to" required />
        {action.error && <Problem text={action.error} />}
        {sent && <Notice text="Receipt sent (simulated)" />}
        <button className="secondary" disabled={action.busy}>Send receipt</button>
      </form>
    </main>
  );
}
