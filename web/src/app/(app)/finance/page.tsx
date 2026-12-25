"use client";
import { useState } from "react";
import { useSession } from "@/components/ui/AppShell";
import { t } from "@/lib/i18n";
import { Accounts, Books } from "./Accounts";
import { Expenses } from "./Expenses";

export default function Finance() {
  const { can } = useSession();
  const [tab, setTab] = useState("expenses");
  const tabs = [["expenses", "Expenses"], ["accounts", "Cash and bank"], ["books", "Books"]];
  return (
    <>
      <h1>{t("nav.finance")}</h1>
      <div className="row" role="group" aria-label="Finance sections">
        {tabs.map(([key, label]) => <button key={key} type="button" className={tab === key ? undefined : "secondary"}
          aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "expenses" && <Expenses />}
      {tab === "accounts" && <Accounts canManage={can("expenses.approve")} />}
      {tab === "books" && <Books />}
    </>
  );
}
