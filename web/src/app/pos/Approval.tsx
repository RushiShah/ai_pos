"use client";
import { Field, Select } from "@/components/ui/Field";
import type { Staff } from "@/lib/pos/catalog";

export type Allow = { approved_by: string; pin: string };

/** A manager's PIN, checked by the server: returns are always online. */
export function ApprovalFields({ approvers, value, onChange }:
  { approvers: Staff[]; value: Allow; onChange: (value: Allow) => void }) {
  if (!approvers.length) return <p>Nobody with a till PIN may approve refunds.</p>;
  return (
    <fieldset className="stack">
      <legend>A manager must approve this</legend>
      <Select label="Manager" options={[["", "Choose"], ...approvers.map((s) => [s.id, s.name] as [string, string])]}
        value={value.approved_by} onChange={(e) => onChange({ ...value, approved_by: e.target.value })} />
      <Field label="Manager's till PIN" type="password" inputMode="numeric" autoComplete="off" value={value.pin}
        onChange={(e) => onChange({ ...value, pin: e.target.value })} />
    </fieldset>
  );
}
