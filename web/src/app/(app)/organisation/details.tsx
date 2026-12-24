"use client";
import { Field, TextArea } from "@/components/ui/Field";
import { FormDialog } from "@/components/ui/FormDialog";
import { api, ApiError } from "@/lib/api";

const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"],
  ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];

export function HoursDialog({ branch, onClose, onSaved }: { branch: any; onClose: () => void; onSaved: () => Promise<void> }) {
  return (
    <FormDialog title={`Opening hours: ${branch.name}`} onClose={onClose} onSubmit={async (v) => {
      const business_hours: Record<string, { open: string; close: string }> = {};
      for (const [key, day] of DAYS) {
        const [open, close] = [v[`${key}_open`], v[`${key}_close`]];
        if (!open && !close) continue;
        if (!open || !close) throw new ApiError(422, "hours", `${day}: enter both times, or leave both empty`);
        business_hours[key] = { open, close };
      }
      const holidays = v.holidays.split(",").map((d) => d.trim()).filter(Boolean);
      await api(`/branches/${branch.id}`, { method: "PATCH", body: { business_hours, holidays } });
      await onSaved();
    }}>
      <p>Leave a day empty if the branch is closed.</p>
      {DAYS.map(([key, day]) => (
        <div className="row" key={key}>
          <Field label={`${day} opens`} name={`${key}_open`} type="time"
            defaultValue={branch.business_hours?.[key]?.open ?? ""} />
          <Field label={`${day} closes`} name={`${key}_close`} type="time"
            defaultValue={branch.business_hours?.[key]?.close ?? ""} />
        </div>
      ))}
      <Field label="Holidays" name="holidays" hint="Dates as YYYY-MM-DD, separated by commas"
        defaultValue={(branch.holidays ?? []).join(", ")} />
    </FormDialog>
  );
}

export function TaxDialog({ entity, onClose, onSaved }: { entity: any; onClose: () => void; onSaved: () => Promise<void> }) {
  return (
    <FormDialog title={`Tax registrations: ${entity.name}`} onClose={onClose} onSubmit={async (v) => {
      const tax_registrations = v.registrations.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
        const at = line.indexOf(":");
        const [name, number] = [line.slice(0, at).trim(), line.slice(at + 1).trim()];
        if (at < 0 || !name || !number) throw new ApiError(422, "tax", `Write "name: number" for: ${line}`);
        return { name, number };
      });
      await api(`/legal-entities/${entity.id}`, { method: "PATCH", body: { tax_registrations } });
      await onSaved();
    }}>
      <TextArea label="Registrations" name="registrations" hint="One per line, as name: number. For example VAT: 123456"
        defaultValue={(entity.tax_registrations ?? []).map((r: any) => `${r.name}: ${r.number}`).join("\n")} />
    </FormDialog>
  );
}

