"use client";
import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Badge, Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { uuid7 } from "@/lib/pos/device";
import { t } from "@/lib/i18n";
import { money } from "@/lib/money";
import { useAction, useData } from "@/lib/use";

const FLAGS: Record<string, string> = {
  price_differs: "Price differs", tax_differs: "Tax differs", totals_differ: "Totals differ", self_checkout_rule: "Self-checkout rule",
  product_archived: "Product was archived", stock_negative: "Stock went below zero",
  cashier_not_permitted: "Cashier not permitted", discount_not_permitted: "Discount not permitted",
  device_revoked: "Till was switched off", clock_wrong: "Till clock was wrong", underpaid: "Underpaid",
  currency_differs: "Currency differs", no_warehouse: "No warehouse for stock",
};

function Flags({ sale }: { sale: any }) {
  return <span className="row">{sale.flags.map((f: string) => <Badge key={f} tone="warn">{FLAGS[f] ?? f}</Badge>)}</span>;
}

function Detail({ id, onClose, onChange }: { id: string; onClose: () => void; onChange: () => Promise<unknown> }) {
  const { can } = useSession();
  const sale = useData(`/sales/${id}`);
  const action = useAction();
  const [copy, setCopy] = useState("");
  const [sent, setSent] = useState(false);
  const [paymentId, setPaymentId] = useState(uuid7); // the same id if it has to be sent again
  const s = sale.data;
  return (
    <Dialog title={s ? `Receipt ${s.number}` : "Sale"} onClose={onClose} drawer>
      {sale.error && <Problem text={sale.error} />}
      {!s ? <Loading /> : <div className="stack">
        <p>{new Date(s.sold_at).toLocaleString()} · {s.cashier}{s.buyer?.name && ` · ${s.buyer.name} ${s.buyer.phone}`}</p>
        {Object.entries(s.fields).map(([k, v]) => <p key={k}>{k}: {String(v)}</p>)}
        <Flags sale={s} />
        {s.conflicts > 0 && <Problem text="A different sale arrived with the same ID and was kept for review." />}
        <ul>{s.lines.map((l: any, i: number) => <li key={i}>{l.quantity} × {l.name} at {l.unit_price}</li>)}</ul>
        <p><strong>Total {s.currency} {s.totals.payable}</strong>{s.note && ` · ${s.note}`}</p>
        <ul aria-label="Payments">{s.payments.map((p: any, i: number) => (
          <li key={i}>{p.method} {p.amount}{p.reference && ` (${p.reference})`}</li>
        ))}</ul>
        {Number(s.balance) > 0 && <>
          <p><strong>Owed: {s.currency} {s.balance}</strong></p>
          {can("payments.create") && <form onSubmit={action.submit(async (v) => {
            await api(`/sales/${id}/payments`, { body: { ...v, id: paymentId } });
            setPaymentId(uuid7());
            await Promise.all([sale.reload(), onChange()]);
          })}>
            <Select label="Paid by" name="method" options={s.methods.map((m: any) => [m.key, m.name])} />
            <Field label="Amount received" name="amount" inputMode="decimal" defaultValue={s.balance} required />
            <Field label="Reference" name="reference" />
            <button disabled={action.busy}>Record payment</button>
          </form>}
        </>}
        {s.returns.map((r: any) => <section key={r.id} aria-label={`Return ${r.number}`}>
          <pre className="receipt">{r.text}</pre>
        </section>)}
        {s.resolutions.map((note: string, i: number) => <Notice key={i} text={`Reviewed: ${note}`} />)}
        {(s.flags.length > 0 || s.conflicts > 0) && !s.resolutions.length && can("sales.approve") && (
          <form onSubmit={action.submit(async (v) => {
            await api(`/sales/${id}/resolve`, { body: v });
            await Promise.all([sale.reload(), onChange()]);
          })}>
            <Field label="What did you check?" name="note" required />
            <button disabled={action.busy}>Mark as reviewed</button>
          </form>
        )}
        {s.invoice_text && <>
          <pre className="receipt">{s.invoice_text}</pre>
          <button type="button" className="secondary" onClick={() => print()}>Print invoice</button>
        </>}
        {!s.invoice && s.can_invoice && can("sales.create") && (
          <form onSubmit={action.submit(async (v) => {
            await api(`/sales/${id}/invoice`, { body: v });
            await sale.reload();
          })}>
            <Field label="Buyer name" name="name" defaultValue={s.buyer?.name} required />
            <Field label="Buyer address" name="address" />
            <Field label="Buyer tax number" name="tax_number" />
            <button disabled={action.busy}>Issue invoice</button>
          </form>
        )}
        <button type="button" className="secondary" onClick={() => action.run(async () => {
          setCopy((await api(`/sales/${id}/reprint`, { method: "POST" })).text);
        })}>Reprint receipt</button>
        {copy && <>
          <pre className="receipt">{copy}</pre>
          <button type="button" className="secondary" onClick={() => print()}>Print</button>
        </>}
        <form onSubmit={action.submit(async (v) => {
          setSent(false);
          await api(`/sales/${id}/receipt`, { body: v });
          setSent(true);
        })}>
          <Select label="Send by" name="channel" options={[["email", "Email"], ["sms", "SMS"], ["whatsapp", "WhatsApp"]]} />
          <Field label="Email or phone number" name="to" required />
          {sent && <Notice text="Receipt sent (simulated)" />}
          <button className="secondary" disabled={action.busy}>Send receipt</button>
        </form>
        {action.error && <Problem text={action.error} />}
      </div>}
    </Dialog>
  );
}

