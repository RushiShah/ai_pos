/** IndexedDB: what the till keeps between restarts. */
import type { QueuedSale, SaleQueue } from "./queue";

let opened: Promise<IDBDatabase> | undefined;
const open = () => (opened ??= new Promise((resolve, reject) => {
  const request = indexedDB.open("pos-till", 1);
  request.onupgradeneeded = () => {
    request.result.createObjectStore("kv");
    request.result.createObjectStore("sales", { keyPath: "id" });
  };
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
}));

/** Resolves only once the transaction is committed, so a sale is on disk before its receipt shows. */
async function run<T>(stores: string[], mode: IDBTransactionMode, work: (tx: IDBTransaction) => IDBRequest<T> | void) {
  const db = await open();
  return new Promise<T>((resolve, reject) => {
    const tx = db.transaction(stores, mode);
    const request = work(tx);
    tx.oncomplete = () => resolve(request?.result as T);
    tx.onerror = tx.onabort = () => reject(tx.error);
  });
}

export const get = <T>(key: string) => run<T | undefined>(["kv"], "readonly", (tx) => tx.objectStore("kv").get(key));
export const put = (key: string, value: unknown) =>
  run(["kv"], "readwrite", (tx) => void tx.objectStore("kv").put(value, key));

/** Takes the next receipt count and queues the sale in one transaction, so neither can happen alone. */
export async function saveSale(make: (count: number) => QueuedSale): Promise<QueuedSale> {
  let sale!: QueuedSale;
  await run(["kv", "sales"], "readwrite", (tx) => {
    const request = tx.objectStore("kv").get("count");
    request.onsuccess = () => {
      const count = (request.result ?? 0) + 1;
      sale = make(count);
      tx.objectStore("kv").put(count, "count");
      tx.objectStore("sales").add(sale);
    };
  });
  return sale;
}

/** The next receipt count, for a sale that is sent at once rather than queued. */
export async function nextCount(): Promise<number> {
  let count = 0;
  await run(["kv"], "readwrite", (tx) => {
    const request = tx.objectStore("kv").get("count");
    request.onsuccess = () => {
      count = (request.result ?? 0) + 1;
      tx.objectStore("kv").put(count, "count");
    };
  });
  return count;
}

export const enqueue = (entry: QueuedSale) =>
  run(["sales"], "readwrite", (tx) => void tx.objectStore("sales").add(entry));

export const queue: SaleQueue & { all(): Promise<QueuedSale[]> } = {
  all: () => run<QueuedSale[]>(["sales"], "readonly", (tx) => tx.objectStore("sales").getAll()),
  remove: (id) => run(["sales"], "readwrite", (tx) => void tx.objectStore("sales").delete(id)),
  mark: (id, error) => run(["sales"], "readwrite", (tx) => {
    const request = tx.objectStore("sales").get(id);
    request.onsuccess = () => void tx.objectStore("sales").put({ ...request.result, error });
  }),
};

export const erase = () => run(["kv", "sales"], "readwrite", (tx) => {
  tx.objectStore("kv").clear();
  tx.objectStore("sales").clear();
});

/** Payment holds taken but not yet on a saved sale, so they can be given back after a restart. */
export const holds = {
  all: async () => (await get<string[]>("holds")) ?? [],
  add: async (id: string) => put("holds", [...(await holds.all()), id]),
  drop: async (ids: (string | undefined)[]) => put("holds", (await holds.all()).filter((h) => !ids.includes(h))),
};
