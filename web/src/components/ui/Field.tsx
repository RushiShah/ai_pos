import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

type Common = { label: string; error?: string; hint?: string };

function Wrap({ label, error, hint, id, children }: Common & { id: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && !error && <small id={`${id}-note`}>{hint}</small>}
      {error && <small id={`${id}-note`} className="error">{error}</small>}
    </div>
  );
}

const aria = (id: string, { error, hint }: Common) => ({
  id,
  "aria-invalid": error ? true : undefined,
  "aria-describedby": error || hint ? `${id}-note` : undefined,
});

export function Field({ label, error, hint, ...props }: Common & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <Wrap label={label} error={error} hint={hint} id={id}>
      <input {...props} {...aria(id, { label, error, hint })} />
    </Wrap>
  );
}

export function Select({ label, error, hint, options, ...props }:
  Common & SelectHTMLAttributes<HTMLSelectElement> & { options: [string, string][] }) {
  const id = useId();
  return (
    <Wrap label={label} error={error} hint={hint} id={id}>
      <select {...props} {...aria(id, { label, error, hint })}>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </Wrap>
  );
}

export function TextArea({ label, error, hint, ...props }: Common & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  return (
    <Wrap label={label} error={error} hint={hint} id={id}>
      <textarea rows={4} {...props} {...aria(id, { label, error, hint })} />
    </Wrap>
  );
}
