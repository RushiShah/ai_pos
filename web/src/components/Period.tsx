"use client";
import { Field } from "@/components/ui/Field";

export type Range = { start: string; end: string };

export function Period({ value, onChange }: { value: Range; onChange: (next: Range) => void }) {
  return (
    <div className="row end">
      <Field label="From" type="date" value={value.start} onChange={(e) => e.target.value &&
        onChange({ ...value, start: e.target.value })} />
      <Field label="To" type="date" value={value.end} onChange={(e) => e.target.value &&
        onChange({ ...value, end: e.target.value })} />
    </div>
  );
}
