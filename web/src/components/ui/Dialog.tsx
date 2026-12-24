"use client";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { t } from "@/lib/i18n";

/** A modal dialog; `drawer` slides it from the side. The browser traps focus and handles Escape. */
export function Dialog({ title, onClose, drawer, children }:
  { title: string; onClose: () => void; drawer?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className={drawer ? "drawer" : undefined} aria-labelledby={id}
      onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <header>
        <h2 id={id}>{title}</h2>
        <button type="button" className="secondary" onClick={onClose}>{t("common.close")}</button>
      </header>
      {children}
    </dialog>
  );
}
