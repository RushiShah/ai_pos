"use client";
import Link from "next/link";
import { useState } from "react";
import { Period } from "@/components/Period";
import { Loading, Problem } from "@/components/ui/States";
import { day, daysAgo } from "@/lib/dates";
import { useData } from "@/lib/use";

/** Headline figures, each against the period before, with its definition and a way to the detail. */
export function Figures() {
  const [range, setRange] = useState({ start: daysAgo(6), end: day() });
  const { data, error } = useData(`/dashboard?start=${range.start}&end=${range.end}`);
  if (error) return <Problem text={error} />;
  const most = Math.max(...(data?.by_day ?? []).map((d: any) => Number(d.total)), 0);
  return (
    <section className="stack" aria-label="Figures">
      <Period value={range} onChange={setRange} />
      {!data ? <Loading /> : <>
        <div className="cards">
          {data.kpis.map((k: any) => <Link key={k.key} href={`/reports?report=${k.report}`} className="card" title={k.definition}>
            <h2>{k.label}</h2>
            <p style={{ fontSize: "1.75rem", margin: 0 }}>{k.value}</p>
            <p style={{ margin: 0 }}>Before: {k.previous}{k.target && ` · Target: ${k.target}`}</p>
            <span className="sr-only">{k.definition}</span>
          </Link>)}
        </div>
        {data.by_day.length > 0 && <div className="card">
          <h2>Sales by day</h2>
          <ul aria-label="Sales by day" style={{ listStyle: "none", padding: 0 }}>{data.by_day.map((d: any) => <li key={d.day}>
            {d.day}: {d.total}
            <span aria-hidden="true" style={{ display: "block", height: 8, background: "var(--primary)",
              width: `${most ? Math.max(Number(d.total) / most * 100, 1) : 0}%` }} />
          </li>)}</ul>
        </div>}
        {data.top.length > 0 && <div className="card">
          <h2>Best sellers</h2>
          <ul aria-label="Best sellers">{data.top.map((p: any) => <li key={p.name}>{p.name}: {p.total}</li>)}</ul>
        </div>}
      </>}
    </section>
  );
}
