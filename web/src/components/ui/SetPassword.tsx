"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { t, type Key } from "@/lib/i18n";
import { useAction } from "@/lib/use";
import { Field } from "./Field";
import { Notice, Problem } from "./States";

/** The page behind an emailed link: invitation or password reset. */
export function SetPassword({ title, endpoint }: { title: Key; endpoint: string }) {
  const { error, busy, submit } = useAction();
  const [done, setDone] = useState(false);
  return (
    <>
      <h1>{t(title)}</h1>
      {done ? <Notice text={t("auth.done")} /> : (
        <form method="post" onSubmit={submit(async ({ password }) => {
          const token = new URLSearchParams(window.location.search).get("token") ?? "";
          await api(endpoint, { body: { token, password } });
          setDone(true);
        })}>
          <Field label={t("auth.newPassword")} name="password" type="password" minLength={10}
            autoComplete="new-password" hint={t("auth.passwordHint")} required />
          {error && <Problem text={error} />}
          <button disabled={busy}>{t("common.save")}</button>
        </form>
      )}
      <Link href="/login">{t("auth.signIn")}</Link>
    </>
  );
}
