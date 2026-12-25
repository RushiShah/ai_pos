# Sub-project 4 design: inventory and purchasing

Date: 2026-12-25. Parent: [platform design](2026-12-24-platform-design.md). PRD §10, §11.
Choices below were made without an approval round, at the user's request.

## Intent

A business always knows what stock it has, where it is, what it cost, and what to buy next.

## Stage 4A: inventory

- The ledger stays the only source of truth: on hand, batch and cost figures are sums of movements.
- **Reserved** is what open sales orders hold; **incoming** is what approved purchase orders still owe;
  **available** is on hand less reserved.
- **Transfers:** requested, dispatched (leaves the source), received (arrives; shortfalls stay recorded).
- **Counts:** blind by default; variances are reviewed and posted by someone who may approve. The variance
  is fixed when the count is submitted, so later sales do not distort it.
- **Reorder:** reorder point, reorder quantity, safety stock and bin per product and warehouse, with suggestions.
- **Batches and expiry:** stock leaves first-expiry-first-out; expired batches are never picked automatically.
  A batch can be traced to the sales and customers that received it.
- **Serial numbers:** captured at receipt and at sale.
- **Cost:** weighted average is kept on the product; valuation can also be shown first-in-first-out. No LIFO.

## Stage 4B: purchasing

Suppliers with terms and their prices; purchase orders with approval; partial goods receipts; supplier
invoices matched against order and receipt; returns to suppliers; payments and balances; supplier performance.

## Not here

Consignment stock; specific-identification costing beyond serial batches; AI reading of supplier invoices
(sub-project 8).
