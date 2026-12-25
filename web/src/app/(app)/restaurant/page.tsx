"use client";
import { useState } from "react";
import { Tabs, useBranch } from "@/components/Branch";
import { useSession } from "@/components/ui/AppShell";
import { Problem } from "@/components/ui/States";
import { t } from "@/lib/i18n";
import { Floor } from "./Floor";
import { Reservations } from "./Reservations";
import { Setup } from "./Setup";

export default function Restaurant() {
  const { can } = useSession();
  const { branchId, picker, error } = useBranch();
  const [tab, setTab] = useState("floor");
  return (
    <>
      <h1>{t("nav.restaurant")}</h1>
      {error && <Problem text={error} />}
      {picker}
      <Tabs label="Restaurant sections" value={tab} onChange={setTab} tabs={[["floor", "Floor and orders"],
        ["reservations", "Reservations"], ...(can("settings.edit") ? [["setup", "Setup"] as [string, string]] : [])]} />
      {branchId && tab === "floor" && <Floor key={branchId} branchId={branchId} />}
      {branchId && tab === "reservations" && <Reservations key={branchId} branchId={branchId} />}
      {branchId && tab === "setup" && <Setup key={branchId} branchId={branchId} />}
    </>
  );
}
