"use client";
import Link from "next/link";
import { ClockCard } from "@/components/ClockCard";
import { Figures } from "@/components/Dashboard";
import { useSession } from "@/components/ui/AppShell";
import { useData } from "@/lib/use";

function Count({ label, path, href }: { label: string; path: string; href: string }) {
  const { data, error } = useData<any[]>(path);
  return (
    <Link href={href} className="card">
      <h2>{label}</h2>
      <p style={{ fontSize: "2rem", margin: 0 }}>{error ? "—" : (data?.length ?? "…")}</p>
    </Link>
  );
}

export default function Dashboard() {
  const { tenant, can } = useSession();
  return (
    <>
      <h1>{tenant.name}</h1>
      <p>{new Intl.DisplayNames(["en"], { type: "region" }).of(tenant.country)} · {tenant.currency} · {tenant.timezone}</p>
      <div className="cards">
        {can("products.view") && <Count label="Products" path="/products" href="/products" />}
        {can("branches.view") && <Count label="Branches" path="/branches" href="/organisation" />}
        {can("registers.view") && <Count label="Registers" path="/registers" href="/organisation" />}
        {can("users.view") && <Count label="Users" path="/users" href="/users" />}
      </div>
      {can("reports.view") && <Figures />}
      <ClockCard />
    </>
  );
}
