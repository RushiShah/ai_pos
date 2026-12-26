"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Loading, Problem } from "@/components/ui/States";
import { ApiError } from "@/lib/api";
import type { Staff, TillData } from "@/lib/pos/catalog";
import { deviceApi } from "@/lib/pos/device";
import { blocked, syncQueue } from "@/lib/pos/queue";
import { adopt, PATHS, type OpenShift } from "@/lib/pos/shift";
import * as store from "@/lib/pos/store";
import { applyTheme } from "@/lib/theme";
import { Enrol, type Device } from "./Enrol";
import { Sell } from "./Sell";
import { has, NoSale } from "./Devices";
import { StaffPanel } from "./StaffPanel";
import { OpenDrawer, ShiftPanel } from "./Shift";
import { Unlock } from "./Unlock";
import { tr } from "@/lib/i18n";
import { LanguagePicker } from "@/components/Language";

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
  const [shift, setShift] = useState<OpenShift | null>(null);
  const [managing, setManaging] = useState(false);
  const [clocking, setClocking] = useState(false);
  const [opening, setOpening] = useState(false);
  // not remembered: after a reload the till is locked and a member of staff chooses again
  const [kiosk, setKiosk] = useState(false);
  const running = useRef<Promise<void> | null>(null);
  const again = useRef(false); // "Sync now" was pressed while a sync was under way
  const failures = useRef(0);
  const nextTry = useRef(0);
  const refreshed = useRef(0);

  const count = useCallback(async () => {
    const sales = await store.queue.all();
    setWaiting(sales.length);
    setRejected(sales.filter((s) => s.error)
      .map((s) => `${s.body.number ?? (s.kind === "cancel" ? "Cancelled basket" : s.kind === "attendance" ? "Clock entry"
        : s.kind === "tip" ? "Tip" : "Shift entry")}: ${s.error}`));
  }, []);

  /** Send waiting sales and refresh the cached data. Waits longer after each failure unless forced. */
  const pass = useCallback(async (force: boolean) => {
    const device = await store.get<Device>("device");
    if (!device || (!force && Date.now() < nextTry.current)) return;
    try {
      let contacted = false; // only a real reply from the server counts as being online
      let ok = await syncQueue(store.queue, async (body, kind) => {
        await deviceApi(device.token, PATHS[kind ?? "sale"], body);
        contacted = true;
      });
      if (ok && (force || Date.now() - refreshed.current > REFRESH_MS)) {
        try {
          const data = await deviceApi<TillData>(device.token, "/pos/bootstrap");
          await store.put("data", data);
          const now = adopt(data.shift ?? null, (await store.get<OpenShift | null>("shift")) ?? null,
            await store.queue.all());
          await store.put("shift", now);
          setShift(now);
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
      await count();
    }
  }, [count]);

  /** One pass at a time. Whoever asks can wait for it, and a forced request made meanwhile gets a pass of its own,
   *  so `await sync(true)` means the server has had everything queued before the call. */
  const sync = useCallback((force = false): Promise<void> => {
    if (running.current) {
      again.current ||= force;
    } else {
      running.current = (async () => {
        let forced = force;
        do {
          again.current = false;
          await pass(forced);
          forced = true;
        } while (again.current);
      })().finally(() => { running.current = null; });
    }
    return running.current;
  }, [pass]);

  useEffect(() => {
    void (async () => {
      const device = await store.get<Device>("device");
      const data = await store.get<TillData>("data");
      setLastContact((await store.get<string>("lastContact")) ?? new Date().toISOString());
      setStopped((await store.get<string>("stopped")) ?? "");
      setShift((await store.get<OpenShift | null>("shift")) ?? null);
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
  const moved = async (next: OpenShift | null) => {
    await store.put("shift", next);
    await count(); // so "all sent" never shows while this is still queued
    setShift(next);
    void sync(true);
  };
  return (
    <div className="till">
      <header className="row spread no-print">
        <div>
          <h1>{data.tenant.name}</h1>
          <span>{kiosk ? "Self-checkout" : <>{data.branch.name} · {data.register.name}{cashier && ` · ${cashier.name}`}</>}</span>
        </div>
        <div className="row">
          {kiosk ? <>
          <LanguagePicker />
          <button type="button" className="secondary" onClick={() => { setKiosk(false); setCashier(undefined); }}>Staff</button>
          </> : <>
          <span role="status" className={`badge ${online && !waiting ? "good" : "warn"}`}>{status}</span>
          <LanguagePicker />
          <button type="button" className="secondary" onClick={() => void sync(true)}>{tr("Sync now")}</button>
          {cashier && shift && <button type="button" className="secondary" onClick={() => setManaging(true)}>{tr("Shift")}</button>}
          {cashier && !shift && !data.require_shift && <button type="button" className="secondary"
            onClick={() => setManaging(true)}>{tr("Open shift")}</button>}
          {cashier && <button type="button" className="secondary" onClick={() => setClocking(true)}>Clock and tips</button>}
          {cashier && <button type="button" className="secondary" onClick={() => setCashier(undefined)}>{tr("Lock")}</button>}
          {cashier && has(data, "cash_drawer") && <button type="button" className="secondary"
            onClick={() => setOpening(true)}>Open drawer</button>}
          {cashier && has(data, "customer_display") && <button type="button" className="secondary"
            onClick={() => window.open("/display", "customer-display")}>Customer screen</button>}
          {cashier && (shift || !data.require_shift) && <button type="button" className="secondary"
            onClick={() => { setManaging(false); setClocking(false); setKiosk(true); }}>Self-checkout</button>}
          </>}
        </div>
      </header>
      {stop && <Problem text={stop} />}
      {!kiosk && rejected.length > 0 && <Problem text={`The server refused: ${rejected.join("; ")}`} />}
      {opening && cashier && <NoSale data={data} device={state.device} cashier={cashier} onClose={() => setOpening(false)} />}
      {clocking && cashier && <StaffPanel data={data} cashier={cashier} onClose={() => setClocking(false)}
        onQueued={async () => { await count(); void sync(true); }} />}
      {managing && cashier && shift && <ShiftPanel data={data} device={state.device} cashier={cashier} shift={shift}
        onClose={() => setManaging(false)} onQueued={async () => { await count(); void sync(true); }}
        onClosed={async () => { setManaging(false); await moved(null); }} />}
      {cashier
        ? !shift && (data.require_shift || managing)
          ? <OpenDrawer data={data} cashier={cashier} onOpened={async (next) => { setManaging(false); await moved(next); }} />
          : <Sell key={kiosk ? "kiosk" : "staff"} kiosk={kiosk} data={data} device={state.device} cashier={cashier} stopped={!!stop} online={online} shiftId={shift?.id}
              onSold={async () => { await count(); void sync(); }} sync={() => sync(true)} />
        : <Unlock data={data} onUnlock={setCashier} onForget={waiting ? undefined : async () => {
            await store.erase();
            setState({});
          }} />}
    </div>
  );
}
