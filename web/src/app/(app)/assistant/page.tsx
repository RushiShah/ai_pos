"use client";
import { useState } from "react";
import { Tabs } from "@/components/Branch";
import { useSession } from "@/components/ui/AppShell";
import { DataTable } from "@/components/ui/DataTable";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Assistant() {
  const [tab, setTab] = useState("ask");
  return (
    <>
      <h1>{t("nav.assistant")}</h1>
      <p>Answers come from your own records. The language model is simulated until a real one is connected.</p>
      <Tabs label="Assistant sections" value={tab} onChange={setTab} tabs={[["ask", "Ask"], ["forecast", "Forecast"],
        ["unusual", "Unusual activity"], ["insights", "Insights"], ["actions", "Actions"], ["write", "Writing help"], ["history", "History and controls"]]} />
      {tab === "ask" && <Ask />}
      {tab === "forecast" && <Forecast />}
      {tab === "unusual" && <Unusual />}
      {tab === "insights" && <Insights />}
      {tab === "actions" && <Actions />}
      {tab === "write" && <Write />}
      {tab === "history" && <History />}
    </>
  );
}

function Ask() {
  const action = useAction();
  const [question, setQuestion] = useState("");
  const [out, setOut] = useState<any>();
  const [rated, setRated] = useState(false);
  const ask = (text: string) => action.run(async () => {
    setOut(undefined);
    setRated(false);
    setOut(await api("/ai/ask", { method: "POST", body: { question: text } }));
  });
  const rate = (helpful: boolean) => action.run(async () => {
    await api(`/ai/log/${out.id}/feedback`, { method: "POST", body: { helpful } });
    setRated(true);
  });
  return (
    <section className="card stack">
      <form className="row" onSubmit={(e) => { e.preventDefault(); void ask(question); }}>
        <Field label="Your question" value={question} onChange={(e) => setQuestion(e.target.value)} required
          minLength={2} maxLength={500} />
        <button disabled={action.busy}>Ask</button>
      </form>
      {action.error && <Problem text={action.error} />}
      {out && <div className="stack" role="status">
        <p><strong>{out.answer}</strong></p>
        {out.source && <p>Source: {out.source.report.replace("_", " ")} report
          {out.start ? `, ${out.start} to ${out.end}` : ""}.</p>}
        {out.rows.length > 0 && <DataTable caption="Figures behind the answer"
          rows={out.rows.map((r: any, i: number) => ({ ...r, id: i }))}
          columns={out.columns.map((c: any) => ({ key: c.key, header: c.label }))} />}
        {out.suggestions && <div className="row">{out.suggestions.map((s: string) =>
          <button key={s} type="button" className="secondary" onClick={() => { setQuestion(s); void ask(s); }}>{s}</button>)}
        </div>}
        {rated ? <Notice text="Thank you" /> : <div className="row">
          <button type="button" className="secondary" onClick={() => rate(true)}>This helped</button>
          <button type="button" className="secondary" onClick={() => rate(false)}>This did not help</button>
        </div>}
      </div>}
    </section>
  );
}

function Forecast() {
  const [days, setDays] = useState("14");
  const out = useData<any>(`/ai/forecast?days=${days}`);
  return (
    <section className="card stack">
      <Select label="Look ahead" value={days} onChange={(e) => setDays(e.target.value)}
        options={[["7", "7 days"], ["14", "14 days"], ["30", "30 days"]]} />
      {out.data && <p>{out.data.note} Confidence: {out.data.confidence}.</p>}
      <DataTable caption="Expected demand" error={out.error} rows={out.data?.products.map((p: any) => ({ ...p, id: p.product_id }))}
        columns={[{ key: "name", header: "Product" }, { key: "expected", header: "Expected" },
          { key: "low", header: "Low" }, { key: "high", header: "High" }, { key: "on_hand", header: "On hand" },
          { key: "days_of_stock", header: "Days of stock" }, { key: "trend_percent", header: "Trend % (4 weeks)" }]} />
    </section>
  );
}

function Unusual() {
  const out = useData<any>("/ai/anomalies");
  return (
    <section className="card stack">
      {out.data && <p>{out.data.note}</p>}
      <DataTable caption="Unusual activity" error={out.error} rows={out.data?.flags.map((f: any, i: number) => ({ ...f, id: i }))}
        columns={[{ key: "kind", header: "About" }, { key: "who", header: "Who or where" }, { key: "why", header: "Why" }]} />
    </section>
  );
}

