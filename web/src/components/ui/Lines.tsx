"use client";
import { useState, type ReactNode } from "react";

/** A repeating group of form fields; `render` receives the line number (from 1) and its starting values. */
export function Lines<T extends object>({ start, render }:
  { start: T[]; render: (n: number, value: Partial<T>) => ReactNode }) {
  const [lines, setLines] = useState(() => start.map((value, key) => ({ key, value: value as Partial<T> })));
  return (
    <div className="stack">
      {lines.map((line, i) => (
        <div className="row end" key={line.key}>
          {render(i + 1, line.value)}
          <button type="button" className="secondary" aria-label={`Remove line ${i + 1}`}
            onClick={() => setLines(lines.filter((l) => l.key !== line.key))}>Remove</button>
        </div>
      ))}
      <button type="button" className="secondary"
        onClick={() => setLines([...lines, { key: Math.max(-1, ...lines.map((l) => l.key)) + 1, value: {} }])}>
        Add line
      </button>
    </div>
  );
}
