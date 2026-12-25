/** What the till tells a second screen on the same computer. Nothing leaves the machine. */
export const CHANNEL = "customer-display";

export type Shown = { business: string; currency: string; total: string; lines: { text: string; amount: string }[] };

export function show(state: Shown) {
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage(state);
  channel.close();
}
