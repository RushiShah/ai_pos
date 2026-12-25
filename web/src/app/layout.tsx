import type { Metadata, Viewport } from "next";
import "./globals.css";
import { LanguageRoot } from "@/components/Language";
import { t } from "@/lib/i18n";

export const metadata: Metadata = { title: t("app.name") };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body><LanguageRoot>{children}</LanguageRoot></body>
    </html>
  );
}
