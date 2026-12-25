"use client";
import { useEffect, useState } from "react";
import { useBranch } from "@/components/Branch";
import { useSession } from "@/components/ui/AppShell";
import { Select } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const NEXT: Record<string, [string, string]> = {
  sent: ["preparing", "Start"], preparing: ["ready", "Ready"], ready: ["served", "Served"],
};

export default function Kitchen() {
  const { can } = useSession();
  const { branchId, picker, error } = useBranch();
  const [station, setStation] = useState("");
  const stations = useData<any[]>(branchId ? `/restaurant/stations?branch_id=${branchId}` : null);
  const queue = useData<any[]>(branchId
    ? `/restaurant/kitchen?branch_id=${branchId}${station && `&station_id=${station}`}` : null);
  const action = useAction();
  useEffect(() => {
    const timer = setInterval(() => void queue.reload(), 5000);
    return () => clearInterval(timer);
  }, [queue.reload]);
  return (
    <>
      <h1>{t("nav.kitchen")}</h1>
      {(error || queue.error || action.error) && <Problem text={error || queue.error || action.error} />}
      <div className="row end no-print">
        {picker}
        <Select label="Station" value={station} onChange={(e) => setStation(e.target.value)}
          options={[["", "All stations"], ...(stations.data ?? []).map((s): [string, string] => [s.id, s.name])]} />
        <button type="button" className="secondary" onClick={() => window.print()}>Print</button>
      </div>
      {queue.data?.length === 0 && <Empty text="Nothing waiting" />}
      <div className="cards">
        {queue.data?.map((i) => (
          <section key={i.id} className="card stack" aria-label={`${i.name} for ${i.table ?? i.ticket}`}>
            <h2>{i.quantity} × {i.name}</h2>
            <span>{i.table ?? `${i.ticket} · ${i.order_type}`} · {i.minutes} min · {i.status}</span>
            {i.modifiers.length > 0 && <span>{i.modifiers.join(", ")}</span>}
            {i.note && <strong>{i.note}</strong>}
            {can("kitchen.edit") && <button type="button" className="no-print" disabled={action.busy}
              onClick={() => action.run(async () => {
                await api(`/restaurant/kitchen/${i.id}`, { body: { status: NEXT[i.status][0] } });
                await queue.reload();
              })}>{NEXT[i.status][1]}</button>}
          </section>
        ))}
      </div>
    </>
  );
}
