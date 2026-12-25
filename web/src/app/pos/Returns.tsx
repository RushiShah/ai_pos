"use client";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import type { Method, Staff, TillData } from "@/lib/pos/catalog";
import { deviceApi, uuid7 } from "@/lib/pos/device";
import { splitExchange, type Refund } from "@/lib/pos/returns";
import { amount, atLeast } from "@/lib/pos/totals";
import { ApprovalFields, type Allow } from "./Approval";
import type { Device } from "./Enrol";

const GOES: [string, string][] = [
  ["stock", "Back to stock"], ["quarantine", "Quarantine"], ["damaged", "Damaged"], ["none", "No stock change"],
];
const WAYS: [string, string][] = [["cash", "Cash"], ["credit", "Customer credit"], ["gift_card", "Gift card"]];

/** The new goods of an exchange, built from the basket on screen. */
export type Exchange = { total: string; build: (payments: any[], cash: string) => Promise<any>; done: () => void };

export function Returns({ data, device, cashier, methods, exchange, onClose }: {
  data: TillData; device: Device; cashier: Staff; methods: Method[]; exchange?: Exchange; onClose: () => void;
}) {
  const currency = data.tenant.currency;
  const places = data.tenant.minor_units;
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<any[]>();
  const [sale, setSale] = useState<any>();
  const [wanted, setWanted] = useState<Record<number, { quantity: string; disposition: string }>>({});
  const [quote, setQuote] = useState<any>();
  const [refunds, setRefunds] = useState<Refund[]>([]);
  const [useForBasket, setUseForBasket] = useState(false);
  const [payBy, setPayBy] = useState("cash");
  const [reason, setReason] = useState("");
  const [allow, setAllow] = useState<Allow>({ approved_by: "", pin: "" });
  const [needed, setNeeded] = useState(false);
  const [done, setDone] = useState<any>();
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const approvers = data.staff.filter((s) => s.can_refund);
  const outside = methods.filter((m) => !["terminal", "gift_card", "credit"].includes(m.key));

  const run = async (work: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e: any) {
      if (e.code === "approval_needed") setNeeded(true);
      setError(e.status ? e.message : "Returns need a connection to the server. Try again.");
    }
    setBusy(false);
  };
  const lines = () => Object.entries(wanted)
    .filter(([, w]) => amount(w.quantity, 3) && !atLeast("0", w.quantity))
    .map(([line, w]) => ({ line: Number(line), quantity: amount(w.quantity, 3)!, disposition: w.disposition }));
  const open = (ref: string) => run(async () => {
    setSale(await deviceApi(device.token, `/pos/returns/sale/${encodeURIComponent(ref)}`));
    setWanted({});
    setQuote(undefined);
  });
  const price = () => run(async () => {
    const next = await deviceApi(device.token, "/pos/returns/quote",
      { sale_id: sale.id, cashier_id: cashier.id, lines: lines() });
    setQuote(next);
    setRefunds(next.suggested);
    setNeeded(next.approval_needed);
    setUseForBasket(false);
    setId(uuid7()); // the same id if this return has to be sent again
  });
  const exchanging = useForBasket && exchange && quote ? splitExchange(quote.money, exchange.total, quote.suggested, places) : null;
  const paying = exchanging ? exchanging.refunds : refunds;

  const submit = () => run(async () => {
    let replacement;
    if (exchanging) {
      const used = exchanging.refunds.find((r) => r.method === "exchange");
      const payments = used ? [{ id: uuid7(), method: "exchange", amount: used.amount, reference: "" }] : [];
      if (!atLeast("0", exchanging.toPay)) {
        payments.push({ id: uuid7(), method: payBy, amount: exchanging.toPay, reference: "" });
      }
      replacement = await exchange!.build(payments, payBy === "cash" ? exchanging.toPay : "0");
    }
    const result = await deviceApi(device.token, "/pos/returns", {
      id, sale_id: sale.id, cashier_id: cashier.id, reason: reason.trim(), lines: lines(),
      refunds: paying.filter((r) => !atLeast("0", r.amount)),
      ...(replacement ? { sale: replacement } : {}), ...(needed && allow.approved_by ? allow : {}),
    });
    setDone(result);
    if (replacement) exchange!.done();
  });

  const options = (current: string): [string, string][] => {
    const all = new Map<string, string>([...WAYS, ...outside.map((m) => [m.key, m.name] as [string, string]),
      ...(sale?.paid ?? []).map((p: any) => [p.method, methods.find((m) => m.key === p.method)?.name ?? p.method])]);
    if (!sale?.has_customer) all.delete("credit");
    if (!all.has(current)) all.set(current, current);
    return [...all];
  };

  return (
    <Dialog title="Returns" onClose={onClose} drawer>
      {done ? <div className="stack">
        <p role="status" className="notice">Return {done.number} recorded</p>
        <pre className="receipt">{done.text}</pre>
        {done.sale && <p>Exchange sale {done.sale.number}</p>}
        <button type="button" onClick={() => print()}>Print credit note</button>
      </div> : <div className="stack">
        <form className="row end" onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            setSale(undefined);
            setFound(await deviceApi(device.token, `/pos/returns/search?q=${encodeURIComponent(query.trim())}`));
          });
        }}>
          <Field label="Receipt number, customer or phone" value={query} autoFocus
            onChange={(e) => setQuery(e.target.value)} />
          <button disabled={query.trim().length < 3}>Find</button>
        </form>
        {!sale && found && (!found.length ? <Empty text="No sale found" /> : found.map((s) => (
          <div key={s.id} className="row spread line">
            <span><strong>{s.number}</strong> {s.customer}<br />
              {new Date(s.sold_at).toLocaleDateString()} · {s.currency} {s.total}</span>
            <button type="button" aria-label={`Open ${s.number}`} onClick={() => void open(s.id)}>Open</button>
          </div>
        )))}
        {sale && <>
          <h3>{sale.number}</h3>
          {sale.window_closed && <p>The return window has passed.</p>}
          {Number(sale.owed) > 0 && <p>Still owed on this sale: {currency} {sale.owed}</p>}
          {sale.lines.map((l: any) => (
            <div key={l.line} className="line">
              <p><strong>{l.name}</strong> · sold {l.quantity}, can return {l.returnable}
                {l.not_returnable && " (not returnable)"}</p>
              {Number(l.returnable) > 0 && <div className="row end">
                <Field label="Return quantity" aria-label={`Return quantity of ${l.name}`} inputMode="decimal"
                  value={wanted[l.line]?.quantity ?? ""} onChange={(e) => {
                    setQuote(undefined);
                    setWanted({ ...wanted, [l.line]: { disposition: wanted[l.line]?.disposition ?? "stock", quantity: e.target.value } });
                  }} />
                <Select label="Goods go to" options={GOES} value={wanted[l.line]?.disposition ?? "stock"}
                  onChange={(e) => setWanted({ ...wanted,
                    [l.line]: { quantity: wanted[l.line]?.quantity ?? "", disposition: e.target.value } })} />
              </div>}
            </div>
          ))}
          {!quote && <button type="button" disabled={!lines().length || busy} onClick={() => void price()}>
            Work out refund</button>}
        </>}
        {quote && <form className="stack" onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}>
          <p aria-live="polite">Returned value {currency} {quote.value}
            {Number(quote.offset) > 0 && `, of which ${quote.offset} cancels what is owed`}.
            To give back: {currency} {quote.money}</p>
          {exchange && Number(quote.money) > 0 && <label className="check">
            <input type="checkbox" checked={useForBasket} onChange={(e) => setUseForBasket(e.target.checked)} />
            Use towards the basket ({currency} {exchange.total})
          </label>}
          {exchanging && Number(exchanging.toPay) > 0 && <>
            <p>Customer pays: {currency} {exchanging.toPay}</p>
            <Select label="Difference paid by" options={outside.map((m) => [m.key, m.name])} value={payBy}
              onChange={(e) => setPayBy(e.target.value)} />
          </>}
          {exchanging ? <ul aria-label="Refund">{paying.map((r, i) => <li key={i}>{r.method} {r.amount}</li>)}</ul>
            : refunds.map((r, i) => <div key={i} className="row end">
              <Select label="Refund by" options={options(r.method)} value={r.method}
                onChange={(e) => setRefunds(refunds.map((x, j) => (j === i ? { ...x, method: e.target.value } : x)))} />
              <span>{currency} {r.amount}</span>
            </div>)}
          <Field label="Why is it coming back?" value={reason} maxLength={300} required
            onChange={(e) => setReason(e.target.value)} />
          {needed && <ApprovalFields approvers={approvers} value={allow} onChange={setAllow} />}
          <button disabled={busy || !reason.trim()}>Complete return</button>
        </form>}
        {error && <Problem text={error} />}
      </div>}
    </Dialog>
  );
}
