"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Notice, Problem } from "@/components/ui/States";
import { componentsFor, localTime, priceFor, type Customer, type Product, type Staff, type TillData } from "@/lib/pos/catalog";
import { deviceApi, uuid7 } from "@/lib/pos/device";
import { releaseHolds } from "@/lib/pos/holds";
import { applyPromotions } from "@/lib/pos/promotions";
import { quotedPrice } from "@/lib/pos/quoted";
import { readScale } from "@/lib/pos/scale";
import { show } from "@/lib/pos/display";
import * as store from "@/lib/pos/store";
import type { Tender } from "@/lib/pos/tender";
import { amount, atLeast, calculate, difference, overLimit, sum, type Options, forBuyer } from "@/lib/pos/totals";
import { Approve, CancelBasket, Configure, Documents, RefundOrder } from "./dialogs";
import { Balances, TakeMoney } from "./Money";
import { has } from "./Devices";
import { Pay } from "./Pay";
import type { Device } from "./Enrol";
import { Receipt } from "./Receipt";
import { Returns } from "./Returns";
import { tr } from "@/lib/i18n";

/** `price` is set only when the cashier changed it. */
type Item = { key: string; product_id: string; quantity: string; discount: string; choices: string[]; price?: string; serials?: string; quoted?: string;
  checked?: boolean; reference?: string };
type Loaded = { id: string; number: string; valid_until: string; deposit: string; lines: any[] };
type Basket = {
  items: Item[]; discount: string; customerId?: string; name: string; phone: string; note: string; channel: string;
  fields: Record<string, string>; document?: Loaded; coupon?: string; seller?: string;
};
type Held = Basket & { key: string; at: string };

const EMPTY: Basket = { items: [], discount: "", name: "", phone: "", note: "", channel: "in_store", fields: {} };
const CHANNELS: [string, string][] = [["in_store", "In store"], ["phone", "Phone order"], ["delivery", "Delivery"]];

