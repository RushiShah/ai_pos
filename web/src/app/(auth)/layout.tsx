import { t } from "@/lib/i18n";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <main className="auth">
      <div className="brand">{t("app.name")}</div>
      <div className="card stack">{children}</div>
    </main>
  );
}