function SaleList() {
  const [flagged, setFlagged] = useState(false);
  const [open, setOpen] = useState("");
  const sales = useData<any[]>(`/sales${flagged ? "?flagged=true" : ""}`);
  return (
    <>
      <section className="card stack">
        <label className="check">
          <input type="checkbox" checked={flagged} onChange={(e) => setFlagged(e.target.checked)} /> Needs review only
        </label>
        <DataTable caption="Sales" rows={sales.data} error={sales.error} columns={[
          { key: "number", header: "Receipt" },
          { key: "sold_at", header: "Sold", render: (s) => new Date(s.sold_at).toLocaleString() },
          { key: "cashier", header: "Cashier" },
          { key: "customer", header: "Customer" },
          { key: "total", header: "Total", render: (s) => `${s.currency} ${money(s.total, s.currency)}` },
          { key: "balance", header: "Owed", render: (s) => Number(s.balance) > 0 ? s.balance : "" },
          { key: "flags", header: "Review", render: (s) => <Flags sale={s} /> },
          { key: "actions", header: t("common.actions"), render: (s) => (
            <button type="button" className="secondary" aria-label={`View ${s.number}`} onClick={() => setOpen(String(s.id))}>View</button>
          ) },
        ]} />
      </section>
      {open && <Detail id={open} onClose={() => setOpen("")} onChange={sales.reload} />}
    </>
  );
}

function DocumentList() {
  const { can, tenant } = useSession();
  const documents = useData<any[]>("/documents");
  const action = useAction();
  return (
    <section className="card stack">
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Quotes and orders" rows={documents.data} error={documents.error} columns={[
        { key: "number", header: "Number" },
        { key: "customer", header: "Customer", render: (d) => d.customer?.name ?? "" },
        { key: "total", header: "Total", render: (d) => `${tenant.currency} ${money(d.total, tenant.currency)}` },
        { key: "valid_until", header: "Prices held until", render: (d) => new Date(d.valid_until).toLocaleDateString() },
        { key: "status", header: t("common.status") },
        { key: "actions", header: t("common.actions"), render: (d) => d.status === "open" && can("sales.edit") ? (
          <button type="button" className="secondary" aria-label={`Cancel ${d.number}`} onClick={() => action.run(async () => {
            await api(`/documents/${d.id}/cancel`, { method: "POST" });
            await documents.reload();
          })}>{t("common.cancel")}</button>
        ) : null },
      ]} />
    </section>
  );
}

function CancelledList() {
  const { tenant } = useSession();
  const rows = useData<any[]>("/cancellations");
  return (
    <section className="card">
      <DataTable caption="Cancelled baskets" rows={rows.data} error={rows.error} columns={[
        { key: "cancelled_at", header: "When", render: (c) => new Date(c.cancelled_at).toLocaleString() },
        { key: "cashier", header: "Cashier" },
        { key: "reason", header: "Reason" },
        { key: "lines", header: "Items", render: (c) => c.lines.map((l: any) => `${l.quantity} × ${l.name}`).join(", ") },
        { key: "total", header: "Total", render: (c) => `${tenant.currency} ${money(c.total, tenant.currency)}` },
      ]} />
    </section>
  );
}

function PaymentReport() {
  const report = useData("/payments/report");
  return (
    <section className="card">
      <DataTable caption="Payments by day and method" error={report.error}
        rows={report.data?.rows.map((r: any) => ({ ...r, id: `${r.day} ${r.method}` }))} columns={[
          { key: "day", header: "Day" },
          { key: "method", header: "Method" },
          { key: "count", header: "Payments" },
          { key: "amount", header: "Amount" },
          { key: "fee", header: "Fees" },
          { key: "refunded", header: "Refunded" },
        ]} />
    </section>
  );
}

const VIEWS = { "Completed sales": SaleList, "Quotes and orders": DocumentList, "Cancelled baskets": CancelledList,
  "Payments": PaymentReport };

export default function Sales() {
  const { can } = useSession();
  const [view, setView] = useState<keyof typeof VIEWS>("Completed sales");
  const View = VIEWS[view];
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.sales")}</h1>
        <Link href="/pos">Open the till</Link>
      </div>
      <div className="row" role="group" aria-label="Show">
        {(Object.keys(VIEWS) as (keyof typeof VIEWS)[]).filter((n) => n !== "Payments" || can("payments.view")).map((name) => (
          <button key={name} type="button" className={view === name ? undefined : "secondary"}
            aria-pressed={view === name} onClick={() => setView(name)}>{name}</button>
        ))}
      </div>
      <View />
    </>
  );
}
