"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Empty, Loading, Notice, Problem } from "@/components/ui/States";

type Call = <T = any>(path: string, body?: unknown) => Promise<T>;

/** The part after # never reaches a server or its logs, which is why the key travels there. */
const caller = (token: string): Call => async (path, body) => {
  const response = await fetch(`/api/v1/portal${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Portal-Token": token, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.error?.message ?? "The server could not be reached. Try again.");
  return data;
};

export default function Portal() {
  const [token, setToken] = useState<string>();
  useEffect(() => {
    const read = () => setToken(location.hash.slice(1));
    read();
    addEventListener("hashchange", read);
    return () => removeEventListener("hashchange", read);
  }, []);
  if (token === undefined) return <Loading />;
  return <Holder key={token} token={token} />;
}

function Holder({ token }: { token: string }) {
  const [call] = useState(() => caller(token));
  const [me, setMe] = useState<any>();
  const [error, setError] = useState("");
  useEffect(() => {
    call("/me").then(setMe, (e) => setError(e.message));
  }, [call]);
  if (error) return <main className="auth"><Problem text={error} /></main>;
  if (!me) return <Loading />;
  return (
    <main className="auth stack">
      <p>{me.business}</p>
      <h1>{me.name}</h1>
      {me.kind === "customer" ? <Customer call={call} currency={me.currency} /> : <Supplier call={call} />}
    </main>
  );
}

function useLoad(call: Call, path: string) {
  const [data, setData] = useState<any>();
  const [error, setError] = useState("");
  const reload = useCallback(() => call(path).then(setData, (e) => setError(e.message)), [call, path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}

function Customer({ call, currency }: { call: Call; currency: string }) {
  const products = useLoad(call, "/products");
  const orders = useLoad(call, "/orders");
  const statement = useLoad(call, "/statement");
  const [wanted, setWanted] = useState<Record<string, string>>({});
  const [done, setDone] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lines = Object.entries(wanted).filter(([, q]) => Number(q) > 0)
    .map(([product_id, quantity]) => ({ product_id, quantity }));
  const place = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setDone("");
    try {
      const order = await call("/orders", { lines });
      setWanted({});
      setDone(`Order ${order.number} received`);
      await orders.reload();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <form className="card stack" onSubmit={place}>
        <h2>Order</h2>
        {products.error && <Problem text={products.error} />}
        {!products.data ? <Loading /> : !products.data.length ? <Empty /> : products.data.map((p: any) =>
          <label key={p.product_id} className="row spread">
            <span>{p.name} · {currency} {p.price}{p.minimum && ` · at least ${p.minimum}`}</span>
            <input aria-label={`Quantity of ${p.name}`} inputMode="decimal" size={6} value={wanted[p.product_id] ?? ""}
              onChange={(e) => setWanted({ ...wanted, [p.product_id]: e.target.value })} />
          </label>)}
        {error && <Problem text={error} />}
        {done && <Notice text={done} />}
        <button disabled={busy || !lines.length}>Place order</button>
      </form>
      <section className="card stack">
        <h2>Your orders</h2>
        {orders.data && !orders.data.length && <Empty text="No orders yet" />}
        <ul aria-label="Your orders">{orders.data?.map((o: any) => <li key={o.number}>
          {o.number} · {o.status} · {currency} {o.total}:{" "}
          {o.lines.map((l: any) => `${l.quantity} × ${l.name}`).join(", ")}</li>)}</ul>
      </section>
      <section className="card stack">
        <h2>Statement</h2>
        {statement.data && <p>You owe {currency} {statement.data.balance}, of which {statement.data.overdue} is overdue.</p>}
        <ul aria-label="Unpaid">{statement.data?.rows.map((r: any) =>
          <li key={r.number}>{r.date} {r.number}: {r.balance} due {r.due}</li>)}</ul>
      </section>
    </>
  );
}

function Supplier({ call }: { call: Call }) {
  const orders = useLoad(call, "/purchase-orders");
  const [error, setError] = useState("");
  return (
    <section className="card stack">
      <h2>Orders from us</h2>
      {(orders.error || error) && <Problem text={orders.error || error} />}
      {!orders.data ? <Loading /> : !orders.data.length && <Empty text="No open orders" />}
      {orders.data?.map((o: any) => <div key={o.id} className="line stack">
        <strong>{o.number} · {o.status.replaceAll("_", " ")}</strong>
        <ul>{o.lines.map((l: any, i: number) =>
          <li key={i}>{l.quantity} × {l.name} at {l.unit_cost} ({l.received} received)</li>)}</ul>
        {o.status !== "received" && <label className="field">Expected delivery of {o.number}
          <input type="date" defaultValue={o.expected_on ?? ""} onChange={async (e) => {
            if (!e.target.value) return;
            setError("");
            await call(`/purchase-orders/${o.id}/expected`, { expected_on: e.target.value })
              .then(orders.reload, (x) => setError(x.message));
          }} />
        </label>}
      </div>)}
    </section>
  );
}
