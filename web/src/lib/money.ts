/** Display only: amounts stay decimal strings everywhere else. */
export function money(value: string | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "";
  const digits = new Intl.NumberFormat("en", { style: "currency", currency }).resolvedOptions().maximumFractionDigits;
  return Number(value).toFixed(digits);
}
