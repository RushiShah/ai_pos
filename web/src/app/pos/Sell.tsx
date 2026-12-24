"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import { componentsFor, priceFor, type Product, type Staff, type TillData } from "@/lib/pos/catalog";
import { uuid7 } from "@/lib/pos/device";
import * as store from "@/lib/pos/store";
import { amount, atLeast, calculate, difference, type Options } from "@/lib/pos/totals";
import type { Device } from "./Enrol";
import { Receipt } from "./Receipt";

type Item = { key: string; product_id: string; quantity: string; discount: string; choices: string[] };
type Basket = { items: Item[]; discount: string; name: string; phone: string; note: string; channel: string };
type Held = Basket & { key: string; at: string };

const EMPTY: Basket = { items: [], discount: "", name: "", phone: "", note: "", channel: "in_store" };
const CHANNELS: [string, string][] = [["in_store", "In store"], ["phone", "Phone order"], ["delivery", "Delivery"]];

export function Sell({ data, device, cashier, stopped, onSold, sync }: {
  data: TillData; device: Device; cashier: Staff; stopped: boolean;
  onSold: () => Promise<void>; sync: () => Promise<void>;
}) {
  const [basket, setBasket] = useState<Basket>(EMPTY);
  const [held, setHeld] = useState<Held[]>([]);
  const [text, setText] = useState("");
  const [category, setCategory] = useState("");
  const [configure, setConfigure] = useState<Product>();
  const [paying, setPaying] = useState(false);
  const [receipt, setReceipt] = useState<any>();
  const [error, setError] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const products = useMemo(() => new Map(data.products.map((p) => [p.id, p])), [data]);
  const places = data.tenant.minor_units;
  const currency = data.tenant.currency;

  useEffect(() => {
    void store.get<Held[]>("held").then((h) => setHeld(h ?? []));
    search.current?.focus();
  }, []);
  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if (e.key === "F2") { e.preventDefault(); search.current?.focus(); }
      if (e.key === "F9") { e.preventDefault(); if (basket.items.length && !stopped) setPaying(true); }
    };
    addEventListener("keydown", keys);
    return () => removeEventListener("keydown", keys);
  }, [basket.items.length, stopped]);

  /** Price, tax and totals as of now; the same call builds what is sold. */
  const price = (at: Date) => {
    const lines = basket.items.map((item) => {
      const product = products.get(item.product_id)!;
      const quantity = amount(item.quantity, 3) ?? "0";
      return {
        product_id: product.id, name: product.name, sku: product.sku, quantity,
        unit_price: priceFor(data, product, quantity, at), discount: amount(item.discount || "0", places) ?? "0",
        components: componentsFor(data, product.tax_category_id, at), choices: item.choices,
      };
    });
    const options: Options = { ...data.tax_options, minor_units: places };
    const orderDiscount = amount(basket.discount || "0", places) ?? "0";
    return { lines, options, orderDiscount, totals: calculate(lines, options, orderDiscount) };
  };
  let priced: ReturnType<typeof price> | undefined;
  let problem = "";
  try {
    priced = price(new Date());
    if (priced.lines.some((l) => atLeast("0", l.quantity))) {
      problem = "Every line needs a quantity above zero, with at most 3 decimals.";
    } else if ([basket.discount, ...basket.items.map((i) => i.discount)].some((d) => d && amount(d, places) === null)) {
      problem = `A discount is a number with at most ${places} decimals.`;
    }
  } catch (e: any) {
    problem = e.message;
  }

  const add = (product: Product, choices: string[] = []) => {
    setReceipt(undefined);
    if (product.components.some((c) => c.group) && !choices.length) return setConfigure(product);
    setBasket((b) => {
      const same = b.items.find((i) => i.product_id === product.id && i.choices.join() === choices.join() && !i.discount);
      if (same) {
        const quantity = String(Math.round((Number(same.quantity || 0) + 1) * 1000) / 1000);
        return { ...b, items: b.items.map((i) => (i === same ? { ...i, quantity } : i)) };
      }
      return { ...b, items: [...b.items, { key: uuid7(), product_id: product.id, quantity: "1", discount: "", choices }] };
    });
    setText("");
    search.current?.focus();
  };

  const sellable = data.products.filter((p) => !p.has_variants);
  const wanted = text.trim().toLowerCase();
  const found = sellable.filter((p) => (!category || p.category_id === category) && (!wanted ||
    p.name.toLowerCase().includes(wanted) || p.sku?.toLowerCase().includes(wanted) || p.barcodes.includes(text.trim())));

  const change = (key: string, patch: Partial<Item>) =>
    setBasket((b) => ({ ...b, items: b.items.map((i) => (i.key === key ? { ...i, ...patch } : i)) }));
  const saveHeld = async (next: Held[]) => {
    setHeld(next);
    await store.put("held", next);
  };

  const complete = async (tendered: string) => {
    const at = new Date();
    const sold = price(at);
    const sale = await store.saveSale((count) => {
      const id = uuid7();
      return {
        id,
        body: {
          id, number: `${data.branch.code}-${data.register.code}-${data.device.number}-${String(count).padStart(5, "0")}`,
          cashier_id: cashier.id, sold_at: at.toISOString(), currency, lines: sold.lines, options: sold.options,
          order_discount: sold.orderDiscount,
          totals: { net: sold.totals.net, taxes: sold.totals.taxes, total: sold.totals.total, payable: sold.totals.payable },
          tendered, note: basket.note, channel: basket.channel,
          customer: basket.name || basket.phone ? { name: basket.name, phone: basket.phone } : null,
        },
      };
    });
    setReceipt({ ...sale.body, change: difference(tendered, sold.totals.payable, places), lineTotals: sold.totals.lines });
    setPaying(false);
    setBasket(EMPTY);
    await onSold();
  };

  if (receipt) {
    return <Receipt data={data} device={device} sale={receipt} cashier={cashier.name} sync={sync}
      onNew={() => setReceipt(undefined)} />;
  }

  return (
    <div className="sell">
      <section className="stack" aria-label="Products">
        <form onSubmit={(e) => {
          e.preventDefault();
          const code = text.trim();
          const exact = sellable.find((p) => p.barcodes.includes(code) || p.sku?.toLowerCase() === code.toLowerCase());
          if (exact ?? (found.length === 1 && wanted)) add(exact ?? found[0]);
          else if (wanted && !found.length) setError(`Nothing matches “${code}”`);
        }}>
          <div className="field">
            <label htmlFor="till-search">Scan or search (F2)</label>
            <input id="till-search" ref={search} value={text} autoComplete="off"
              onChange={(e) => { setText(e.target.value); setError(""); }} />
          </div>
        </form>
        {error && <Problem text={error} />}
        {data.categories.length > 0 && (
          <div className="row" role="group" aria-label="Categories">
            {[{ id: "", name: "All" }, ...data.categories].map((c) => (
              <button key={c.id} type="button" className={category === c.id ? undefined : "secondary"}
                aria-pressed={category === c.id} onClick={() => setCategory(c.id)}>{c.name}</button>
            ))}
          </div>
        )}
        {found.length ? (
          <div className="tiles">
            {found.slice(0, 60).map((p) => (
              <button key={p.id} type="button" className="secondary tile" onClick={() => add(p)}>
                <span>{p.name}</span>
                <strong>{Number(priceFor(data, p, "1", new Date())).toFixed(places)}</strong>
              </button>
            ))}
          </div>
        ) : <Empty text="No products" />}
      </section>

      <section className="card stack" aria-label="Basket">
        <h2>Basket</h2>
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
                <Field label="Quantity" aria-label={`Quantity of ${name}`} inputMode="decimal" value={item.quantity}
                  onChange={(e) => change(item.key, { quantity: e.target.value })} />
                {cashier.can_discount && <Field label="Discount" aria-label={`Discount on ${name}`} inputMode="decimal"
                  value={item.discount} onChange={(e) => change(item.key, { discount: e.target.value })} />}
                <button type="button" className="secondary" aria-label={`Remove ${name}`}
                  onClick={() => setBasket({ ...basket, items: basket.items.filter((i) => i.key !== item.key) })}>Remove</button>
              </div>
            </div>
          );
        })}
        {basket.items.length > 0 && <>
          {cashier.can_discount && <Field label="Discount on the whole sale" inputMode="decimal" value={basket.discount}
            onChange={(e) => setBasket({ ...basket, discount: e.target.value })} />}
          <details>
            <summary>Customer and notes</summary>
            <div className="stack">
              <Field label="Customer name" maxLength={200} value={basket.name} onChange={(e) => setBasket({ ...basket, name: e.target.value })} />
              <Field label="Customer phone" maxLength={50} value={basket.phone} onChange={(e) => setBasket({ ...basket, phone: e.target.value })} />
              <Select label="Order type" options={CHANNELS} value={basket.channel}
                onChange={(e) => setBasket({ ...basket, channel: e.target.value })} />
              <Field label="Note" maxLength={500} value={basket.note} onChange={(e) => setBasket({ ...basket, note: e.target.value })} />
            </div>
          </details>
          {problem && <Problem text={problem} />}
          {priced && (
            <dl className="totals">
              <dt>Before tax</dt><dd>{priced.totals.net}</dd>
              {Object.entries(priced.totals.taxes).map(([tax, value]) => <div key={tax}><dt>{tax}</dt><dd>{value}</dd></div>)}
              {Number(priced.totals.rounding) !== 0 && <div><dt>Rounding</dt><dd>{priced.totals.rounding}</dd></div>}
              <div className="grand"><dt>To pay</dt><dd>{currency} {priced.totals.payable}</dd></div>
            </dl>
          )}
          <div className="row">
            <button type="button" disabled={!!problem || stopped} onClick={() => setPaying(true)}>Take cash (F9)</button>
            <button type="button" className="secondary" onClick={async () => {
              await saveHeld([...held, { ...basket, key: uuid7(), at: new Date().toISOString() }]);
              setBasket(EMPTY);
            }}>Hold</button>
            <button type="button" className="secondary" onClick={() => setBasket(EMPTY)}>Clear</button>
          </div>
        </>}
        {held.map((h) => (
          <div key={h.key} className="row spread">
            <span>Held at {new Date(h.at).toLocaleTimeString()} · {h.items.length} item(s) {h.name}</span>
            <button type="button" className="secondary" disabled={basket.items.length > 0} onClick={async () => {
              const { key, at, ...rest } = h;
              // drop anything no longer sold
              setBasket({ ...rest, items: rest.items.filter((i) => products.has(i.product_id)) });
              await saveHeld(held.filter((x) => x.key !== key));
            }}>Resume</button>
          </div>
        ))}
      </section>

      {paying && priced && <Pay payable={priced.totals.payable} currency={currency} places={places}
        onClose={() => setPaying(false)} onPay={complete} />}
      {configure && <Configure product={configure} products={products} onClose={() => setConfigure(undefined)}
        onAdd={(choices) => { setConfigure(undefined); add(configure, choices); }} />}
    </div>
  );
}

