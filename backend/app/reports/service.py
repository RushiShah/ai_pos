"""The fixed catalogue of reports. Each returns columns, rows and totals; money stays Decimal until the edge."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.catalog.models import Brand, BundleComponent, Category, Product
from app.core.context import Ctx
from app.core.errors import AppError
from app.core.model import now
from app.customers import service as customers
from app.customers.models import Customer
from app.finance import service as finance
from app.finance.models import Expense, ExpenseCategory
from app.org.models import Branch, Register, Warehouse
from app.payments import service as payments
from app.payments.models import Payment, Refund
from app.purchasing import router as purchasing
from app.purchasing.models import (GoodsReceipt, PurchaseOrder, PurchaseReturn, Supplier, SupplierInvoice, SupplierPayment)
from app.reports import costs, facts
from app.returns.models import Return, ReturnLine
from app.sales.models import Sale
from app.shifts import service as shifts
from app.shifts.models import Shift
from app.stock import operations
from app.stock.models import StockMovement
from app.users.models import User

ZERO = Decimal(0)
GROUPS = ("day", "week", "month", "hour", "branch", "register", "cashier", "seller", "channel", "product", "category",
          "brand")
TIME = ("day", "week", "month", "hour")


@dataclass
class Query:
    db: Session
    ctx: Ctx
    start: date
    end: date
    branches: set | None  # None means all of them
    group: str = "day"
    then: str = ""  # a second grouping
    dim: str = ""  # drill-down: only facts where this dimension has this value
    value: str = ""
    loaded: dict | None = None  # shared by queries in one request, so a period is read once

    def facts(self, with_costs=False) -> list[dict]:
        key = (self.start, self.end, None if self.branches is None else frozenset(self.branches))
        rows = None if self.loaded is None else self.loaded.get(key)
        if rows is None:
            rows = facts.load(self.db, self.ctx.tenant_id, self.start, self.end, self.branches)
            if self.loaded is not None:
                self.loaded[key] = rows
        if self.loaded is not None:
            rows = [dict(f) for f in rows]  # costs are written into the rows
        if self.dim:
            rows = [f for f in rows if f.get(self.dim) == self.value]
        return costs.add(self.db, rows) if with_costs else rows

    def span(self):
        return finance.span(self.db, self.ctx.tenant_id, self.start, self.end)

    def mine(self, column):
        """A branch condition, or nothing to add."""
        return [] if self.branches is None else [column.in_(self.branches)]


@dataclass(frozen=True)
class Report:
    title: str
    description: str
    run: callable
    needs: tuple = ()  # permissions beyond reports.view
    whole_business: bool = False  # cannot be cut down to a branch
    grouped: bool = False


def names(db: Session, dimension: str) -> dict:
    if dimension in ("cashier", "seller"):
        model = User
    else:
        model = {"branch": Branch, "register": Register, "product": Product, "category": Category, "brand": Brand,
                 "customer": Customer}.get(dimension)
    return {str(i): n for i, n in db.execute(select(model.id, model.name))} if model else {}


def table(columns: str, rows: list[dict], total: bool = True) -> dict:
    """`columns` is "key:Label:kind, ..." with kind text, money, number or date."""
    spec = [c.strip().split(":") for c in columns.split(",")]
    out = {"columns": [{"key": k, "label": label, "kind": kind} for k, label, kind in spec], "rows": rows, "totals": {}}
    if total:
        out["totals"] = {k: sum((r.get(k) or ZERO for r in rows), ZERO) for k, _, kind in spec
                         if kind in ("money", "number") and not k.startswith("avg")}
    return out


def sales(q: Query) -> dict:
    dimensions = [q.group] + ([q.then] if q.then else [])
    if any(d not in GROUPS for d in dimensions):
        raise AppError(422, "validation_error", "Choose how to group from the list")
    labels = [names(q.db, d) for d in dimensions]
    groups: dict = {}
    for f in q.facts():
        key = tuple(f[d] for d in dimensions)
        g = groups.setdefault(key, {"sales": set(), **{m: ZERO for m in facts.MEASURES}})
        if f["kind"] == "sale":
            g["sales"].add(f["sale_id"])
        for m in facts.MEASURES:
            g[m] += f[m]
    rows = []
    for key, g in groups.items():
        shown = [labels[i].get(k, k or "None") for i, k in enumerate(key)]
        row = {"group": shown[0], "transactions": Decimal(len(g["sales"])), "quantity": g["quantity"],
               "gross": g["gross"], "discounts": g["discounts"], "returns": g["returns"],
               "net": g["net"] - g["return_net"], "tax": g["tax"], "total": g["total"],
               "drill": {"dim": q.group, "value": key[0]}}
        if q.then:
            row["then"] = shown[1]
        rows.append(row)
    rows.sort(key=(lambda r: r["drill"]["value"]) if q.group in TIME else (lambda r: (-r["total"], r["group"])))
    heading = q.group.capitalize()
    second = f"then:{q.then.capitalize()}:text," if q.then else ""
    return table(f"group:{heading}:text, {second} transactions:Sales:number, quantity:Items:number, gross:Gross:money,"
                 " discounts:Discounts:money, returns:Returns:money, net:Net before tax:money, tax:Tax:money,"
                 " total:Sales total:money", rows)


def transactions(q: Query) -> dict:
    """The sales behind a figure."""
    matched: dict = {}
    for f in q.facts():
        if f["kind"] == "sale":
            matched[f["source"]] = matched.get(f["source"], ZERO) + f["total"]
    who = names(q.db, "cashier")
    rows = [{"number": s.number, "sold_at": s.sold_at, "cashier": who.get(str(s.cashier_id)), "total": matched[s.id],
             "sale_id": s.id}
            for s in q.db.scalars(select(Sale).where(Sale.id.in_(matched)).order_by(Sale.sold_at))]
    return table("number:Receipt:text, sold_at:Sold:date, cashier:Cashier:text, total:Total:money", rows)


def margin(q: Query) -> dict:
    groups: dict = {}
    for f in q.facts(with_costs=True):
        g = groups.setdefault(f["product"], {"name": f["name"], "quantity": ZERO, "revenue": ZERO, "cost": ZERO})
        g["quantity"] += f["quantity"]
        g["revenue"] += f["net"] - f["return_net"]
        g["cost"] += f["cost"]
    rows = [{**g, "profit": g["revenue"] - g["cost"]} for g in groups.values()]
    for r in rows:
        r["margin_percent"] = f"{r['profit'] * 100 / r['revenue']:.1f}" if r["revenue"] else ""
    rows.sort(key=lambda r: -r["profit"])
    return table("name:Product:text, quantity:Items:number, revenue:Net sales:money, cost:Cost (estimate):money,"
                 " profit:Profit (estimate):money, margin_percent:Margin %:text", rows)


def by_method(q: Query) -> dict:
    low, high = q.span()
    groups: dict = {}

    def add(model, columns):
        rows = q.db.execute(select(model.method, *[func.sum(c) for c in columns], func.count())
                            .where(model.created_at >= low, model.created_at < high, *q.mine(model.branch_id))
                            .group_by(model.method))
        return rows.all()

    def row(method):
        return groups.setdefault(method, {"method": payments.NAMES.get(method, method), "count": ZERO,
                                          "received": ZERO, "refunded": ZERO, "fees": ZERO})

    for method, amount, fee, count in add(Payment, (Payment.amount, Payment.fee)):
        r = row(method)
        r["received"], r["fees"], r["count"] = amount, fee, Decimal(count)
    for method, amount, _ in add(Refund, (Refund.amount,)):
        row(method)["refunded"] = amount
    rows = [{**r, "kept": r["received"] - r["refunded"] - r["fees"]} for r in groups.values()]
    return table("method:Method:text, count:Payments:number, received:Received:money, refunded:Refunded:money,"
                 " fees:Fees:money, kept:Net of fees:money", sorted(rows, key=lambda r: r["method"]))


def returned(q: Query) -> dict:
    low, high = q.span()
    rows = [{"number": note.number, "at": note.created_at, "name": line.name, "quantity": line.quantity,
             "amount": line.amount, "reason": note.reason}
            for line, note in q.db.execute(
                select(ReturnLine, Return).join(Return, Return.id == ReturnLine.return_id)
                .where(Return.created_at >= low, Return.created_at < high, *q.mine(Return.branch_id))
                .order_by(Return.sequence))]
    return table("number:Credit note:text, at:When:date, name:Product:text, quantity:Quantity:number,"
                 " amount:Value:money, reason:Reason:text", rows)


def discounts(q: Query) -> dict:
    low, high = q.span()
    who = names(q.db, "cashier")
    groups: dict = {}

    def add(kind, name, amount):
        g = groups.setdefault((kind, name), {"kind": kind, "name": name, "times": ZERO, "amount": ZERO})
        g["times"] += 1
        g["amount"] += amount

    for s in q.db.scalars(select(Sale).where(Sale.sold_at >= low, Sale.sold_at < high, *q.mine(Sale.branch_id))):
        data = s.payload
        offered = ZERO
        for p in data.get("promotions", []):
            add("Offer", p["name"], Decimal(p["amount"]))
            offered += Decimal(p["amount"])
        by_hand = sum((Decimal(l.get("discount", "0")) for l in data["lines"]),
                      Decimal(data.get("order_discount", "0"))) - offered
        if by_hand > 0:
            add("By hand", who.get(str(s.cashier_id), ""), by_hand)
    return table("kind:Kind:text, name:Offer or cashier:text, times:Times:number, amount:Given away:money",
                 sorted(groups.values(), key=lambda r: -r["amount"]))


def stock_value(q: Query) -> dict:
    data = operations.valuation(q.ctx, q.db)
    rows = [{**r, "quantity": Decimal(r["quantity"]), "value": Decimal(r["value"])} for r in data["rows"]]
    return table("name:Product:text, sku:SKU:text, quantity:On hand:number, value:Value:money,"
                 " age_days:Days since received:text", rows)


def stock_movements(q: Query) -> dict:
    low, high = q.span()
    mine = operations.warehouses(q.db, q.ctx)
    if q.branches is not None:
        mine &= set(q.db.scalars(select(Warehouse.id).where(Warehouse.branch_id.in_(q.branches))))
    found = q.db.execute(
        select(Product.name, StockMovement.kind, func.sum(StockMovement.quantity), func.count())
        .join(Product, Product.id == StockMovement.product_id)
        .where(StockMovement.created_at >= low, StockMovement.created_at < high, StockMovement.warehouse_id.in_(mine))
        .group_by(Product.name, StockMovement.kind).order_by(Product.name, StockMovement.kind))
    rows = [{"name": n, "kind": k, "quantity": v, "count": Decimal(c)} for n, k, v, c in found]
    return table("name:Product:text, kind:Movement:text, quantity:Net quantity:number, count:Entries:number", rows,
                 total=False)


def low_stock(q: Query) -> dict:
    rows = operations.suggestions(q.ctx, q.db)
    return table("name:Product:text, warehouse:Warehouse:text, available:Available:text, incoming:On order:text,"
                 " reorder_point:Reorder at:text, suggested:Suggested order:text", rows, total=False)


def expiry(q: Query) -> dict:
    rows = operations.batches(q.ctx, q.db, expiring_days=90)
    rows = [{**r, "state": "Expired" if r["expired"] else "Expiring"} for r in rows]
    return table("name:Product:text, code:Batch:text, expiry:Expires:date, on_hand:On hand:text, state:State:text",
                 rows, total=False)


def purchases(q: Query) -> dict:
    low, high = q.span()
    groups = {s.id: {"supplier": s.name, "received": ZERO, "invoiced": ZERO, "paid": ZERO, "sent_back": ZERO}
              for s in q.db.scalars(select(Supplier).order_by(Supplier.name))}
    for g in q.db.scalars(select(GoodsReceipt).where(GoodsReceipt.created_at >= low, GoodsReceipt.created_at < high)):
        groups[g.supplier_id]["received"] += sum(
            (Decimal(l["quantity"]) * Decimal(l["unit_cost"]) for l in g.lines), ZERO)
    for i in q.db.scalars(select(SupplierInvoice).where(SupplierInvoice.invoice_date >= q.start,
                                                        SupplierInvoice.invoice_date <= q.end)):
        groups[i.supplier_id]["invoiced"] += i.total
    for p in q.db.scalars(select(SupplierPayment).where(SupplierPayment.paid_on >= q.start,
                                                        SupplierPayment.paid_on <= q.end)):
        groups[p.supplier_id]["paid"] += p.amount
    for r in q.db.scalars(select(PurchaseReturn).where(PurchaseReturn.created_at >= low,
                                                       PurchaseReturn.created_at < high)):
        groups[r.supplier_id]["sent_back"] += r.total
    rows = [g for g in groups.values() if any(g[k] for k in ("received", "invoiced", "paid", "sent_back"))]
    return table("supplier:Supplier:text, received:Goods received:money, invoiced:Invoiced:money, paid:Paid:money,"
                 " sent_back:Returned:money", rows)


def customer_value(q: Query) -> dict:
    """Customers who bought in the period, with everything they have ever spent."""
    low, high = q.span()
    seen = {}
    for id, last in q.db.execute(select(Sale.customer_id, func.max(Sale.sold_at))
                                 .where(Sale.customer_id.is_not(None), Sale.sold_at >= low, Sale.sold_at < high,
                                        *q.mine(Sale.branch_id)).group_by(Sale.customer_id)):
        customer = customers.resolve(q.db, id)
        seen[customer.id] = (customer, max(last, seen.get(customer.id, (None, last))[1]))
    rows = []
    for customer, last in seen.values():
        visits = q.db.scalar(select(func.count(Sale.id)).where(
            Sale.customer_id.in_(customers.family(q.db, customer.id))))
        rows.append({"name": customer.name, "visits": Decimal(visits), "spent": customers.spent(q.db, customer.id),
                     "last": last, "repeat": "Yes" if visits > 1 else "No"})
    return table("name:Customer:text, visits:Visits:number, spent:Lifetime value:money, last:Last bought:date,"
                 " repeat:Repeat:text", sorted(rows, key=lambda r: -r["spent"]))


BUCKETS = ("current", "d60", "d90", "older")
AGE_COLUMNS = " current:0-30 days:money, d60:31-60:money, d90:61-90:money, older:Over 90:money, total:Owed:money"


def _bucket(row: dict, days: int, amount: Decimal) -> None:
    row[BUCKETS[0 if days <= 30 else 1 if days <= 60 else 2 if days <= 90 else 3]] += amount
    row["total"] += amount


def _blank(name: str) -> dict:
    return {"name": name, **{b: ZERO for b in BUCKETS}, "total": ZERO}


def receivables(q: Query) -> dict:
    owing = q.db.scalars(select(Sale).where(payments.unpaid(), Sale.sold_at < q.span()[1],
                                            *q.mine(Sale.branch_id))).all()
    covered = payments.covered_by_sale(q.db, [s.id for s in owing])
    groups: dict = {}
    for s in owing:
        customer = s.customer_id and customers.resolve(q.db, s.customer_id)
        row = groups.setdefault(customer and customer.id, _blank(customer.name if customer else "No customer named"))
        _bucket(row, (q.end - s.sold_at.date()).days, max(s.total - covered[s.id], ZERO))
    return table("name:Customer:text," + AGE_COLUMNS, sorted(groups.values(), key=lambda r: -r["total"]))


def payables(q: Query) -> dict:
    """Unpaid supplier invoices by days past due; payments and returns settle the oldest first."""
    rows = []
    for supplier in q.db.scalars(select(Supplier).order_by(Supplier.name)):
        credit = sum((q.db.scalar(select(func.coalesce(func.sum(column), 0)).where(model.supplier_id == supplier.id))
                      for model, column in ((SupplierPayment, SupplierPayment.amount),
                                            (PurchaseReturn, PurchaseReturn.total))), ZERO)
        row = _blank(supplier.name)
        for due, total in q.db.execute(select(SupplierInvoice.due_date, SupplierInvoice.total).where(
                SupplierInvoice.supplier_id == supplier.id, SupplierInvoice.status.in_(("matched", "approved")))
                .order_by(SupplierInvoice.due_date)):
            used = min(credit, total)
            credit -= used
            if total - used:
                _bucket(row, (q.end - due).days, total - used)
        if row["total"]:
            rows.append(row)
    return table("name:Supplier:text," + AGE_COLUMNS, rows)


def _expenses(q: Query) -> list:
    return q.db.execute(select(Expense, ExpenseCategory.name).join(ExpenseCategory,
                        ExpenseCategory.id == Expense.category_id)
                        .where(Expense.spent_on >= q.start, Expense.spent_on <= q.end, *q.mine(Expense.branch_id))).all()


def expense_summary(q: Query) -> dict:
    groups: dict = {}
    for e, name in _expenses(q):
        g = groups.setdefault(name, {"category": name, "entries": ZERO, "tax": ZERO, "amount": ZERO})
        g["entries"] += 1
        g["tax"] += e.tax_amount
        g["amount"] += e.amount
    return table("category:Category:text, entries:Entries:number, tax:Tax:money, amount:Amount:money",
                 sorted(groups.values(), key=lambda r: r["category"]))


def tax_summary(q: Query) -> dict:
    low, high = q.span()
    groups: dict = {}

    def row(name):
        return groups.setdefault(name, {"name": name, "collected": ZERO, "returned": ZERO, "recoverable": ZERO})

    for s in q.db.scalars(select(Sale).where(Sale.sold_at >= low, Sale.sold_at < high, *q.mine(Sale.branch_id))):
        for name, value in s.payload["totals"]["taxes"].items():
            row(name)["collected"] += Decimal(value)
    for note in q.db.scalars(select(Return).where(Return.created_at >= low, Return.created_at < high,
                                                  *q.mine(Return.branch_id))):
        sale = q.db.get(Sale, note.sale_id)
        for name, value in sale.payload["totals"]["taxes"].items():
            if sale.total:
                places = Decimal(1).scaleb(-sale.payload["options"]["minor_units"])
                row(name)["returned"] += (Decimal(value) * note.total / sale.total).quantize(places)
    input_tax = sum((e.tax_amount for e, _ in _expenses(q)), ZERO)
    if input_tax:
        row("Tax on expenses")["recoverable"] = input_tax
    rows = [{**g, "due": g["collected"] - g["returned"] - g["recoverable"]} for g in groups.values()]
    return table("name:Tax:text, collected:Collected:money, returned:Given back:money, recoverable:Recoverable:money,"
                 " due:Net due:money", sorted(rows, key=lambda r: r["name"]))


def shift_report(q: Query) -> dict:
    low, high = q.span()
    rows = []
    for shift in q.db.scalars(select(Shift).where(Shift.opened_at >= low, Shift.opened_at < high,
                                                  *q.mine(Shift.branch_id)).order_by(Shift.opened_at)):
        s = shifts.summary(q.db, shift)
        rows.append({"register": s["register"], "opened_at": shift.opened_at, "closed_at": shift.closed_at,
                     "opened_by": s["opened_by"], **{k: None if s.get(k) is None else Decimal(s[k])
                                                     for k in ("expected", "counted", "difference")}})
    return table("register:Register:text, opened_at:Opened:date, closed_at:Closed:date, opened_by:By:text,"
                 " expected:Expected cash:money, counted:Counted:money, difference:Difference:money", rows)


def profit_loss(q: Query) -> dict:
    sold = back = cost = ZERO
    for f in q.facts(with_costs=True):
        sold += f["net"]
        back += f["return_net"]
        cost += f["cost"]
    spending: dict = {}
    for e, name in _expenses(q):
        spending[name] = spending.get(name, ZERO) + e.amount - e.tax_amount
    gross = sold - back - cost
    lines = [("Sales", sold), ("Returns", -back), ("Net sales", sold - back), ("Cost of goods sold", -cost),
             ("Gross profit", gross), *[(f"Expense: {n}", -v) for n, v in sorted(spending.items())],
             ("Net profit", gross - sum(spending.values(), ZERO))]
    return table("line:Line:text, amount:Amount:money", [{"line": n, "amount": v} for n, v in lines], total=False)


def menu_margin(q: Query) -> dict:
    """Dishes made from ingredients, at today's ingredient costs."""
    parts = {}
    for c in q.db.scalars(select(BundleComponent).order_by(BundleComponent.id)):
        parts.setdefault(c.bundle_id, []).append(c)
    rows = []
    for dish in q.db.scalars(select(Product).where(Product.id.in_(parts), Product.archived_at.is_(None))
                             .order_by(Product.name)):
        cost = sum((c.quantity * (q.db.get(Product, c.product_id).cost or ZERO) for c in parts[dish.id]
                    if c.group_name is None), ZERO)
        percent = ((dish.price - cost) * 100 / dish.price).quantize(Decimal(1)) if dish.price else ZERO
        rows.append({"name": dish.name, "price": dish.price, "cost": cost, "margin": dish.price - cost,
                     "percent": percent})
    return table("name:Dish:text, price:Price:money, cost:Ingredient cost:money, margin:Margin:money,"
                 " percent:Margin %:number", rows, total=False)


