# Sub-project 2 design: Sales path

Date: 2026-12-24. Parent: [platform design](2026-12-24-platform-design.md). Status: approved 2026-12-24, including the stated browser PIN risk.

## Intent

A shop can load its products, set its own taxes, sell for cash with or without internet, give a receipt and see stock go down. It works in any country and currency.

## Goals, non-goals, anti-goals

**Goals:** PRD §4.3, §7, §8.1, §8.3 and §20; cash payment; a stock movement ledger.

**Not here:** card and other gateways, split tender, returns, refunds, shifts and hardware (sub-project 3); transfers, counts, purchasing and costing methods (4); customer management beyond picking or creating a customer at the till, promotions, loyalty and reports (5).

**Anti-goals:** a sale that is lost or counted twice; a till total that differs from the server's; a slow or cluttered checkout.

## Approaches

| Approach | Gain | Cost |
|---|---|---|
| **A. Save on the device first, then sync (chosen)** | One checkout path; offline is exercised by every sale | Totals computed in two languages; till stock can lag |
| B. Sell through the server, fall back when offline | Current stock while online | A second path that rarely runs |
| C. Server in each shop | Tills share stock offline | Hardware to install and maintain |

## Stage 2A: catalog, tax and stock

- **Products:** types physical, service, digital, bundle, kit, composite; categories, brands, tags; variants; several barcodes each; units and conversions; images; custom fields; archive and restore. SKU and barcode unique per business. CSV import with a row-by-row error report, and export.
- **Bundles:** fixed and configurable, with component quantities. Selling one deducts its components; availability follows component stock. Partial returns are sub-project 3.
- **Prices:** default, branch, customer group, quantity tier and effective-dated lists, including promotional periods; minimum and maximum; history. Cost and margin only for roles allowed to see them. The most specific valid price wins: customer group, then branch, then default.
- **Tax:** all of it is the business's own data. A tax category holds named components with rate, order, whether it compounds, and effective dates. The business chooses inclusive or exclusive prices, half-up or half-even rounding, rounding per line or per total, and an optional cash rounding step. A customer can be marked tax exempt. No country's rules are built in.
- **Stock:** append-only ledger of movements (receive, sell, adjust, damage, write-off) by product and warehouse, with reason, source and actor. Balances are derived from it. Negative stock is refused for manual movements unless the business allows it; synced sales are never refused.
- **Images** go through a storage interface; locally they are files on disk.

## Stage 2B: checkout, offline and sync

**Checkout:** search by name, SKU or barcode (keyboard-style scanners work); category tiles and quick keys; quantities, line and order discounts; price override and large discounts need permission or a manager approval; walk-in or named customer; notes and custom fields; hold and resume; cancel with reason; quote converted to sale; sales order and invoice where switched on; order type and channel; cash received and change; keyboard shortcuts; touch layout for tablet and phone; visible online and sync status.

**Receipts:** browser printing; email, SMS and WhatsApp through simulated providers; reprints are audited.

**States:** draft, held, completed, cancelled for this piece; partially paid, pending and refunded arrive with payments and returns. A completed sale never changes. Lines keep the name, SKU, price, tax and discount as sold.

**Offline**
- A device is enrolled to one register by someone allowed to manage devices, and receives its own revocable token.
- It caches the products, prices, tax rules and settings for its branch, and the minimum staff data needed to unlock the till.
- Receipt numbers: branch code, register code, device number, running count. No two devices share a series.
- Each sale gets a UUIDv7 on the device and is written to a queue in IndexedDB before the receipt is shown. The queue survives restarts.
- The queue is sent in order with increasing delays on failure. Sending the same sale again returns the first result.
- Offline limits are settings: default 72 hours and 500 unsent sales. At the limit the till stops selling until it syncs.

**When the server disagrees.** The sale is stored as made and flagged on a reconciliation screen: price or tax differs from what was valid at that time, product archived, stock went negative, cashier no longer permitted, or device revoked. A sale whose ID matches an earlier one with different contents is held there too. Nothing is discarded. The server is authoritative for catalog, prices, tax settings and permissions.

**Till security**
- Cashiers unlock an enrolled till with a PIN of at least 6 digits; five wrong tries lock that cashier on the device until it is online.
- Little customer data is cached, and signing the device out erases the cache once the queue is empty.
- **Limit of a browser app:** someone who steals a device and can read its storage could work out a PIN by trial. Revoking the device stops it syncing as trusted, and the affected users should change their PINs.

## Totals must match

Money is calculated in exact decimals on the server and in integers on the till. One shared file of worked examples (inclusive, exclusive, compound, discounts, 0, 2 and 3 decimal currencies, cash rounding) is run by both test suites.

## Testing

Test-first, watching each test fail. Required: tenant isolation on every new table, shared tax examples, exactly-once sync including a restart and a lost reply, a full offline sale in a real browser, and barcode-to-receipt keyboard flow.

## Left to the builder

Table and endpoint details, screen layouts within the design system, import file columns. 2A and 2B each get their own plan.
