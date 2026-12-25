"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Field } from "@/components/ui/Field";
import { Loading, Notice, Problem } from "@/components/ui/States";
import { api, ApiError } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";

/** Without a token: ask for a link. With one: a press signs in, so a mail scanner opening the link does not. */
export default function EmailSignIn() {
  const router = useRouter();
  const action = useAction();
  const [token, setToken] = useState<string>();
  const [sent, setSent] = useState(false);
  const [needsCode, setNeedsCode] = useState(false);
  useEffect(() => setToken(new URLSearchParams(location.search).get("token") ?? ""), []);
  if (token === undefined) return <Loading />;
  return (
    <>
      <h1>{t("auth.signIn")}</h1>
      {token ? <form method="post" onSubmit={action.submit(async (v) => {
        try {
          await api("/auth/email-link/use", { body: { token, totp: v.totp || null } });
          router.push("/");
        } catch (e) {
          if (e instanceof ApiError && e.code === "mfa_required") setNeedsCode(true);
          throw e;
        }
      })}>
        {needsCode && <Field label={t("auth.code")} name="totp" inputMode="numeric" autoComplete="one-time-code" required />}
        {action.error && <Problem text={action.error} />}
        <button disabled={action.busy}>{t("auth.signIn")}</button>
      </form> : <form method="post" onSubmit={action.submit(async (v) => {
        await api("/auth/email-link", { body: v });
        setSent(true);
      })}>
        <Field label={t("common.email")} name="email" type="email" autoComplete="username" required />
        {action.error && <Problem text={action.error} />}
        {sent && <Notice text="If this address can sign in this way, a link is on its way." />}
        <button disabled={action.busy}>Send the link</button>
      </form>}
      <Link href="/login">Back to sign in</Link>
    </>
  );
}
