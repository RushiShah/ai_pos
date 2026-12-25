"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Loading, Problem } from "@/components/ui/States";
import { ApiError } from "@/lib/api";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { deviceApi } from "@/lib/pos/device";
import { blocked, syncQueue } from "@/lib/pos/queue";
import * as store from "@/lib/pos/store";
import { applyTheme } from "@/lib/theme";
import { Enrol, type Device } from "./Enrol";
import { Sell } from "./Sell";
import { Unlock } from "./Unlock";

const REFRESH_MS = 5 * 60_000;

/** Keep the page and its build files so the till opens with no network. */
async function cacheShell() {
  if (!("serviceWorker" in navigator) || process.env.NODE_ENV !== "production") return;
  await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const files = performance.getEntriesByType("resource").map((e) => e.name).filter((n) => n.includes("/_next/static/"));
  const cache = await caches.open("pos-v1");
  await cache.addAll([...new Set(["/pos", ...files])]);
}

export default function Till() {
  const [state, setState] = useState<{ device?: Device; data?: TillData }>();
  const [cashier, setCashier] = useState<Staff>();
  const [waiting, setWaiting] = useState(0);
  const [rejected, setRejected] = useState<string[]>([]);
  const [online, setOnline] = useState(true);
  const [lastContact, setLastContact] = useState("");
  const [stopped, setStopped] = useState("");
  const running = useRef(false);
  const failures = useRef(0);
  const nextTry = useRef(0);
  const refreshed = useRef(0);

  const count = useCallback(async () => {
    const sales = await store.queue.all();
    setWaiting(sales.filter((s) => !s.kind).length);
    setRejected(sales.filter((s) => s.error).map((s) => `${s.body.number ?? "Cancelled basket"}: ${s.error}`));
  }, []);

  /** Send waiting sales and refresh the cached data. Waits longer after each failure unless forced. */
  const sync = useCallback(async (force = false) => {
    const device = await store.get<Device>("device");
    if (!device || running.current || (!force && Date.now() < nextTry.current)) return;
    running.current = true;
    try {
      let contacted = false; // only a real reply from the server counts as being online
      let ok = await syncQueue(store.queue, async (body, kind) => {
        await deviceApi(device.token, kind === "cancel" ? "/pos/cancellations" : "/pos/sales", body);
        contacted = true;
      });
      if (ok && (force || Date.now() - refreshed.current > REFRESH_MS)) {
        try {
          const data = await deviceApi<TillData>(device.token, "/pos/bootstrap");
          await store.put("data", data);
          await store.put("locks", {});
          refreshed.current = Date.now();
          contacted = true;
          await store.put("stopped", "");
          setStopped("");
          setState({ device, data });
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) {
            const reason = e.code === "device_revoked" ? e.message : "This till is no longer enrolled.";
            await store.put("stopped", reason);
            setStopped(reason);
          }
          ok = false;
        }
      }
      if (ok && !contacted) return;
      if (ok) {
        const now = new Date().toISOString();
        await store.put("lastContact", now);
        setLastContact(now);
        failures.current = 0;
      } else {
        failures.current += 1;
        refreshed.current = 0; // check with the server again before reporting online
      }
      nextTry.current = ok ? 0 : Date.now() + Math.min(5000 * 2 ** failures.current, 300_000);
      setOnline(ok);
    } finally {
      running.current = false;
      await count();
    }
  }, [count]);

  useEffect(() => {
    void (async () => {
      const device = await store.get<Device>("device");
      const data = await store.get<TillData>("data");
      setLastContact((await store.get<string>("lastContact")) ?? new Date().toISOString());
      setStopped((await store.get<string>("stopped")) ?? "");
      setState({ device, data });
      await count();
      await sync(true);
      await cacheShell().catch(() => {});
    })();
    const retry = setInterval(() => void sync(), 5000);
    const back = () => void sync(true);
    const gone = () => setOnline(false);
    addEventListener("online", back);
    addEventListener("offline", gone);
    return () => {
      clearInterval(retry);
      removeEventListener("online", back);
      removeEventListener("offline", gone);
    };
  }, [sync, count]);

  const branding = state?.data?.tenant.branding;
  useEffect(() => applyTheme(branding?.theme ?? "fresh", branding?.accent), [branding?.theme, branding?.accent]);

  if (!state) return <Loading />;
  if (!state.device) {
    return <Enrol onDone={async (device) => {
      await store.put("device", device);
      setState({ device });
      await sync(true);
    }} />;
  }
  const data = state.data;
  if (!data) {
    return (
      <main className="auth">
        {stopped ? <Problem text={stopped} /> : <Loading />}
        {!online && !stopped && <p>Connect to the internet once so this till can download its products.</p>}
      </main>
    );
  }

  const status = `${online ? "Online" : "Offline"} · ${waiting ? `${waiting} waiting to send` : "all sent"}`;
  const stop = stopped || blocked(data.limits, waiting, lastContact);
  return (
    <div className="till">
      <header className="row spread no-print">
        <div>
          <h1>{data.tenant.name}</h1>
          <span>{data.branch.name} · {data.register.name}{cashier && ` · ${cashier.name}`}</span>
        </div>
        <div className="row">
          <span role="status" className={`badge ${online && !waiting ? "good" : "warn"}`}>{status}</span>
          <button type="button" className="secondary" onClick={() => void sync(true)}>Sync now</button>
          {cashier && <button type="button" className="secondary" onClick={() => setCashier(undefined)}>Lock</button>}
        </div>
      </header>
      {stop && <Problem text={stop} />}
      {rejected.length > 0 && <Problem text={`The server refused: ${rejected.join("; ")}`} />}
      {cashier
        ? <Sell data={data} device={state.device} cashier={cashier} stopped={!!stop} online={online}
            onSold={async () => { await count(); void sync(); }} sync={() => sync(true)} />
        : <Unlock data={data} onUnlock={setCashier} onForget={waiting ? undefined : async () => {
            await store.erase();
            setState({});
          }} />}
    </div>
  );
}
