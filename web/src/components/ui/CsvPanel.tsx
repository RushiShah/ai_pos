"use client";
import { api, ApiError } from "@/lib/api";
import { useAction } from "@/lib/use";
import { Field } from "./Field";
import { Notice, Problem } from "./States";
import { useState } from "react";

/** Download as CSV, and load the same file back. */
export function CsvPanel({ kind, canImport, onDone }:
  { kind: "customers" | "suppliers"; canImport: boolean; onDone: () => Promise<unknown> }) {
  const action = useAction();
  const [result, setResult] = useState("");
  return (
    <details className="card">
      <summary>Import and export</summary>
      <div className="stack">
        <a href={`/api/v1/${kind}/export`} download>Download all as CSV</a>
        {canImport && <form className="row end" onSubmit={action.submit(async (_, form) => {
          setResult("");
          try {
            const done = await api(`/${kind}/import`, { body: { csv: await (form.get("file") as File).text() } });
            setResult(`Added ${done.created}, updated ${done.updated}`);
          } catch (e) {
            if (e instanceof ApiError && e.details?.errors)
              throw new ApiError(e.status, e.code, `${e.message} ${e.details.errors
                .map((x: { row: number; message: string }) => `Row ${x.row}: ${x.message}`).join("; ")}`);
            throw e;
          }
          await onDone();
        })}>
          <Field label="CSV file to import" name="file" type="file" accept=".csv,text/csv" required />
          <button disabled={action.busy}>Import</button>
        </form>}
        {action.error && <Problem text={action.error} />}
        {result && <Notice text={result} />}
      </div>
    </details>
  );
}