function Insights() {
  const out = useData<any>("/ai/insights");
  const rows = (list?: any[]) => list?.map((r, i) => ({ ...r, id: i }));
  return (
    <section className="card stack">
      {out.error && <Problem text={out.error} />}
      <h2>Bought together</h2>
      <DataTable caption="Products bought together" rows={rows(out.data?.pairs)} columns={[
        { key: "first", header: "When people buy" }, { key: "second", header: "They also buy" },
        { key: "together", header: "Times" }, { key: "share", header: "Share %" }]} />
      <h2>Offers in the last 90 days</h2>
      <DataTable caption="How offers performed" rows={rows(out.data?.promotions)} columns={[
        { key: "name", header: "Offer" }, { key: "times", header: "Baskets" }, { key: "given", header: "Given away" },
        { key: "basket", header: "Average basket" }, { key: "usual_basket", header: "Without offers" },
        { key: "suggestion", header: "Suggestion" }]} />
      <h2>Busiest hours</h2>
      <DataTable caption="Busiest hours for the rota" rows={rows(out.data?.staffing)} columns={[
        { key: "weekday", header: "Day" }, { key: "hour", header: "Hour" }, { key: "sales_a_week", header: "Sales a week" }]} />
      <h2>Customers overdue a visit</h2>
      <DataTable caption="Customers overdue a visit" rows={out.data?.lapsed_customers} columns={[
        { key: "name", header: "Customer" }, { key: "last_visit", header: "Last visit" },
        { key: "usual_gap", header: "Usually every (days)" }, { key: "days_away", header: "Days away" }]} />
      <h2>Thin margins</h2>
      <DataTable caption="Products with thin margins" rows={rows(out.data?.low_margins)} columns={[
        { key: "name", header: "Product" }, { key: "margin_percent", header: "Margin %" },
        { key: "suggestion", header: "Suggestion" }]} />
    </section>
  );
}

function Actions() {
  const { can } = useSession();
  const rows = useData<any[]>("/ai/actions");
  const action = useAction();
  const act = (path: string, body?: object) => action.run(async () => {
    await api(path, { method: "POST", body });
    await rows.reload();
  });
  const products = useData<any[]>(can("products.edit") ? "/products" : null);
  const suppliers = useData<any[]>(can("purchasing.create") ? "/suppliers" : null);
  const warehouses = useData<any[]>(can("purchasing.create") ? "/warehouses" : null);
  const pick = (list?: any[]): [string, string][] => [["", "Choose"], ...(list ?? []).map((x): [string, string] => [x.id, x.name])];
  return (
    <section className="card stack">
      <p>A change is shown first and happens only when you approve it.</p>
      {can("products.edit") && <form className="row" onSubmit={action.submit(async (v) => {
        await api("/ai/actions", { method: "POST", body: { kind: "set_price", payload: v } });
        await rows.reload();
      })}>
        <Select label="Product" name="product_id" required options={pick(products.data)} />
        <Field label="New price" name="price" inputMode="decimal" required />
        <button className="secondary" disabled={action.busy}>Preview price change</button>
      </form>}
      {can("purchasing.create") && <form className="row" onSubmit={action.submit(async (v) => {
        await api("/ai/actions", { method: "POST", body: { kind: "purchase_order", payload: v } });
        await rows.reload();
      })}>
        <Select label="Supplier" name="supplier_id" required options={pick(suppliers.data)} />
        <Select label="Warehouse" name="warehouse_id" required options={pick(warehouses.data)} />
        <button className="secondary" disabled={action.busy}>Preview suggested order</button>
      </form>}
      {action.error && <Problem text={action.error} />}
      <DataTable caption="Proposed changes" rows={rows.data} error={rows.error} columns={[
        { key: "preview", header: "Change" }, { key: "status", header: "Status" }, { key: "result", header: "Result" },
        { key: "do", header: "Decide", render: (a: any) => a.status === "pending" && <div className="row">
          <button type="button" onClick={() => act(`/ai/actions/${a.id}/approve`)}>Approve</button>
          <button type="button" className="secondary" onClick={() => act(`/ai/actions/${a.id}/reject`)}>Reject</button>
        </div> }]} />
    </section>
  );
}

