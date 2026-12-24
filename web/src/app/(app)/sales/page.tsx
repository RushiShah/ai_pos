"use client";
import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Badge, Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { money } from "@/lib/money";
import { useAction, useData } from "@/lib/use";

const FLAGS: Record<string, string> = {
  price_differs: "Price differs", tax_differs: "Tax differs", totals_differ: "Totals differ",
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
  const s = sale.data;
  return (
    <Dialog title={s ? `Receipt ${s.number}` : "Sale"} onClose={onClose} drawer>
      {sale.error && <Problem text={sale.error} />}
      {!s ? <Loading /> : <div className="stack">
        <p>{new Date(s.sold_at).toLocaleString()} · {s.cashier}{s.customer && ` · ${s.customer.name} ${s.customer.phone}`}</p>
        <Flags sale={s} />
        {s.conflicts > 0 && <Problem text="A different sale arrived with the same ID and was kept for review." />}
        <ul>{s.lines.map((l: any, i: number) => <li key={i}>{l.quantity} × {l.name} at {l.unit_price}</li>)}</ul>
        <p><strong>Total {s.currency} {s.totals.payable}</strong> · Cash {s.tendered}{s.note && ` · ${s.note}`}</p>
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

export default function Sales() {
  const [flagged, setFlagged] = useState(false);
  const [open, setOpen] = useState("");
  const sales = useData<any[]>(`/sales${flagged ? "?flagged=true" : ""}`);
  return (
    <>
      <div className="row spread">
        <h1>{t("nav.sales")}</h1>
        <Link href="/pos">Open the till</Link>
      </div>
      <section className="card stack">
        <label className="check">
          <input type="checkbox" checked={flagged} onChange={(e) => setFlagged(e.target.checked)} /> Needs review only
        </label>
        <DataTable caption="Sales" rows={sales.data} error={sales.error} columns={[
          { key: "number", header: "Receipt" },
          { key: "sold_at", header: "Sold", render: (s) => new Date(s.sold_at).toLocaleString() },
          { key: "cashier", header: "Cashier" },
          { key: "total", header: "Total", render: (s) => `${s.currency} ${money(s.total, s.currency)}` },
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
