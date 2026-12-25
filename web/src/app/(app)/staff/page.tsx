"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { t } from "@/lib/i18n";
import { Commission, Performance } from "./Pay";
import { People, Rota, Timesheets } from "./Time";

export default function Staff() {
  const { can } = useSession();
  const [tab, setTab] = useState("time");
  const tabs = [["time", "Timesheets"], ["rota", "Rota"], ["people", "Employees"], ["commission", "Commission"],
    ["performance", "Performance"]];
  return (
    <>
      <h1>{t("nav.staff")}</h1>
      <div className="row" role="group" aria-label="Staff sections">
        {tabs.map(([key, label]) => <button key={key} type="button" className={tab === key ? undefined : "secondary"}
          aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "time" && <Timesheets />}
      {tab === "rota" && <Rota />}
      {tab === "people" && <People />}
      {tab === "commission" && <Commission />}
      {tab === "performance" && <Performance payroll={can("employees.edit")} />}
    </>
  );
}