function Write() {
  const { can } = useSession();
  const action = useAction();
  const [kind, setKind] = useState("campaign");
  const [out, setOut] = useState<any>();
  const products = useData<any[]>(can("products.view") ? "/products" : null);
  const labels: [string, string][] = [["campaign", "Campaign wording"], ["message", "Message to a customer"],
    ["description", "Product description"], ["category", "Suggest a category"], ["summary", "Summarise text"],
    ["invoice", "Read a supplier invoice"]];
  return (
    <section className="card stack">
      <Select label="What to write or read" value={kind} onChange={(e) => { setKind(e.target.value); setOut(undefined); }}
        options={labels} />
      <form className="stack" onSubmit={action.submit(async (v) => {
        setOut(await api(`/ai/drafts/${kind}`, { method: "POST", body: { ...v, product_id: v.product_id || undefined } }));
      })}>
        {kind === "description" && <Select label="Product" name="product_id" required
          options={[["", "Choose"], ...(products.data ?? []).map((p): [string, string] => [p.id, p.name])]} />}
        {(kind === "category" || kind === "message") && <Field label={kind === "category" ? "Product name" : "Customer name"}
          name="name" required maxLength={200} />}
        {["campaign", "message", "summary", "invoice"].includes(kind) && <TextArea name="text" required maxLength={20000}
          label={{ campaign: "What the campaign is about", message: "What the message is about",
            summary: "Text to summarise", invoice: "Invoice text" }[kind]!}
          hint={kind === "invoice" ? "Item lines such as: 12 x Mango juice @ 80.50" : undefined} />}
        <button disabled={action.busy}>Draft</button>
      </form>
      {action.error && <Problem text={action.error} />}
      {out && <div className="stack" role="status">
        <p>Check this before using it.</p>
        {out.text && <p>{out.text}</p>}
        {"category" in out && <p>{out.category ?? "No matching category"}</p>}
        {out.lines && <>
          <p>Invoice {out.number ?? "number not found"}, total {out.total ?? "not found"}.
            {out.adds_up ? " The lines add up." : " The lines do not add up to the total: check them."}</p>
          <DataTable caption="Invoice lines" rows={out.lines.map((l: any, i: number) => ({ ...l, id: i }))} columns={[
            { key: "name", header: "Item" }, { key: "quantity", header: "Quantity" }, { key: "unit_cost", header: "Unit cost" },
            { key: "product_id", header: "Matched", render: (l: any) => (l.product_id ? "Yes" : "Not in your products") }]} />
        </>}
      </div>}
    </section>
  );
}

function History() {
  const { canEverywhere } = useSession();
  const owner = canEverywhere("settings.edit");
  const log = useData<any[]>("/ai/log");
  return (
    <section className="card stack">
      {owner && <Controls />}
      <h2>Questions asked</h2>
      <DataTable caption="Questions asked" rows={log.data} error={log.error} columns={[
        { key: "at", header: "When", render: (r: any) => new Date(r.at).toLocaleString() },
        { key: "question", header: "Question" }, { key: "tool", header: "Answered from" },
        { key: "helpful", header: "Helped", render: (r: any) => (r.helpful === null ? "" : r.helpful ? "Yes" : "No") },
        { key: "tokens", header: "Tokens" }, { key: "latency_ms", header: "Time (ms)" }]} />
    </section>
  );
}

function Controls() {
  const settings = useData<any>("/settings");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  if (settings.error) return <Problem text={settings.error} />;
  if (!settings.data) return null;
  const value = (key: string) => settings.data.values.find((v: any) => v.key === key && v.scope_type === "tenant")?.value
    ?? settings.data.definitions.find((d: any) => d.key === key)?.default;
  return (
    <form className="stack" onSubmit={action.submit(async (v) => {
      setSaved(false);
      for (const [key, next] of [["ai.enabled", !!v.enabled], ["ai.require_second_person", !!v.second],
        ["ai.monthly_requests", Number(v.limit)]] as const) {
        await api(`/settings/${key}`, { method: "PUT", body: { value: next } });
      }
      await settings.reload();
      setSaved(true);
    })}>
      <h2>Controls</h2>
      <label className="row"><input type="checkbox" name="enabled" defaultChecked={value("ai.enabled")} /> Assistant on</label>
      <label className="row"><input type="checkbox" name="second" defaultChecked={value("ai.require_second_person")} /> A
        second person must approve proposed changes</label>
      <Field label="Questions allowed each month" name="limit" type="number" min={0} defaultValue={value("ai.monthly_requests")}
        required />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save controls</button>
    </form>
  );
}
