"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api, ApiError } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";

export default function Login() {
  const router = useRouter();
  const { error, busy, submit } = useAction();
  const [needsCode, setNeedsCode] = useState(false);
  return (
    <>
      <h1>{t("auth.signIn")}</h1>
      <form method="post" onSubmit={submit(async (values) => {
        try {
          await api("/auth/login", { body: values });
          router.push("/");
        } catch (e) {
          if (e instanceof ApiError && e.code === "mfa_required") setNeedsCode(true);
          throw e;
        }
      })}>
        <Field label={t("common.email")} name="email" type="email" autoComplete="username" required />
        <Field label={t("common.password")} name="password" type="password" autoComplete="current-password" required />
        {needsCode && <Field label={t("auth.code")} name="totp" inputMode="numeric" autoComplete="one-time-code" required />}
        {error && <Problem text={error} />}
        <button disabled={busy}>{t("auth.signIn")}</button>
      </form>
      <Link href="/forgot-password">{t("auth.forgot")}</Link>
      <Link href="/signup">{t("auth.newHere")}</Link>
    </>
  );
}
