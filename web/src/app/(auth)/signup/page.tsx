"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Field, Select } from "@/components/ui/Field";
import { Loading, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

const TYPES = ["Retail", "Grocery", "Restaurant", "Hospitality", "Salon or spa", "Pharmacy", "Wholesale",
  "Repair service", "Gym or club", "Other"];

export default function Signup() {
  const router = useRouter();
  const { error, busy, submit } = useAction();
  const { data, error: loadError } = useData("/reference");
  const [local, setLocal] = useState({ timezone: "", locale: "en" });
  useEffect(() => {
    setLocal({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, locale: navigator.language });
  }, []);

  if (loadError) return <Problem text={loadError} />;
  if (!data) return <Loading />;

  const names = (type: "region" | "currency", codes: string[]): [string, string][] => {
    const display = new Intl.DisplayNames(["en"], { type });
    const named = codes.map((c): [string, string] => [c, `${display.of(c)} (${c})`]);
    return [["", "Choose…"], ...named.sort((a, b) => a[1].localeCompare(b[1]))];
  };

  return (
    <>
      <h1>{t("auth.signUp")}</h1>
      <form method="post" onSubmit={submit(async (values) => {
        await api("/auth/signup", { body: values });
        router.push("/");
      })}>
        <Field label={t("auth.businessName")} name="business_name" required />
        <Field label={t("auth.ownerName")} name="owner_name" autoComplete="name" required />
        <Field label={t("common.email")} name="email" type="email" autoComplete="username" required />
        <Field label={t("common.password")} name="password" type="password" minLength={10}
          autoComplete="new-password" hint={t("auth.passwordHint")} required />
        <Select label={t("auth.businessType")} name="business_type" options={TYPES.map((v) => [v, v])} />
        <Select label={t("auth.country")} name="country" options={names("region", data.countries)} required />
        <Select label={t("auth.currency")} name="currency" options={names("currency", data.currencies)} required />
        <Select key={local.timezone} label={t("auth.timezone")} name="timezone" defaultValue={local.timezone}
          options={data.timezones.map((z: string) => [z, z])} required />
        <Field key={local.locale} label={t("auth.locale")} name="locale" defaultValue={local.locale} required />
        {error && <Problem text={error} />}
        <button disabled={busy}>{t("auth.createAccount")}</button>
      </form>
      <Link href="/login">{t("auth.haveAccount")}</Link>
    </>
  );
}
