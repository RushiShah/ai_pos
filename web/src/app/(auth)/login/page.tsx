"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field } from "@/components/ui/Field";
import { Problem } from "@/components/ui/States";
import { api, ApiError } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Login() {
  const router = useRouter();
  const { error, busy, submit } = useAction();
  const [needsCode, setNeedsCode] = useState(false);
  const reference = useData("/reference");
  const sso = useAction();

  const singleSignOn = (button: HTMLButtonElement) => sso.run(async () => {
    const email = String(new FormData(button.form!).get("email") ?? "");
    if (!email) throw new ApiError(400, "email_needed", "Enter your email first");
    const { url } = await api(`/auth/sso/mock/start?email=${encodeURIComponent(email)}`);
    await api(url.replace("/api/v1", ""));
    router.push("/");
  });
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
        {sso.error && <Problem text={sso.error} />}
        <button disabled={busy}>{t("auth.signIn")}</button>
        {reference.data?.sso_simulated && (
          <button type="button" className="secondary" disabled={sso.busy} onClick={(e) => singleSignOn(e.currentTarget)}>
            Single sign-on ({t("common.simulated")})
          </button>
        )}
      </form>
      <Link href="/forgot-password">{t("auth.forgot")}</Link>
      <Link href="/email-sign-in">Email me a sign-in link</Link>
      <Link href="/signup">{t("auth.newHere")}</Link>
    </>
  );
}
