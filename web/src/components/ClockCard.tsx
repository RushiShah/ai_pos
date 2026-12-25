"use client";
import { useState } from "react";
import { Select } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { uuid7 } from "@/lib/pos/device";
import { useAction, useData } from "@/lib/use";

const NEXT: Record<string, [string, string][]> = {
  none: [["in", "Clock in"]], in: [["break_start", "Start break"], ["out", "Clock out"]],
  break_start: [["break_end", "End break"]], break_end: [["break_start", "Start break"], ["out", "Clock out"]],
  out: [["in", "Clock in"]],
};
const SAID: Record<string, string> = { in: "Clocked in", out: "Clocked out", break_start: "On a break",
  break_end: "Back from a break" };

export function ClockCard() {
  const mine = useData("/attendance/me");
  const action = useAction();
  const [branch, setBranch] = useState("");
  const data = mine.data;
  if (!data) return mine.error ? <Problem text={mine.error} /> : null;
  const last = data.last;
  return (
    <section className="card stack" aria-label="My time">
      <h2>My time</h2>
      <p role="status">{last ? `${SAID[last.kind]} since ${new Date(last.at).toLocaleString()}` : "Not clocked in yet"}</p>
      {data.branches.length > 1 && <Select label="Branch" value={branch || data.branches[0].id}
        options={data.branches.map((b: any) => [b.id, b.name])} onChange={(e) => setBranch(e.target.value)} />}
      <div className="row">
        {NEXT[last?.kind ?? "none"].map(([kind, label]) => <button key={kind} type="button" className="secondary"
          disabled={action.busy || !data.branches.length} onClick={() => action.run(async () => {
            await api("/attendance/clock", { body: { id: uuid7(), kind, branch_id: branch || data.branches[0].id } });
            await mine.reload();
          })}>{label}</button>)}
      </div>
      {action.error && <Problem text={action.error} />}
    </section>
  );
}
