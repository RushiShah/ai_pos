"use client";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "./api";

const message = (e: unknown) => (e instanceof ApiError ? e.message : "The server could not be reached. Try again.");

/** Load a GET endpoint; pass null to skip. */
export function useData<T = any>(path: string | null) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const latest = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const mine = ++latest.current; // a slower, older reply must not overwrite a newer one
    try {
      const next = await api<T>(path);
      if (mine !== latest.current) return;
      setData(next);
      setError(undefined);
    } catch (e) {
      if (mine === latest.current) setError(message(e));
    }
  }, [path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}

/** Run an action, keeping its error message and blocking double submits. */
export function useAction() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await action();
      return true;
    } catch (e) {
      setError(message(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const submit = (action: (values: Record<string, string>, form: FormData) => Promise<unknown>) =>
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      void run(() => action(Object.fromEntries(form) as Record<string, string>, form));
    };
  return { error, busy, run, submit };
}