AGES = (("d30", 30), ("d60", 60), ("d90", 90), ("older", None))


def stock_ageing(q: Query) -> dict:
    """What is on hand today, taken to be the newest stock received: first in, first out."""
    rows_for = select(StockMovement.product_id, StockMovement.warehouse_id, StockMovement.quantity,
                      StockMovement.created_at).join(Warehouse, Warehouse.id == StockMovement.warehouse_id) \
        .where(*q.mine(Warehouse.branch_id)).order_by(StockMovement.created_at.desc())
    held: dict = {}
    arrivals: dict = {}
    for product_id, warehouse_id, quantity, at in q.db.execute(rows_for):
        key = (product_id, warehouse_id)
        held[key] = held.get(key, ZERO) + quantity
        if quantity > 0:
            arrivals.setdefault(key, []).append((quantity, at))
    today = now()
    groups: dict = {}
    for key, left in held.items():
        if left <= 0:
            continue
        row = groups.setdefault(key[0], {**{name: ZERO for name, _ in AGES}, "quantity": ZERO})
        row["quantity"] += left
        for quantity, at in arrivals.get(key, []):
            used = min(left, quantity)
            age = (today - at).days
            row[next(name for name, days in AGES if days is None or age <= days)] += used
            left -= used
            if not left:
                break
        row["older"] += left
    names_by_id = dict(q.db.execute(select(Product.id, Product.name).where(Product.id.in_(groups))).all())
    rows = sorted(({"name": names_by_id[p], **g} for p, g in groups.items()), key=lambda r: r["name"])
    return table("name:Product:text, d30:0-30 days:number, d60:31-60 days:number, d90:61-90 days:number,"
                 " older:Over 90 days:number, quantity:On hand:number", rows)


