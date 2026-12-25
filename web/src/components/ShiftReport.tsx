/** Interim or closing figures of a shift. A null expected figure means the count is still to be made. */
export function ShiftReport({ report, currency }: { report: any; currency: string }) {
  const rows: [string, string | null][] = [
    ["Opening float", report.opening_float], ["Cash added", report.cash_in], ["Paid in", report.paid_in],
    ["Cash removed", report.cash_out], ["Paid out", report.paid_out], ["Expected in drawer", report.expected],
    ["Counted", report.counted], ["Difference", report.expected === null ? null : report.difference],
  ];
  return (
    <section aria-label="Shift report" className="stack">
      <p>{report.register} · {report.branch} · opened by {report.opened_by}
        {report.closed_by && ` · closed by ${report.closed_by}`}</p>
      {report.changed && <p role="alert" className="state error">
        More arrived after closing. Expected was {currency} {report.expected_at_close}, now {currency} {report.expected}.
      </p>}
      <dl className="totals">
        {rows.filter(([, value]) => value !== null).map(([label, value]) =>
          <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <p>Sales: {report.sales.count}{report.sales.total !== null && `, ${currency} ${report.sales.total}`}. Drawer opened without a sale:
        {" "}{report.drawer_opens}</p>
      {report.payments.length > 0 && <ul aria-label="Taken by method">
        {report.payments.map((p: any) => <li key={p.method}>{p.method} {p.amount} ({p.count})</li>)}
      </ul>}
      {report.refunds.length > 0 && <ul aria-label="Refunded by method">
        {report.refunds.map((r: any) => <li key={r.method}>Refunded {r.method} {r.amount} ({r.count})</li>)}
      </ul>}
      {report.by_cashier.length > 0 && <ul aria-label="Sales by cashier">
        {report.by_cashier.map((c: any) => <li key={c.name}>{c.name}: {c.count}, {c.total}</li>)}
      </ul>}
      {report.movements.length > 0 && <ul aria-label="Cash movements">
        {report.movements.map((m: any, i: number) =>
          <li key={i}>{m.kind.replace("_", " ")} {m.amount}: {m.reason} ({m.by})</li>)}
      </ul>}
    </section>
  );
}
