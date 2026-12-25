"use client";
import { useState, type ReactNode } from "react";
import { t } from "@/lib/i18n";
import { Empty, Loading, Problem } from "./States";

export type Column<Row> = { key: string; header: string; render?: (row: Row) => ReactNode };
const PAGE = 20;

export function DataTable<Row extends { id?: unknown }>({ columns, rows, error, caption }:
  { columns: Column<Row>[]; rows: Row[] | undefined; error?: string; caption: string }) {
  const [sort, setSort] = useState<{ key: string; down: boolean }>();
  const [page, setPage] = useState(1);
  const [hidden, setHidden] = useState<string[]>([]);
  const [choosing, setChoosing] = useState(false);
  if (error) return <Problem text={error} />;
  if (!rows) return <Loading />;
  if (!rows.length) return <Empty />;

  const sorted = sort
    ? [...rows].sort((a: any, b: any) =>
        String(a[sort.key] ?? "").localeCompare(String(b[sort.key] ?? ""), undefined, { numeric: true }) *
        (sort.down ? -1 : 1))
    : rows;
  const total = Math.ceil(sorted.length / PAGE);
  const current = Math.min(page, total);

  const choosable = columns.filter((c, i) => i > 0 && c.header && c.key !== "actions");
  const shown = columns.filter((c) => !hidden.includes(c.key));

  return (
    <>
      {choosable.length > 2 && <div className="row no-print">
        <button type="button" className="secondary" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>
          Columns</button>
        {choosing && choosable.map((c) => <label className="check" key={c.key}>
          <input type="checkbox" checked={!hidden.includes(c.key)}
            onChange={() => setHidden(hidden.includes(c.key) ? hidden.filter((k) => k !== c.key) : [...hidden, c.key])} />
          {c.header}
        </label>)}
      </div>}
      <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
        <table>
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {shown.map((c) => (
                <th key={c.key} scope="col"
                  aria-sort={sort?.key === c.key ? (sort.down ? "descending" : "ascending") : undefined}>
                  {c.render ? c.header : (
                    <button type="button" className="sort"
                      onClick={() => setSort({ key: c.key, down: sort?.key === c.key && !sort.down })}>
                      {c.header} {sort?.key === c.key && <span aria-hidden="true">{sort.down ? "↓" : "↑"}</span>}
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.slice((current - 1) * PAGE, current * PAGE).map((row: any, i) => (
              <tr key={String(row.id ?? i)}>
                {shown.map((c) => <td key={c.key}>{c.render ? c.render(row) : String(row[c.key] ?? "")}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > 1 && (
        <nav className="pager">
          <button type="button" disabled={current === 1} onClick={() => setPage(current - 1)}>{t("table.previous")}</button>
          <span>{t("table.pageOf", { page: current, total })}</span>
          <button type="button" disabled={current === total} onClick={() => setPage(current + 1)}>{t("table.next")}</button>
        </nav>
      )}
    </>
  );
}