def supplier_performance(q: Query) -> dict:
    """All orders to date; "late" means past the expected date and not fully received."""
    rows = []
    for supplier in q.db.scalars(select(Supplier).order_by(Supplier.name)):
        figures = purchasing.performance(q.db, supplier.id)
        if figures["orders"]:
            late = q.db.scalar(select(func.count(PurchaseOrder.id)).where(
                PurchaseOrder.supplier_id == supplier.id, PurchaseOrder.status.in_(purchasing.OPEN),
                PurchaseOrder.expected_on < date.today()))
            rows.append({"name": supplier.name, "overdue": Decimal(late),
                         **{k: None if v is None else Decimal(v) for k, v in figures.items()}})
    return table("name:Supplier:text, orders:Orders:number, fill_percent:Received %:number,"
                 " lead_days:Days to deliver:number, on_time_percent:On time %:number, overdue:Late now:number",
                 rows, total=False)


REPORTS = {
    "stock_ageing": Report("Stock ageing", "How long the stock on hand has been held.", stock_ageing,
                           ("inventory.view",)),
    "supplier_performance": Report("Supplier performance", "Delivery record of each supplier, and what is late.",
                                   supplier_performance, ("purchasing.view",), True),
    "menu_margin": Report("Menu margin", "Price of each dish against the cost of its ingredients.", menu_margin,
                          ("costs.view",), True),
    "sales": Report("Sales", "Sales and returns grouped any way you choose.", sales, grouped=True),
    "transactions": Report("Sales list", "Each sale behind the figures.", transactions),
    "margin": Report("Margin by product", "Net sales less the cost of the goods, an estimate from recorded costs.",
                     margin, ("costs.view",)),
    "payments": Report("Payment methods", "Money received, refunded and fees by method.", by_method),
    "returns": Report("Returns", "What came back and why.", returned),
    "discounts": Report("Discounts and offers", "What offers and manual discounts gave away.", discounts),
    "stock_value": Report("Stock on hand and value", "What is held now and what it cost.", stock_value,
                          ("costs.view", "inventory.view")),
    "stock_movements": Report("Stock movements", "Net movement by product and kind.", stock_movements,
                              ("inventory.view",)),
    "low_stock": Report("Low stock", "Products at or below their reorder point.", low_stock, ("inventory.view",)),
    "expiry": Report("Expiry", "Batches expired or expiring within 90 days.", expiry, ("inventory.view",)),
    "purchases": Report("Purchases by supplier", "Received, invoiced, paid and returned.", purchases,
                        ("purchasing.view",), True),
    "customers": Report("Customer value", "Who bought, how often, and their lifetime value.", customer_value,
                        ("customers.view",), True),
    "receivables": Report("Receivables ageing", "What customers owe, by age of the sale.", receivables,
                          ("customers.view",)),
    "payables": Report("Payables ageing", "What suppliers are owed, by days past due.", payables,
                       ("purchasing.view",), True),
    "expenses": Report("Expenses", "Spending by category.", expense_summary, ("expenses.view",)),
    "tax": Report("Tax summary", "Tax collected, given back and recoverable. Check against your tax rules.",
                  tax_summary),
    "shifts": Report("Shifts and cash", "Expected and counted cash per shift.", shift_report, ("shifts.approve",)),
    "profit_loss": Report("Profit and loss", "Net sales less cost of goods and expenses. An estimate, not accounts.",
                          profit_loss, ("costs.view", "expenses.view")),
}


def allowed(db: Session, ctx: Ctx, report: Report, permission: str = "reports.view") -> set | None:
    """The branches the user may see this report for, or a refusal."""
    branches = access.allowed_ids(db, ctx, permission, "branch")
    for needed in report.needs:
        other = access.allowed_ids(db, ctx, needed, "branch")
        if other is not None:
            branches = other if branches is None else branches & other
    if branches is not None and (not branches or report.whole_business):
        raise AppError(403, "forbidden", "You do not have permission to see this report")
    return branches


def previous(start: date, end: date) -> tuple[date, date]:
    """The period of the same length just before."""
    return start - (end - start) - timedelta(days=1), start - timedelta(days=1)
