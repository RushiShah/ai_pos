/** The price a loaded quote or bill still guarantees. The server checks the same rule in ingest. */
type Line = { product_id: string; quantity: string; unit_price: string };
type Item = { product_id: string; quantity: string; quoted?: string };

export function quotedPrice(lines: Line[], basket: Item[], item: Item): string | undefined {
  const same = lines.filter((l) => l.product_id === item.product_id);
  if (!same.length) return undefined;
  const price = item.quoted ?? same[0].unit_price;
  const count = (rows: { quantity: string }[]) => rows.reduce((total, r) => total + (Number(r.quantity) || 0), 0);
  const mine = basket.filter((i) => i.product_id === item.product_id);
  const fits = (a: number, b: number) => a <= b + 0.0005;
  // no more than was quoted, at this price or altogether
  return fits(count(mine.filter((i) => (i.quoted ?? same[0].unit_price) === price)),
    count(same.filter((l) => l.unit_price === price))) && fits(count(mine), count(same)) ? price : undefined;
}
