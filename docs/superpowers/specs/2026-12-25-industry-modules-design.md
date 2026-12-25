# Industry modules (PRD section 16)

## Intent
Turn on the eight industry modules of the PRD for a business that needs them, without a second way of selling,
taking money or moving stock.

## Approaches
1. **Each module has its own checkout.** Fits each trade closely, but copies tax, discounts, payments, stock,
   commission and offline rules several times over.
2. **Modules prepare a bill; the till collects it (picked).** A table, appointment, repair job or membership
   renewal produces an open sales order. The till already loads orders, honours their prices, takes deposits and
   records the sale. Modules learn that a bill was paid from the order turning into a sale.
3. **Modules as separate services.** Too much machinery for one product.

## Choices made
- Module screens (tables, kitchen, calendar, repairs, members) need a connection. Selling at the till stays offline.
- Recipes are kits: the ingredients leave stock when the dish is sold.
- A modifier option is a product, so it has a price, tax and its own stock or recipe.
- Packages are counted from what the customer has bought, not from a second ledger.
- Membership renewals raise a bill and send a simulated reminder. There is no card-on-file charging.
- A no-show or late cancellation turns the bill into a fee equal to the deposit.
- Recall moves a batch to quarantine and stops it being picked. A restricted item sold without a check is
  recorded and flagged, never refused. No claim of compliance with any country's pharmacy law.
- Scale, door access and delivery partner are simulated.
- "Hospitality" has no requirements in section 16, so it stays unavailable.
- Existing permissions are reused: selling (`sales.*`), kitchen (`kitchen.*`), setup (`settings.edit`).
- Self-checkout and a wholesale customer portal are "later capabilities" in the PRD and are not built.

## Parts
| Stage | Contents |
|---|---|
| 6A | Shared bill helper; restaurant: tables, reservations, modifiers, stations, tickets, split, merge, transfer, kitchen screen, service charge, menu margin |
| 6B | Appointments, resources, recurring, packages; memberships, check-in, classes; repair jobs; reminders |
| 6C | Retail: scale barcodes, shelf labels. Pharmacy: recall, restricted items, register. Wholesale: minimum order, terms, statements, orders with part delivery, import |
