/** The till's own idea of the open shift, which may be ahead of the server while offline. */
import type { QueuedSale } from "./queue";

export type OpenShift = { id: string; opened_at: string; opening_float: string };

export const adopt = (server: OpenShift | null, local: OpenShift | null, queued: QueuedSale[]) =>
  queued.some((q) => q.kind === "shift_open" || q.kind === "shift_close") ? local : server;

/** Where each kind of queued entry is sent. */
export const PATHS = {
  sale: "/pos/sales", cancel: "/pos/cancellations", shift_open: "/pos/shifts", cash: "/pos/cash",
  shift_close: "/pos/shifts/close", attendance: "/pos/attendance", tip: "/pos/tips",
};
