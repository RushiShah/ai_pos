"use client";
import { useSession } from "@/components/ui/AppShell";
import { Badge, Loading, Problem } from "@/components/ui/States";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useAction, useData } from "@/lib/use";

export default function Modules() {
  const { can, refresh } = useSession();
  const modules = useData<any[]>("/modules");
  const action = useAction();
  return (
    <>
      <h1>{t("nav.modules")}</h1>
      {(modules.error || action.error) && <Problem text={modules.error || action.error} />}
      {!modules.data && !modules.error && <Loading />}
      <div className="cards">
        {modules.data?.map((m) => (
          <section key={m.key} className="card stack">
            <h2>{m.name}</h2>
            <span>{m.description}</span>
            <span>
              <Badge tone={m.active ? "good" : "neutral"}>
                {m.active ? "On" : m.available ? "Off" : "Not available yet"}
              </Badge>
            </span>
            {m.available && can("modules.administer") && (
              <button type="button" disabled={action.busy} onClick={() => action.run(async () => {
                await api(`/modules/${m.key}/${m.active ? "deactivate" : "activate"}`, { method: "POST" });
                await modules.reload();
                await refresh(); // the menu shows what is switched on
              })}>{m.active ? "Turn off" : "Turn on"}</button>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
