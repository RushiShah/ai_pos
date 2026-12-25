"use client";
import { useEffect, useState } from "react";
import { CHANNEL, type Shown } from "@/lib/pos/display";

/** The customer's side of the counter: open it on the second screen of the till computer. */
export default function Display() {
  const [state, setState] = useState<Shown>();
  useEffect(() => {
    const channel = new BroadcastChannel(CHANNEL);
    channel.onmessage = (event) => setState(event.data);
    return () => channel.close();
  }, []);
  return (
    <main className="auth stack">
      <h1>{state?.business ?? "Welcome"}</h1>
      {!state?.lines.length ? <p>Ready for the next customer</p> : <section className="card receipt" aria-live="polite">
        <table>
          <tbody>
            {state.lines.map((l, i) => <tr key={i}><td>{l.text}</td><td>{l.amount}</td></tr>)}
            <tr><th scope="row">To pay {state.currency}</th><td><strong>{state.total}</strong></td></tr>
          </tbody>
        </table>
      </section>}
    </main>
  );
}
