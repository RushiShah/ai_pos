/** Sales waiting to reach the server, the offline limits and the unlock PIN. */
import type { Verifier } from "./catalog";

/** A finished sale, or with a kind, something else that happened at the till and must reach the server. */
export type QueuedSale = { id: string; body: any; kind?: "cancel" | "shift_open" | "cash" | "shift_close" | "attendance" | "tip"; error?: string };
export type SaleQueue = {
  all(): Promise<QueuedSale[]>;
  remove(id: string): Promise<unknown>;
  mark(id: string, error: string): Promise<unknown>;
};

/** Send oldest first (ids are time ordered). False means "try again later"; nothing is ever thrown away. */
export async function syncQueue(queue: SaleQueue,
  send: (body: any, kind?: QueuedSale["kind"]) => Promise<unknown>): Promise<boolean> {
  const sales = (await queue.all()).sort((a, b) => a.id.localeCompare(b.id));
  for (const sale of sales) {
    try {
      await send(sale.body, sale.kind);
    } catch (e: any) {
      const status: number | undefined = e?.status;
      if (status === 409) {
        await queue.remove(sale.id); // the server kept this copy for review
        continue;
      }
      if (!status || status >= 500 || status === 401 || status === 429) return false;
      await queue.mark(sale.id, e.message); // refused: keep it, send the others
      continue;
    }
    await queue.remove(sale.id);
  }
  return true;
}

export function blocked(limits: { offline_max_hours: number; offline_max_sales: number }, waiting: number,
  lastContact: string, now = new Date()): string {
  if (waiting >= limits.offline_max_sales) {
    return `${waiting} sales are waiting to be sent. Connect to the internet to keep selling.`;
  }
  if (now.getTime() - Date.parse(lastContact) >= limits.offline_max_hours * 3_600_000) {
    return `This till has been offline for more than ${limits.offline_max_hours} hours. Connect to the internet to keep selling.`;
  }
  return "";
}

const bytes = (text: string) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

export async function checkPin(pin: string, verifier: Verifier): Promise<boolean> {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
  const derived = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: bytes(verifier.salt), iterations: verifier.iterations }, key, 256);
  return btoa(String.fromCharCode(...new Uint8Array(derived))) === verifier.hash;
}
