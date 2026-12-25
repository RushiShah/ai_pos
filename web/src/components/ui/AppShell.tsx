"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, setCsrf } from "@/lib/api";
import { t, type Key } from "@/lib/i18n";
import { applyTheme } from "@/lib/theme";
import { Loading, Problem } from "./States";

type Session = {
  user: { id: string; name: string; email: string };
  tenant: any;
  /** true if the user holds the permission anywhere; the server enforces the scope */
  can: (permission: string) => boolean;
  /** true only if held for the whole business, which business-wide changes need */
  canEverywhere: (permission: string) => boolean;
  refresh: () => Promise<void>;
  /** industry modules this business has switched on */
  modules: Set<string>;
};
const SessionContext = createContext<Session | null>(null);
export const useSession = () => useContext(SessionContext)!;

const NAV: [string, Key, string?, string?][] = [
  ["/", "nav.home"],
  ["/sales", "nav.sales", "sales.view"],
  ["/restaurant", "nav.restaurant", "sales.view", "restaurant"],
  ["/kitchen", "nav.kitchen", "kitchen.view", "restaurant"],
  ["/appointments", "nav.appointments", "sales.view", "salon"],
  ["/memberships", "nav.memberships", "sales.view", "gym"],
  ["/repairs", "nav.repairs", "sales.view", "repair"],
  ["/wholesale", "nav.wholesale", "sales.view", "wholesale"],
  ["/pharmacy", "nav.pharmacy", "inventory.view", "pharmacy"],
  ["/labels", "nav.labels", "products.view", "retail"],
  ["/shifts", "nav.shifts", "shifts.view"],
  ["/customers", "nav.customers", "customers.view"],
  ["/promotions", "nav.promotions", "promotions.view"],
  ["/staff", "nav.staff", "employees.view"],
  ["/finance", "nav.finance", "expenses.view"],
  ["/reports", "nav.reports", "reports.view"],
  ["/products", "nav.products", "products.view"],
  ["/prices", "nav.prices", "products.view"],
  ["/taxes", "nav.taxes", "taxes.view"],
  ["/stock", "nav.stock", "inventory.view"],
  ["/purchasing", "nav.purchasing", "purchasing.view"],
  ["/organisation", "nav.organisation", "branches.view"],
  ["/users", "nav.users", "users.view"],
  ["/roles", "nav.roles", "roles.view"],
  ["/approvals", "nav.approvals", "approvals.view"],
  ["/settings", "nav.settings", "settings.view"],
  ["/modules", "nav.modules", "modules.view"],
  ["/audit", "nav.audit", "audit.view"],
  ["/account/security", "nav.security"],
];

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [session, setSession] = useState<Session>();
  const [failed, setFailed] = useState("");
  const [open, setOpen] = useState(false);

  const load = async () => {
    try {
      const me = await api("/auth/me");
      setCsrf(me.csrf_token);
      let tenant = me.tenant;
      let permissions = new Set<string>();
      let businessWide = new Set<string>();
      try {
        tenant = await api("/tenant");
        const access = await api(`/users/${me.user.id}/effective-access`);
        permissions = new Set(access.map((a: any) => a.permission));
        businessWide = new Set(access.filter((a: any) => a.scope_type === "tenant").map((a: any) => a.permission));
      } catch (e) {
        if (!(e instanceof ApiError && e.code === "mfa_enrolment_required")) throw e;
        router.replace("/account/security");
      }
      const modules = new Set<string>(permissions.size
        ? (await api("/modules")).filter((m: any) => m.active).map((m: any) => m.key) : []);
      applyTheme(tenant.branding?.theme ?? "fresh", tenant.branding?.accent);
      setSession({ user: me.user, tenant, can: (p) => permissions.has(p),
        canEverywhere: (p) => businessWide.has(p), modules, refresh: load });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
      else setFailed(e instanceof Error ? e.message : String(e));
    }
  };
  useEffect(() => {
    void load();
  }, []);
  useEffect(() => setOpen(false), [path]);

  if (failed) return <Problem text={failed} />;
  if (!session) return <Loading />;

  const signOut = async () => {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  };

  return (
    <SessionContext.Provider value={session}>
      <a className="skip" href="#content">{t("nav.skip")}</a>
      <div className="shell">
        <nav aria-label={t("nav.menu")}>
          <div className="row spread">
            <span className="brandname">
              {session.tenant.branding?.logo && <img src={session.tenant.branding.logo} alt="" />}
              {session.tenant.name}
            </span>
            <button type="button" className="secondary menu" aria-expanded={open} onClick={() => setOpen(!open)}>
              {t("nav.menu")}
            </button>
          </div>
          <ul className={open ? "open" : undefined}>
            {NAV.filter(([, , permission, module]) => (!permission || session.can(permission))
              && (!module || session.modules.has(module))).map(([href, key]) => (
              <li key={href}>
                <Link href={href} aria-current={path === href ? "page" : undefined}>{t(key)}</Link>
              </li>
            ))}
          </ul>
        </nav>
        <main id="content">
          <div className="topbar">
            <span>{session.user.name}</span>
            <button type="button" className="secondary" onClick={signOut}>{t("nav.signOut")}</button>
          </div>
          {children}
        </main>
      </div>
    </SessionContext.Provider>
  );
}
