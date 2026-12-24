"use client";
import type { ReactNode } from "react";
import { t } from "@/lib/i18n";
import { useAction } from "@/lib/use";
import { Dialog } from "./Dialog";
import { Problem } from "./States";

export function FormDialog({ title, submitLabel = t("common.save"), onClose, onSubmit, children }: {
  title: string; submitLabel?: string; onClose: () => void;
  onSubmit: (values: Record<string, string>, form: FormData) => Promise<unknown>; children: ReactNode;
}) {
  const { error, busy, submit } = useAction();
  return (
    <Dialog title={title} onClose={onClose}>
      <form onSubmit={submit(async (values, form) => { await onSubmit(values, form); onClose(); })}>
        {children}
        {error && <Problem text={error} />}
        <button disabled={busy}>{submitLabel}</button>
      </form>
    </Dialog>
  );
}
