import { t } from "@/lib/i18n";

export const Loading = () => (
  <div role="status" className="state">
    <span className="skeleton" aria-hidden="true" />
    {t("common.loading")}
  </div>
);
export const Empty = ({ text = t("common.empty") }) => <div className="state">{text}</div>;
export const Problem = ({ text }: { text: string }) => <div role="alert" className="state error">{text}</div>;
export const Notice = ({ text }: { text: string }) => <p role="status" className="notice">{text}</p>;
export const Badge = ({ tone = "neutral", children }: { tone?: "neutral" | "good" | "bad" | "warn"; children: string }) =>
  <span className={`badge ${tone}`}>{children}</span>;
