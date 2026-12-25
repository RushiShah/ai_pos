"use client";
import { useState } from "react";
import { Select } from "@/components/ui/Field";
import { useData } from "@/lib/use";

/** Which branch a screen is about. The first one until another is picked. */
export function useBranch() {
  const branches = useData<{ id: string; name: string }[]>("/branches");
  const [chosen, setChosen] = useState("");
  const branchId = chosen || branches.data?.[0]?.id || "";
  const picker = (branches.data?.length ?? 0) > 1 && (
    <Select label="Branch" value={branchId} onChange={(e) => setChosen(e.target.value)}
      options={branches.data!.map((b): [string, string] => [b.id, b.name])} />
  );
  return { branchId, picker, error: branches.error };
}

export function Tabs({ label, value, onChange, tabs }:
  { label: string; value: string; onChange: (v: string) => void; tabs: [string, string][] }) {
  return (
    <div className="row" role="group" aria-label={label}>
      {tabs.map(([key, text]) => <button key={key} type="button" className={value === key ? undefined : "secondary"}
        aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>)}
    </div>
  );
}
