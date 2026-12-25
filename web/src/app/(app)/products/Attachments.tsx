"use client";
import { useRef } from "react";
import { api } from "@/lib/api";
import { toDataUrl } from "@/lib/files";
import { useAction, useData } from "@/lib/use";
import { Problem } from "@/components/ui/States";

/** Manuals, certificates and the like. Saved at once, apart from the rest of the product form. */
export function Attachments({ product, editable }: { product: string; editable: boolean }) {
  const path = `/products/${product}/attachments`;
  const files = useData<any[]>(path);
  const action = useAction();
  const input = useRef<HTMLInputElement>(null);
  return (
    <fieldset className="stack">
      <legend>Attachments</legend>
      {files.data?.map((f) => <span className="row spread" key={f.id}>
        <a href={`/api/v1${path}/${f.id}`} download>{f.name}</a>
        {editable && <button type="button" className="secondary" aria-label={`Remove ${f.name}`}
          onClick={() => action.run(async () => {
            await api(`${path}/${f.id}`, { method: "DELETE" });
            await files.reload();
          })}>Remove</button>}
      </span>)}
      {editable && <label>Add a file (PDF, picture or text, under 3 MB)
        <input type="file" ref={input} accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.csv" disabled={action.busy}
          onChange={() => action.run(async () => {
            const file = input.current!.files![0];
            await api(path, { body: { name: file.name, data_url: await toDataUrl(file) } });
            input.current!.value = "";
            await files.reload();
          })} />
      </label>}
      {(action.error || files.error) && <Problem text={action.error || files.error!} />}
    </fieldset>
  );
}
