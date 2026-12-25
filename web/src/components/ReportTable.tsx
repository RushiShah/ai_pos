import { DataTable } from "@/components/ui/DataTable";

export type ReportData = {
  columns: { key: string; label: string; kind: string }[]; rows: any[]; totals: Record<string, string>;
  previous?: Record<string, string>;
};

const shown = (kind: string, value: string) => (kind === "date" && value
  ? new Date(value).toLocaleString(undefined, value.length > 10 ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" })
  : value ?? "");

export function ReportTable({ data, caption, onDrill }:
  { data: ReportData; caption: string; onDrill?: (row: any) => void }) {
  const totals = data.columns.filter((c) => data.totals[c.key] !== undefined);
  return (
    <>
      <DataTable caption={caption} rows={data.rows.map((r, i) => ({ ...r, id: i }))} columns={[
        ...data.columns.map((c) => ({ key: c.key, header: c.label,
          ...(c.kind === "date" ? { render: (r: any) => shown(c.kind, r[c.key]) } : {}) })),
        ...(onDrill && data.rows[0]?.drill ? [{ key: "drill", header: "Details", render: (r: any) =>
          <button type="button" className="secondary" aria-label={`Sales for ${r.group}`} onClick={() => onDrill(r)}>Sales</button> }] : []),
      ]} />
      {totals.length > 0 && data.rows.length > 0 && <dl className="totals" aria-label="Totals">
        {totals.map((c) => <div key={c.key}><dt>{c.label}</dt>
          <dd>{data.totals[c.key]}{data.previous && ` (before: ${data.previous[c.key]})`}</dd></div>)}
      </dl>}
    </>
  );
}
