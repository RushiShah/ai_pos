# Sub-project 3 design: payments, shifts, returns and hardware

Date: 2026-12-25. Parent: [platform design](2026-12-24-platform-design.md). Status: approved 2026-12-25, including the four listed choices.

## Intent

A shop can take money in the ways its customers pay, account for every amount in the drawer at the end of a shift, and give money or goods back without losing track of either. PRD §8.2, §8.4, §9 and §21.

## Goals, non-goals, anti-goals

**Goals:** several payment methods on one sale; part payment with a balance due; gift cards and customer credit; shifts with cash control; returns, refunds and exchanges; printing that works with any printer the device already knows.

**Not here:** real payment providers (simulated until the client has accounts); accounting entries and supplier payments (sub-project 5); weighing scales (retail module) and kitchen printers (restaurant module), both sub-project 6.

**Anti-goals:** money marked as received when nothing confirmed it; a double charge; a refund larger than what was paid; a drawer total nobody can explain.

## Constraints

Earlier rules still hold: exact money, records never edited, tenant isolation on every new table, offline till takes cash only, simulated services are marked as simulated. Card numbers are never typed into or stored by this system.

## Approaches to hardware

| Approach | Gain | Cost |
|---|---|---|
| **A. Browser printing (chosen 2026-12-25)** | Any printer the device can print to | Print window may appear; drawer opens only if the printer's settings do it |
| B. Browser talks to the printer (USB, serial, Bluetooth) | Silent print and drawer control | Mainly Chrome and Edge, not iPad; needs the real printer to test |
| C. Helper program on each till | Most control on desktops | Something to install and update; no help for tablets |

The hardware is not yet known, so A was chosen. All printing goes through one print module so B or C can be added without touching checkout.

## Build order

1. Payments. 2. Shifts and cash. 3. Returns. Each gets its own plan and is merged separately.

## Stage 3A: payments

- **Methods:** cash; card on the shop's own machine; QR or UPI; bank transfer; gift card; customer credit; business-defined methods; and a **simulated** connected terminal. The business chooses which are on, per branch. Methods taken outside the system need the cashier to confirm and, where set, enter a reference.
- **Split tender:** a sale holds a list of payments that together cover it. Change is given only from cash. Existing sales count as one cash payment, and sales already queued on a till are still accepted.
- **Connected terminal:** a payment is pending, then confirmed or failed. The sale completes only when confirmed. Every request carries its own ID, so a retry or lost reply never charges twice, and a payment for an abandoned sale is reversed. The simulator can be made to decline or time out.
- **Part payment:** needs a named customer and permission. The sale records the balance due; later payments are added against it. A deposit can be taken on a sales order and counts when it becomes a sale.
- **Gift cards and customer credit:** each is a ledger of amounts in and out. Selling or topping up one is money received but not a taxable sale. Spending from one needs a connection, so it can't be spent twice. Wallet and store credit are one customer balance, filled by top-ups or refunds.
- **Fees and settlement:** an optional fee percentage per method, and a report by method and day of amounts, fees and references to check against bank statements.
- **Offline:** cash only.

## Stage 3B: shifts and cash

- A shift belongs to a register. Selling requires an open shift unless the business turns that off.
- Opening float; cash in, cash out, paid in and paid out, each with a reason; opening the drawer without a sale is logged.
- **Closing:** the cashier counts before seeing the expected figure (a setting). Expected = float + cash taken − cash refunded + cash in − cash out. A difference needs an explanation, and a manager reviews and approves.
- **Reports:** interim (X) and closing (Z), totals by payment method, and sales count by cashier.
- **Offline:** opening, cash movements and closing are queued like sales. A sale arriving after its shift closed is added and the report is marked as changed, showing both figures.

## Stage 3C: returns, refunds and exchanges

- Find the sale by receipt number or customer. Return some or all of it, never more than was sold, with a reason and condition.
- **Goods go to:** stock, the branch's quarantine store, damaged, or no stock change.
- **Money:** worked out from the original line's price, tax and discount. It goes back the way it was paid; any other way needs approval. Credit can be issued instead.
- **Rules:** return window in days, products marked as not returnable, and an amount above which a manager must approve. Because returns are online, the server checks the manager's PIN itself.
- **Exchange:** a return and a new sale together, with only the difference paid or refunded.
- A return is its own numbered record with a printable credit note. The original sale is unchanged and shows what has been returned.
- Returns need a connection, because the server must know what was already returned.

## Hardware (across the stages)

- Receipt layouts for 58 mm and 80 mm rolls and A4, chosen per register, with a test print.
- Barcode scanners that type like a keyboard (USB or Bluetooth).
- A customer display as a second browser window on the same device.
- Printed product label sheets.
- A short guide listing what was tested and how to set a printer to open the drawer.

**This does not finish PRD §21.** Network scanners, RFID readers, direct drawer and terminal control, connection status and dedicated label printers need approach B or C once real devices are chosen.

## Testing

Test-first. Required: no double charge after a lost reply; split payments that must equal the total; gift card and credit that cannot go below zero; expected cash matching hand-worked examples, including offline sales that arrive late; a return that cannot exceed the sale or its payments, including two at once; refund amounts matching shared examples with discounts and taxes; and a browser test for each stage.

## Decisions to check

These are my proposals, not things you asked for.

1. Offline stays cash only, even if the shop's card machine has its own connection.
2. There are no returns without finding the original sale.
3. Wallet and store credit are a single balance.
4. Selling needs an open shift by default.
