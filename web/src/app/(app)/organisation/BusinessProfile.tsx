"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { Field, Select, TextArea } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export function BusinessProfile() {
  const { tenant, refresh } = useSession();
  const reference = useData("/reference");
  const action = useAction();
  const [saved, setSaved] = useState(false);
  const profile = tenant.profile ?? {};
  const branding = tenant.branding ?? {};

  if (reference.error) return <Problem text={reference.error} />;
  if (!reference.data) return <Loading />;

  return (
    <form className="card" onSubmit={action.submit(async (v) => {
      setSaved(false);
      await api("/tenant", { method: "PATCH", body: {
        name: v.name,
        timezone: v.timezone,
        locale: v.locale,
        profile: { ...profile, trading_name: v.trading_name, email: v.contact_email, phone: v.contact_phone },
        branding: { receipt_header: v.receipt_header, receipt_footer: v.receipt_footer },
      } });
      await refresh();
      setSaved(true);
    })}>
      <h2>Business profile</h2>
      <Field label={t("auth.businessName")} name="name" defaultValue={tenant.name} required />
      <Field label="Trading name" name="trading_name" defaultValue={profile.trading_name ?? ""} />
      <Field label="Contact email" name="contact_email" type="email" defaultValue={profile.email ?? ""} />
      <Field label="Contact phone" name="contact_phone" type="tel" defaultValue={profile.phone ?? ""} />
      <Select label={t("auth.timezone")} name="timezone" defaultValue={tenant.timezone}
        options={reference.data.timezones.map((z: string) => [z, z])} />
      <Field label={t("auth.locale")} name="locale" defaultValue={tenant.locale} required />
      <TextArea label="Receipt header" name="receipt_header" defaultValue={branding.receipt_header ?? ""} />
      <TextArea label="Receipt footer" name="receipt_footer" defaultValue={branding.receipt_footer ?? ""} />
      {action.error && <Problem text={action.error} />}
      {saved && <Notice text={t("common.saved")} />}
      <button disabled={action.busy}>Save profile</button>
    </form>
  );
}
