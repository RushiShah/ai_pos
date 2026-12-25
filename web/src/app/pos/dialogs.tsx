"use client";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Select } from "@/components/ui/Field";
import { Empty, Problem } from "@/components/ui/States";
import type { Product, Staff } from "@/lib/pos/catalog";
import { amount, atLeast, difference } from "@/lib/pos/totals";
import { tryPin } from "./Unlock";

export function Pay({ payable, currency, places, onClose, onPay }: {
  payable: string; currency: string; places: number; onClose: () => void; onPay: (tendered: string) => Promise<void>;
}) {
  const [given, setGiven] = useState(payable);
  const [busy, setBusy] = useState(false);
  const tendered = amount(given, places);
  const enough = !!tendered && atLeast(tendered, payable);
  return (
    <Dialog title={`Cash: ${currency} ${payable}`} onClose={onClose}>
      <form onSubmit={async (e) => {
        e.preventDefault();
        if (!enough || busy) return;
        setBusy(true); // one press, one sale
        await onPay(tendered);
      }}>
        <Field label="Cash received" inputMode="decimal" value={given} autoFocus
          onFocus={(e) => e.target.select()} onChange={(e) => setGiven(e.target.value)} />
        <p aria-live="polite">{enough ? `Change: ${difference(tendered, payable, places)}` : "Not enough yet"}</p>
        <button disabled={!enough || busy}>Complete sale</button>
      </form>
    </Dialog>
  );
}

export function Configure({ product, products, onClose, onAdd }: {
  product: Product; products: Map<string, Product>; onClose: () => void; onAdd: (choices: string[]) => void;
}) {
  const groups = [...new Set(product.components.map((c) => c.group).filter(Boolean))] as string[];
  return (
    <Dialog title={product.name} onClose={onClose}>
      <form onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        onAdd(groups.map((g) => String(form.get(g))));
      }}>
        {groups.map((g) => (
          <Select key={g} label={g} name={g} options={product.components.filter((c) => c.group === g)
            .map((c) => [c.product_id, products.get(c.product_id)?.name ?? "Unavailable"])} />
        ))}
        <button>Add to basket</button>
      </form>
    </Dialog>
  );
}

/** A manager types their own till PIN to allow a discount or price change. Works with no network. */
export function Approve({ approvers, onClose, onApproved }: {
  approvers: Staff[]; onClose: () => void; onApproved: (id: string) => void;
}) {
  const [error, setError] = useState("");
  return (
    <Dialog title="Manager approval" onClose={onClose}>
      {!approvers.length ? <p>Nobody with a till PIN may approve this. Remove the discount or price change.</p> : (
        <form onSubmit={async (e) => {
          e.preventDefault();
          const target = e.currentTarget;
          const form = new FormData(target);
          const manager = approvers.find((s) => s.id === form.get("manager"))!;
          const problem = await tryPin(manager, String(form.get("pin")));
          if (!problem) return onApproved(manager.id);
          setError(problem);
          target.reset();
        }}>
          <Select label="Manager" name="manager" options={approvers.map((s) => [s.id, s.name])} />
          <Field label="Manager's till PIN" name="pin" type="password" inputMode="numeric" autoComplete="off" autoFocus required />
          {error && <Problem text={error} />}
          <button>Approve</button>
        </form>
      )}
    </Dialog>
  );
}

export function CancelBasket({ onClose, onConfirm }: { onClose: () => void; onConfirm: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog title="Cancel this basket" onClose={onClose}>
      <form onSubmit={(e) => {
        e.preventDefault();
        if (reason.trim()) onConfirm(reason.trim());
      }}>
        <Field label="Why is it cancelled?" value={reason} maxLength={200} autoFocus required
          onChange={(e) => setReason(e.target.value)} />
        <button>Cancel basket</button>
      </form>
    </Dialog>
  );
}

export function Documents({ rows, currency, onClose, onLoad }:
  { rows: any[]; currency: string; onClose: () => void; onLoad: (document: any) => void }) {
  return (
    <Dialog title="Quotes and orders" onClose={onClose} drawer>
      {!rows.length && <Empty text="Nothing is waiting" />}
      {rows.map((d) => (
        <div key={d.id} className="row spread line">
          <span><strong>{d.number}</strong> {d.customer?.name} · {currency} {d.total}<br />
            Prices held until {new Date(d.valid_until).toLocaleDateString()}</span>
          <button type="button" aria-label={`Load ${d.number}`} onClick={() => onLoad(d)}>Load</button>
        </div>
      ))}
    </Dialog>
  );
}
