import { deviceApi } from "./device";
import * as store from "./store";

/** Give back holds that no queued sale is waiting to use. Kept for a later try if the server is unreachable. */
export async function releaseHolds(token: string, only?: (string | undefined)[]): Promise<void> {
  const queued = await store.queue.all();
  const spoken = new Set(queued.flatMap((s) => (s.body.payments ?? []).map((p: any) => p.authorisation_id)));
  for (const id of await store.holds.all()) {
    if (spoken.has(id) || (only && !only.includes(id))) continue;
    try {
      await deviceApi(token, `/pos/authorisations/${id}/reverse`, {});
    } catch (e: any) {
      // never arrived (404) or already on a sale (409): nothing to give back
      if (e.status !== 404 && e.status !== 409) continue;
    }
    await store.holds.drop([id]);
  }
}