function Pay({ payable, currency, places, onClose, onPay }: {
  payable: string; currency: string; places: number; onClose: () => void; onPay: (tendered: string) => Promise<void>;
}) {
  const [given, setGiven] = useState(payable);
  const [busy, setBusy] = useState(false);
  const tendered = amount(given, places);
  const enough = !!tendered && atLeast(tendered, payable);
  return (
    <Dialog title={`Cash: ${currency} ${payable}`} onClose={onClose}>
      <form onSubmit={async (e) => {
        e.preventDefault();
        if (!enough || busy) return;
        setBusy(true); // one press, one sale
        await onPay(tendered);
      }}>
        <Field label="Cash received" inputMode="decimal" value={given} autoFocus
          onFocus={(e) => e.target.select()} onChange={(e) => setGiven(e.target.value)} />
        <p aria-live="polite">{enough ? `Change: ${difference(tendered, payable, places)}` : "Not enough yet"}</p>
        <button disabled={!enough || busy}>Complete sale</button>
      </form>
    </Dialog>
  );
}

function Configure({ product, products, onClose, onAdd }: {
  product: Product; products: Map<string, Product>; onClose: () => void; onAdd: (choices: string[]) => void;
}) {
  const groups = [...new Set(product.components.map((c) => c.group).filter(Boolean))] as string[];
  return (
    <Dialog title={product.name} onClose={onClose}>
      <form onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        onAdd(groups.map((g) => String(form.get(g))));
      }}>
        {groups.map((g) => (
          <Select key={g} label={g} name={g} options={product.components.filter((c) => c.group === g)
            .map((c) => [c.product_id, products.get(c.product_id)?.name ?? "Unavailable"])} />
        ))}
        <button>Add to basket</button>
      </form>
    </Dialog>
  );
}
