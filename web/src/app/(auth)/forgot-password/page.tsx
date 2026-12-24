"use client";
import Link from "next/link";
import { useState } from "react";
import { Field } from "@/components/ui/Field";
import { Notice, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";

export default function Forgot() {
  const { error, busy, submit } = useAction();
  const [sent, setSent] = useState(false);
  return (
    <>
      <h1>{t("auth.forgot")}</h1>
      {sent ? <Notice text={t("auth.resetSent")} /> : (
        <form method="post" onSubmit={submit(async (values) => {
          await api("/auth/forgot-password", { body: values });
          setSent(true);
        })}>
          <Field label={t("common.email")} name="email" type="email" required />
          {error && <Problem text={error} />}
          <button disabled={busy}>{t("auth.reset")}</button>
        </form>
      )}
      <Link href="/login">{t("auth.signIn")}</Link>
    </>
  );
}
