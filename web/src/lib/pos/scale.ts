/** EAN-13 printed by a shop scale: prefix (2) + item code (5) + weight in grams or price (5) + check digit. */
export type ScaleConfig = { weight_prefix: string; price_prefix: string };
type Item = { id: string; sku: string | null; internal_ref?: string | null };

export function withCheckDigit(digits: string): string {
  const total = [...digits].reduce((sum, d, i) => sum + Number(d) * (i % 2 ? 3 : 1), 0);
  return digits + ((10 - (total % 10)) % 10);
}

export function readScale<T extends Item>(code: string, config: ScaleConfig, products: T[],
  unitPrice: (product: T) => string, minorUnits = 2): { product: T; quantity: string } | undefined {
  if (!/^\d{13}$/.test(code) || withCheckDigit(code.slice(0, 12)) !== code) return undefined;
  const prefix = code.slice(0, 2);
  if (prefix !== config.weight_prefix && prefix !== config.price_prefix) return undefined;
  const item = code.slice(2, 7);
  const product = products.find((p) => p.sku === item || p.internal_ref === item);
  if (!product) return undefined;
  const value = Number(code.slice(7, 12));
  const quantity = prefix === config.weight_prefix ? value / 1000
    : value / 10 ** minorUnits / Number(unitPrice(product));
  const rounded = Math.round(quantity * 1000) / 1000;
  return rounded > 0 && Number.isFinite(rounded) ? { product, quantity: String(rounded) } : undefined;
}