export function Sell({ data, device, cashier, stopped, online: connected, shiftId, onSold, sync, kiosk = false }: {
  data: TillData; device: Device; cashier: Staff; stopped: boolean; online: boolean;
  onSold: () => Promise<void>; sync: () => Promise<void>; shiftId?: string; kiosk?: boolean;
}) {
  const [basket, setBasket] = useState<Basket>(kiosk ? { ...EMPTY, channel: "self_checkout" } : EMPTY);
  const [held, setHeld] = useState<Held[]>([]);
  const [text, setText] = useState("");
  const [category, setCategory] = useState("");
  const [configure, setConfigure] = useState<Product>();
  const [dialog, setDialog] = useState<"pay" | "approve" | "cancel">();
  const [documents, setDocuments] = useState<any[]>();
  const [asking, setAsking] = useState(false); // approval wanted while the payment screen stays open
  const [approval, setApproval] = useState<{ by: string; of: string }>();
  const [editing, setEditing] = useState<string[]>([]);
  const [receipt, setReceipt] = useState<any>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);
  const [balances, setBalances] = useState<any[]>();
  const [returning, setReturning] = useState(false);
  const [refunding, setRefunding] = useState<any>();
  /** money being taken outside a sale */
  const [taking, setTaking] = useState<{ title: string; suggested?: string; send: (payment: any) => Promise<string> }>();
  const search = useRef<HTMLInputElement>(null);
  const products = useMemo(() => new Map(data.products.map((p) => [p.id, p])), [data]);
  const places = data.tenant.minor_units;
  const currency = data.tenant.currency;
  const customer: Customer | undefined = (data.customers ?? []).find((c) => c.id === basket.customerId);

  useEffect(() => {
    void store.get<Held[]>("held").then((h) => setHeld(h ?? []));
    search.current?.focus();
    void releaseHolds(device.token); // anything left from a sale that was never finished
  }, [device.token]);

  const listed = (product: Product, quantity: string, at = new Date(), item?: Item) => {
    const document = basket.document;
    const promised = document && at <= new Date(document.valid_until)
      ? item ? quotedPrice(document.lines, basket.items, item)
        : quotedPrice(document.lines, basket.items, { product_id: product.id, quantity })
      : undefined;
    return promised ?? priceFor(data, product, quantity, at, customer?.price_group);
  };

  /** Price, tax and totals as of now; the same call builds what is sold. */
  const price = (at: Date) => {
    const lines = basket.items.map((item) => {
      const product = products.get(item.product_id)!;
      const quantity = amount(item.quantity, 3) ?? "0";
      const changed = item.price === undefined ? null : amount(item.price, places);
      return {
        product_id: product.id, name: product.name, sku: product.sku, quantity,
        unit_price: changed ?? listed(product, quantity, at, item), override: changed !== null,
        discount: amount(item.discount || "0", places) ?? "0",
        components: forBuyer(componentsFor(data, product.tax_category_id, at), customer, data.tax_region ?? ""),
        choices: item.choices,
        ...(item.serials?.trim() ? { serials: item.serials.split(",").map((s) => s.trim()).filter(Boolean) } : {}),
      };
    });
    const options: Options = { ...data.tax_options, minor_units: places };
    const orderDiscount = amount(basket.discount || "0", places) ?? "0";
    // offers come on top of whatever the cashier gave by hand
    const codes = basket.coupon?.trim() ? [basket.coupon.trim()] : [];
    const offers = applyPromotions(
      lines.map((l) => ({ ...l, category_id: products.get(l.product_id)!.category_id })), data.promotions ?? [],
      { at: at.toISOString(), ...localTime(data, at), branch_id: data.branch.id, channel: basket.channel,
        customer_group: customer?.price_group ?? null, codes, minor_units: places, rounding: options.rounding });
    const sold = lines.map((l, n) => {
      const mine = offers.filter((o) => o.line === n).map((o) => o.amount);
      return mine.length ? { ...l, discount: sum([l.discount, ...mine], places) } : l;
    });
    return { lines: sold, byHand: lines, offers, codes, options, orderDiscount,
      totals: calculate(sold, options, orderDiscount) };
  };
  let priced: ReturnType<typeof price> | undefined;
  let problem = "";
  try {
    priced = price(new Date());
    if (priced.lines.some((l) => atLeast("0", l.quantity))) {
      problem = "Every line needs a quantity above zero, with at most 3 decimals.";
    } else if ([basket.discount, ...basket.items.flatMap((i) => [i.discount, i.price ?? ""])]
      .some((d) => d && amount(d, places) === null)) {
      problem = `Prices and discounts are numbers with at most ${places} decimals.`;
    }
  } catch (e: any) {
    problem = e.message;
  }

  // an approval covers exactly what the manager saw
  const seen = JSON.stringify([basket.items, basket.discount]);
  const needsApproval = !cashier.can_discount && !!priced && (priced.lines.some((l) => l.override) ||
    basket.items.some((i) => data.restrictions?.some((r) => r.product_id === i.product_id)) ||
    overLimit(priced.byHand, priced.orderDiscount, data.discount_limit_percent ?? 0));
  const approvedBy = approval?.of === seen ? approval.by : undefined;
  const deposit = basket.document?.deposit ?? "0";
  const methods = data.payment_methods ?? [{ key: "cash", name: "Cash", needs_reference: false }];
  // nobody is there to take cash or give credit at a self-checkout
  const usable = kiosk ? (connected ? methods.filter((m) => m.key !== "cash" && m.key !== "credit") : [])
    : connected ? methods : methods.filter((m) => m.key === "cash"); // offline takes cash only
  const staffOnly = kiosk ? basket.items.find((i) => products.get(i.product_id)!.tracking === "serial" ||
    data.restrictions?.some((r) => r.product_id === i.product_id)) : undefined;
  const ready = !!basket.items.length && !problem && !stopped && !staffOnly && (!kiosk || usable.length > 0) &&
    !basket.items.some((i) => {
      const rule = data.restrictions?.find((r) => r.product_id === i.product_id);
      return rule && (!i.checked || (rule.prescription_required && !i.reference?.trim()));
    });
  const pay = () => setDialog(needsApproval && !approvedBy ? "approve" : "pay");

  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if (e.key === "F2") { e.preventDefault(); search.current?.focus(); }
      if (e.key === "F9") { e.preventDefault(); if (ready) pay(); }
    };
    addEventListener("keydown", keys);
    return () => removeEventListener("keydown", keys);
  });

  // the customer's screen follows the basket
  const shown = has(data, "customer_display") && priced ? JSON.stringify({ business: data.tenant.name, currency,
    total: priced.totals.payable, lines: priced.lines.map((l, n) =>
      ({ text: `${l.quantity} × ${l.name}`, amount: priced!.totals.lines[n].gross })) }) : "";
  useEffect(() => {
    if (shown) show(JSON.parse(shown));
  }, [shown]);

  const add = (product: Product, choices: string[] = [], count = 1) => {
    setReceipt(undefined);
    setNotice("");
    if (product.components.some((c) => c.group) && !choices.length) return setConfigure(product);
    setBasket((b) => {
      const same = b.items.find((i) => i.product_id === product.id && i.choices.join() === choices.join() &&
        !i.discount && i.price === undefined);
      if (same) {
        const quantity = String(Math.round((Number(same.quantity || 0) + count) * 1000) / 1000);
        return { ...b, items: b.items.map((i) => (i === same ? { ...i, quantity } : i)) };
      }
      return { ...b, items: [...b.items, { key: uuid7(), product_id: product.id, quantity: String(count), discount: "", choices }] };
    });
    setText("");
    search.current?.focus();
  };

  const sellable = data.products.filter((p) => !p.has_variants);
  const wanted = text.trim().toLowerCase();
  const found = sellable.filter((p) => (!category || p.category_id === category) && (!wanted ||
    p.name.toLowerCase().includes(wanted) || p.sku?.toLowerCase().includes(wanted) || p.barcodes.includes(text.trim())));
  const quick = sellable.filter((p) => p.quick_key);
  const who = `${basket.name} ${basket.phone}`.trim().toLowerCase();
  const matches = !basket.customerId && who.length > 1 ? (data.customers ?? []).filter((c) =>
    (!basket.name || c.name.toLowerCase().includes(basket.name.trim().toLowerCase())) &&
    (!basket.phone || (c.phone ?? "").includes(basket.phone.trim()))).slice(0, 5) : [];

  const change = (key: string, patch: Partial<Item>) =>
    setBasket((b) => ({ ...b, items: b.items.map((i) => (i.key === key ? { ...i, ...patch } : i)) }));
  const reset = () => { setBasket(kiosk ? { ...EMPTY, channel: "self_checkout" } : EMPTY); setEditing([]); setApproval(undefined); setDialog(undefined); };
  const saveHeld = async (next: Held[]) => {
    setHeld(next);
    await store.put("held", next);
  };
  const buyer = () => (basket.name.trim() || basket.customerId
    ? { id: basket.customerId ?? uuid7(), name: basket.name.trim(), phone: basket.phone.trim() } : null);

  const rules = new Map((data.restrictions ?? []).map((r) => [r.product_id, r]));
  const restricted = basket.items.map((item, line) => ({ item, line, rule: rules.get(item.product_id) }))
    .filter((x) => x.rule);
  const unchecked = restricted.find((x) => !x.item.checked ||
    (x.rule!.prescription_required && !x.item.reference?.trim()));

  const saleBody = (count: number, at: Date, sold: ReturnType<typeof price>, payments: Tender["payments"],
    tendered: string) => ({
    id: uuid7(), number: [data.receipt_prefix, data.branch.code, data.register.code, data.device.number,
      String(count).padStart(5, "0")].filter(Boolean).join("-"),
    cashier_id: cashier.id, approved_by: approvedBy ?? null, sold_at: at.toISOString(), currency,
    lines: sold.lines, options: sold.options, order_discount: sold.orderDiscount,
    ...(basket.seller ? { salesperson_id: basket.seller } : {}),
    ...(restricted.length ? { checks: restricted.map(({ item, line }) => ({ line, reference: item.reference?.trim() ?? "",
      confirmed_by: cashier.can_discount ? cashier.id : approvedBy })) } : {}),
    ...(sold.offers.length ? { promotions: sold.offers, coupon_codes: sold.codes } : {}),
    totals: { net: sold.totals.net, taxes: sold.totals.taxes, total: sold.totals.total, payable: sold.totals.payable },
    tendered, payments, ...(shiftId ? { shift_id: shiftId } : {}), note: basket.note, channel: basket.channel,
    customer: buyer(), fields: Object.fromEntries(Object.entries(basket.fields).filter(([, v]) => v.trim())),
    document_id: basket.document?.lines.some((l) => sold.lines.some((s) => s.product_id === l.product_id))
      ? basket.document.id : null,
  });

  const complete = async (tender: Tender, balance: string) => {
    if (kiosk && !atLeast("0", balance)) throw new Error("Please pay the whole amount, or ask a member of staff.");
    // leaving money owed needs someone who may approve it
    if (!atLeast("0", balance) && !cashier.can_discount && !approvedBy) return setAsking(true);
    const owing = Number(customer?.owed ?? 0) + Number(balance);
    if (!atLeast("0", balance) && customer?.credit_limit != null && owing > Number(customer.credit_limit)) {
      throw new Error(`${customer.name} may owe at most ${currency} ${customer.credit_limit}.`);
    }
    const at = new Date();
    const sold = price(at);
    const fields = Object.fromEntries(Object.entries(basket.fields).filter(([, v]) => v.trim()));
    const sale = await store.saveSale((count) => {
      const body = saleBody(count, at, sold, tender.payments, tender.tendered);
      return { id: body.id, body };
    });
    await store.holds.drop(tender.payments.map((p) => p.authorisation_id));
    const cash = sum(tender.payments.filter((p) => p.method === "cash").map((p) => p.amount), places);
    await onSold(); // counts the queue first, so the receipt never appears beside a stale "all sent"
    setReceipt({ ...sale.body, change: difference(tender.tendered, cash, places), lineTotals: sold.totals.lines,
      deposit, balance, methods });
    reset();
  };

  const cancel = async (reason: string) => {
    const id = uuid7();
    await store.enqueue({ id, kind: "cancel", body: {
      id, cashier_id: cashier.id, cancelled_at: new Date().toISOString(), reason,
      total: priced?.totals.payable ?? "0",
      lines: basket.items.map((i) => ({ name: products.get(i.product_id)!.name,
        quantity: amount(i.quantity, 3) && !atLeast("0", i.quantity) ? i.quantity : "1" })),
    } });
    reset();
    await onSold();
  };

  /** Quotes and orders live on the server, so these need a connection. */
  const online = async (work: () => Promise<void>) => {
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e: any) {
      setError(e.status ? e.message : "Quotes and orders need a connection to the server.");
    } finally {
      setSaving(false);
    }
  };
  const saveDocument = (kind: "quote" | "order") => online(async () => {
    setSaving(true); // one press, one quote
    const saved = await deviceApi(device.token, "/pos/documents", {
      kind, cashier_id: cashier.id, approved_by: approvedBy ?? null, customer: buyer(), note: basket.note,
      total: priced!.totals.payable,
      lines: priced!.lines.map((l) => ({ product_id: l.product_id, name: l.name, quantity: l.quantity,
        unit_price: l.unit_price, choices: l.choices })),
    });
    reset();
    setNotice(`Saved ${saved.number}`);
    await sync();
  });
  const load = (d: any) => {
    setDocuments(undefined);
    setBasket({
      ...EMPTY, customerId: d.customer?.id, name: d.customer?.name ?? "", phone: d.customer?.phone ?? "", note: d.note,
      document: { id: d.id, number: d.number, valid_until: d.valid_until, deposit: d.deposit, lines: d.lines },
      items: d.lines.filter((l: any) => products.has(l.product_id)).map((l: any) => ({
        key: uuid7(), product_id: l.product_id, quantity: l.quantity, discount: "", choices: l.choices ?? [],
        quoted: l.unit_price })),
    });
  };

  if (receipt) {
    return <Receipt data={data} device={device} sale={receipt} cashier={cashier.name} staffId={cashier.id} sync={sync}
      onNew={() => setReceipt(undefined)} />;
  }

  const tile = (p: Product) => (
    <button key={p.id} type="button" className="secondary tile" onClick={() => add(p)}>
      <span>{p.name}</span>
      <strong>{Number(listed(p, "1")).toFixed(places)}</strong>
    </button>
  );

  return (
    <div className="sell">
      <section className="stack" aria-label="Products">
        <form onSubmit={(e) => {
          e.preventDefault();
          const code = text.trim();
          const exact = sellable.find((p) => p.barcodes.includes(code) || p.sku?.toLowerCase() === code.toLowerCase());
          const weighed = !exact && data.scale
            ? readScale(code, data.scale, sellable, (p) => listed(p, "1"), places) : undefined;
          if (weighed) add(weighed.product, [], Number(weighed.quantity));
          else if (exact ?? (found.length === 1 && wanted)) add(exact ?? found[0]);
          else if (wanted && !found.length) setError(`Nothing matches “${code}”`);
        }}>
          <div className="field">
            <label htmlFor="till-search">{tr("Scan or search (F2)")}</label>
            <input id="till-search" ref={search} value={text} autoComplete="off"
              onChange={(e) => { setText(e.target.value); setError(""); }} />
          </div>
        </form>
        {error && <Problem text={error} />}
        {notice && <Notice text={notice} />}
        {!wanted && !category && quick.length > 0 && <div className="tiles" role="group" aria-label={tr("Quick keys")}>
          {quick.map(tile)}
        </div>}
        {data.categories.length > 0 && (
          <div className="row" role="group" aria-label={tr("Categories")}>
            {[{ id: "", name: "All" }, ...data.categories].map((c) => (
              <button key={c.id} type="button" className={category === c.id ? undefined : "secondary"}
                aria-pressed={category === c.id} onClick={() => setCategory(c.id)}>{c.name}</button>
            ))}
          </div>
        )}
        {found.length ? (
          <div className="tiles" role="group" aria-label={tr("All products")}>{found.slice(0, 60).map(tile)}</div>
        ) : <Empty text="No products" />}
      </section>

      <section className="card stack" aria-label={tr("Basket")}>
        <div className="row spread">
          <h2>Basket{basket.document && ` · ${basket.document.number}`}</h2>
          {!kiosk && <span className="row">
            <button type="button" className="secondary" disabled={basket.items.length > 0} onClick={() => online(async () =>
              setDocuments(await deviceApi(device.token, "/pos/documents")))}>{tr("Quotes and orders")}</button>
            <button type="button" className="secondary" disabled={basket.items.length > 0} onClick={() => online(async () =>
              setBalances(await deviceApi(device.token, "/pos/balances")))}>{tr("Unpaid sales")}</button>
            <button type="button" className="secondary" onClick={() => setReturning(true)}>{tr("Returns")}</button>
            {methods.some((m) => m.key === "gift_card") && <button type="button" className="secondary"
              onClick={() => setTaking({ title: "Sell a gift card", send: async (payment) => {
                const card = await deviceApi(device.token, "/pos/gift-cards", { ...payment, cashier_id: cashier.id });
                return `Gift card ${card.code} holds ${currency} ${card.balance}`;
              } })}>{tr("Sell gift card")}</button>}
            {customer && data.loyalty && Number(customer.points) > 0 && <button type="button" className="secondary"
              onClick={() => online(async () => {
                const left = await deviceApi(device.token, `/pos/customers/${customer.id}/redeem`,
                  { id: uuid7(), points: Number(customer.points), cashier_id: cashier.id });
                setNotice(`${customer.name} now has ${currency} ${left.credit} credit`);
                await sync();
              })}>Turn points into credit</button>}
            {customer && methods.some((m) => m.key === "credit") && <button type="button" className="secondary"
              onClick={() => setTaking({ title: `Top up ${customer.name}`, send: async (payment) => {
                const credit = await deviceApi(device.token, `/pos/customers/${customer.id}/topup`,
                  { ...payment, cashier_id: cashier.id });
                return `${customer.name} now has ${currency} ${credit.balance} credit`;
              } })}>{tr("Top up credit")}</button>}
          </span>}
        </div>
        {!basket.items.length && <Empty text="Scan or tap a product to start" />}
        {basket.items.map((item, index) => {
          const name = products.get(item.product_id)!.name;
          return (
            <div key={item.key} className="line">
              <div className="row spread">
                <strong>{name}</strong>
                <span>{priced?.totals.lines[index].gross}</span>
              </div>
              <div className="row end">
                <Field label={tr("Quantity")} aria-label={`Quantity of ${name}`} inputMode="decimal" value={item.quantity}
                  onChange={(e) => change(item.key, { quantity: e.target.value })} />
                {editing.includes(item.key) && <Field label={tr("Price")} aria-label={`Price of ${name}`} inputMode="decimal"
                  value={item.price ?? ""} placeholder={priced?.lines[index].unit_price}
                  onChange={(e) => change(item.key, { price: e.target.value || undefined })} />}
                {!kiosk && products.get(item.product_id)!.tracking === "serial" && <Field label="Serial numbers"
                  aria-label={`Serial numbers of ${name}`} value={item.serials ?? ""}
                  onChange={(e) => change(item.key, { serials: e.target.value })} />}
                {data.scale && <button type="button" className="secondary" aria-label={`Read the scale for ${name}`}
                  onClick={() => change(item.key, { quantity: (0.1 + Math.random() * 1.9).toFixed(3) })}>
                  Scale (simulated)</button>}
                {!kiosk && <Field label={tr("Discount")} aria-label={`Discount on ${name}`} inputMode="decimal"
                  value={item.discount} onChange={(e) => change(item.key, { discount: e.target.value })} />}
                {!kiosk && !editing.includes(item.key) && <button type="button" className="secondary"
                  aria-label={`Change price of ${name}`} onClick={() => setEditing([...editing, item.key])}>{tr("Price")}</button>}
                <button type="button" className="secondary" aria-label={`Remove ${name}`}
                  onClick={() => {
                    const items = basket.items.filter((i) => i.key !== item.key);
                    // an emptied basket starts again, dropping any quote and customer
                    if (items.length) setBasket({ ...basket, items });
                    else reset();
                  }}>{tr("Remove")}</button>
              </div>
              {!kiosk && rules.has(item.product_id) && <div className="row end">
                <label className="row"><input type="checkbox" checked={!!item.checked}
                  onChange={(e) => change(item.key, { checked: e.target.checked })} />
                  {rules.get(item.product_id)!.min_age
                    ? `Customer is ${rules.get(item.product_id)!.min_age} or older` : "Restricted item checked"}
                </label>
                {rules.get(item.product_id)!.prescription_required && <Field label="Prescription reference"
                  aria-label={`Prescription reference for ${name}`} maxLength={100} value={item.reference ?? ""}
                  onChange={(e) => change(item.key, { reference: e.target.value })} />}
              </div>}
            </div>
          );
        })}
        {basket.items.length > 0 && <>
          {!kiosk && <Field label="Discount on the whole sale" inputMode="decimal" value={basket.discount}
            onChange={(e) => setBasket({ ...basket, discount: e.target.value })} />}
          {data.promotions?.some((p) => p.code) && <Field label="Coupon code" maxLength={40} value={basket.coupon ?? ""}
            onChange={(e) => setBasket({ ...basket, coupon: e.target.value })} />}
          {!kiosk && data.sale_fields?.map((field) => (
            <Field key={field} label={field} maxLength={200} value={basket.fields[field] ?? ""}
              onChange={(e) => setBasket({ ...basket, fields: { ...basket.fields, [field]: e.target.value } })} />
          ))}
          {!kiosk && <details>
            <summary>Customer and notes{customer && `: ${customer.name}`}</summary>
            <div className="stack">
              <Field label={tr("Customer name")} maxLength={200} value={basket.name}
                onChange={(e) => setBasket({ ...basket, customerId: undefined, name: e.target.value })} />
              <Field label={tr("Customer phone")} maxLength={50} value={basket.phone}
                onChange={(e) => setBasket({ ...basket, customerId: undefined, phone: e.target.value })} />
              {matches.map((c) => (
                <button key={c.id} type="button" className="secondary" onClick={() =>
                  setBasket({ ...basket, customerId: c.id, name: c.name, phone: c.phone ?? "" })}>
                  Use {c.name} {c.phone}
                </button>
              ))}
              {customer?.tax_exempt && <p>This customer is tax exempt.</p>}
              {customer?.reverse_charge && <p>Reverse charge: the customer accounts for the tax.</p>}
              {customer && Number(customer.owed ?? 0) > 0 && <p>Already owes {currency} {customer.owed}</p>}
              {customer && data.loyalty && <p>{customer.points} loyalty points</p>}
              <Select label="Sold by" value={basket.seller ?? ""}
                options={[["", cashier.name], ...data.staff.filter((s) => s.id !== cashier.id)
                  .map((s): [string, string] => [s.id, s.name])]}
                onChange={(e) => setBasket({ ...basket, seller: e.target.value || undefined })} />
              <Select label="Order type" options={CHANNELS} value={basket.channel}
                onChange={(e) => setBasket({ ...basket, channel: e.target.value })} />
              <Field label={tr("Note")} maxLength={500} value={basket.note}
                onChange={(e) => setBasket({ ...basket, note: e.target.value })} />
            </div>
          </details>}
          {problem && <Problem text={problem} />}
          {staffOnly && <p role="status">Please ask a member of staff about {products.get(staffOnly.product_id)!.name}</p>}
          {kiosk && !usable.length && <p role="status">Card payment is not available. Please ask a member of staff.</p>}
          {!kiosk && unchecked && <p role="status">Complete the check on {products.get(unchecked.item.product_id)!.name} before paying</p>}
          {priced && (
            <dl className="totals">
              {priced.offers.map((o, n) => <div key={n}><dt>{o.name}: {priced!.lines[o.line].name}</dt>
                <dd>-{o.amount}</dd></div>)}
              <dt>{tr("Before tax")}</dt><dd>{priced.totals.net}</dd>
              {Object.entries(priced.totals.taxes).map(([tax, value]) => <div key={tax}><dt>{tax}</dt><dd>{value}</dd></div>)}
              {Number(priced.totals.rounding) !== 0 && <div><dt>{tr("Rounding")}</dt><dd>{priced.totals.rounding}</dd></div>}
              <div className="grand"><dt>{tr("To pay")}</dt><dd>{currency} {priced.totals.payable}</dd></div>
            </dl>
          )}
          {needsApproval && <p role="status">{approvedBy ? "Approved by a manager" : "A manager must approve this"}</p>}
          <div className="row">
            <button type="button" disabled={!ready} onClick={pay}>{tr("Pay (F9)")}</button>
            {kiosk ? <button type="button" className="secondary" onClick={() => cancel("Customer started again")}>Start again</button> : <>
            <button type="button" className="secondary" onClick={async () => {
              await saveHeld([...held, { ...basket, key: uuid7(), at: new Date().toISOString() }]);
              reset();
            }}>{tr("Hold")}</button>
            <button type="button" className="secondary" disabled={!ready || saving} onClick={() => saveDocument("quote")}>{tr("Save as quote")}</button>
            {data.orders_enabled && <button type="button" className="secondary" disabled={!ready || saving}
              onClick={() => saveDocument("order")}>{tr("Save as order")}</button>}
            <button type="button" className="secondary" onClick={() => setDialog("cancel")}>{tr("Cancel basket")}</button>
            </>}
          </div>
        </>}
        {!kiosk && held.map((h) => (
          <div key={h.key} className="row spread">
            <span>Held at {new Date(h.at).toLocaleTimeString()} · {h.items.length} item(s) {h.name}</span>
            <button type="button" className="secondary" disabled={basket.items.length > 0} onClick={async () => {
              const { key, at, ...rest } = h;
              // drop anything no longer sold
              setBasket({ ...EMPTY, ...rest, items: rest.items.filter((i) => products.has(i.product_id)) });
              setEditing(rest.items.filter((i) => i.price !== undefined).map((i) => i.key));
              await saveHeld(held.filter((x) => x.key !== key));
            }}>{tr("Resume")}</button>
          </div>
        ))}
      </section>

      {dialog === "pay" && priced && <Pay token={device.token} cashierId={cashier.id} customerId={basket.customerId} named={!!buyer()}
        owed={difference(priced.totals.payable, deposit, places)} deposit={deposit} currency={currency} places={places}
        methods={usable} onClose={() => setDialog(undefined)} onPay={complete} />}
      {(dialog === "approve" || asking) && <Approve approvers={data.staff.filter((s) => s.can_discount)}
        onClose={() => { if (asking) setAsking(false); else setDialog(undefined); }}
        onApproved={(by) => { setApproval({ by, of: seen }); setAsking(false); setDialog("pay"); }} />}
      {dialog === "cancel" && <CancelBasket onClose={() => setDialog(undefined)} onConfirm={cancel} />}
      {documents && <Documents rows={documents} currency={currency} onClose={() => setDocuments(undefined)} onLoad={load}
        onRefund={(d) => { setDocuments(undefined); setRefunding(d); }}
        onDeposit={(d) => { setDocuments(undefined); setTaking({ title: `Deposit on ${d.number}`, send: async (payment) => {
          const saved = await deviceApi(device.token, `/pos/documents/${d.id}/deposit`, { ...payment, cashier_id: cashier.id });
          return `${d.number} now has ${currency} ${saved.deposit} deposit`;
        } }); }} />}
      {balances && <Balances rows={balances} currency={currency} onClose={() => setBalances(undefined)}
        onPick={(sale) => { setBalances(undefined); setTaking({ title: `Payment for ${sale.number}`, suggested: sale.balance,
          send: async (payment) => {
            const left = await deviceApi(device.token, `/pos/sales/${sale.id}/payments`, { ...payment, cashier_id: cashier.id });
            return `${sale.number} now owes ${currency} ${left.balance}`;
          } }); }} />}
      {refunding && <RefundOrder order={refunding} data={data} device={device} cashierId={cashier.id}
        onClose={() => setRefunding(undefined)}
        onDone={(number) => { setRefunding(undefined); setNotice(`${number} cancelled and its deposit refunded`); }} />}
      {returning && <Returns data={data} device={device} cashier={cashier} methods={methods}
        exchange={ready && priced && !basket.document ? {
          total: priced.totals.payable,
          build: async (payments, cash) => {
            const at = new Date();
            return saleBody(await store.nextCount(), at, price(at), payments, cash);
          },
          done: () => { reset(); void onSold(); },
        } : undefined}
        onClose={() => setReturning(false)} />}
      {taking && <TakeMoney title={taking.title} suggested={taking.suggested} methods={methods} places={places}
        onClose={() => setTaking(undefined)} onTake={taking.send} />}
      {configure && <Configure product={configure} products={products} onClose={() => setConfigure(undefined)}
        onAdd={(choices) => { setConfigure(undefined); add(configure, choices); }} />}
    </div>
  );
}
