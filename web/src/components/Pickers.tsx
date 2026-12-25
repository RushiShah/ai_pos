"use client";
import { Select } from "@/components/ui/Field";
import { useData } from "@/lib/use";

type Named = { id: string; name: string; phone?: string };

function Pick({ path, label, name, none, ...props }:
  { path: string; label: string; name: string; none?: string; required?: boolean; defaultValue?: string }) {
  const rows = useData<Named[]>(path);
  return <Select label={label} name={name} key={rows.data ? "ready" : "loading"} {...props}
    options={[["", none ?? "Choose"], ...(rows.data ?? []).map((r): [string, string] =>
      [r.id, r.phone ? `${r.name} · ${r.phone}` : r.name])]} />;
}

export const CustomerPick = ({ label = "Customer" }: { label?: string }) =>
  <Pick path="/customers" label={label} name="customer_id" required />;
export const StaffPick = ({ label, name, none }: { label: string; name: string; none?: string }) =>
  <Pick path="/module-staff" label={label} name={name} none={none} required={!none} />;
