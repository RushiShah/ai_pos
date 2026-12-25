"""Sale and return lines as rows of numbers, the one source every sales figure is added up from."""
from datetime import date
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.finance import service as finance
from app.org.models import Branch
from app.returns import service as returns
from app.returns.models import Return, ReturnLine
from app.sales.models import Sale
from app.tax.engine import calculate

ZERO = Decimal(0)
MEASURES = ("quantity", "gross", "discounts", "net", "tax", "total", "returns", "return_net", "cost")


def _lines(sale: Sale) -> list[tuple]:
    """(quantity, gross, discount, net, tax, total) for each line."""
    data, options = sale.payload, sale.payload["options"]
    try:
        lines = calculate(data["lines"], inclusive=options["inclusive"], rounding=options["rounding"],
                          level=options["level"], minor_units=options["minor_units"],
                          order_discount=Decimal(data.get("order_discount", "0"))).lines
        totals = returns.shares(sale, [line.gross for line in lines])
    except Exception:  # a flagged sale whose figures do not add up is still money taken
        first = (Decimal(data["lines"][0]["quantity"]), sale.total, ZERO, sale.total, ZERO, sale.total)
        return [first] + [(Decimal(l["quantity"]), ZERO, ZERO, ZERO, ZERO, ZERO) for l in data["lines"][1:]]
    out = []
    for raw, line, total in zip(data["lines"], lines, totals):
        quantity = Decimal(raw["quantity"])
        gross = (quantity * Decimal(raw["unit_price"])).quantize(Decimal("0.0001"))
        amount = line.gross if options["inclusive"] else line.net
        tax = line.gross - line.net
        out.append((quantity, gross, gross - amount, total - tax, tax, total))
    return out


def load(db: Session, tenant_id, start: date, end: date, branches: set | None) -> list[dict]:
    """One fact per sale line sold, and one per line returned, on local days start to end."""
    low, high = finance.span(db, tenant_id, start, end)
    zones = {b.id: ZoneInfo(b.timezone) for b in db.scalars(select(Branch))}
    # two columns, not whole products: a large catalogue would otherwise dominate every report
    products = {id: (category, brand) for id, category, brand in
                db.execute(select(Product.id, Product.category_id, Product.brand_id))}

    def dimensions(sale: Sale, raw: dict, at) -> dict:
        local = at.astimezone(zones[sale.branch_id])
        category, brand = products.get(UUID(raw["product_id"]), (None, None))
        day = local.date()
        return {
            "day": day.isoformat(), "week": f"{day.isocalendar().year}-W{day.isocalendar().week:02d}",
            "month": f"{day:%Y-%m}", "hour": f"{local.hour:02d}:00", "branch": str(sale.branch_id),
            "register": str(sale.register_id), "cashier": str(sale.cashier_id),
            "seller": sale.payload.get("salesperson_id") or str(sale.cashier_id),
            "channel": sale.payload.get("channel", "in_store"), "product": raw["product_id"],
            "category": str(category or ""), "brand": str(brand or ""),
            "customer": str(sale.customer_id or ""), "sale_id": str(sale.id), "name": raw["name"],
        }

    def wanted(branch) -> bool:
        return branches is None or branch in branches

    out = []
    sales = db.scalars(select(Sale).where(Sale.sold_at >= low, Sale.sold_at < high).order_by(Sale.sold_at))
    for sale in sales:
        if not wanted(sale.branch_id):
            continue
        for index, (raw, figures) in enumerate(zip(sale.payload["lines"], _lines(sale))):
            out.append(dimensions(sale, raw, sale.sold_at) | dict(zip(MEASURES, figures)) | {
                "returns": ZERO, "return_net": ZERO, "cost": ZERO, "line": index, "kind": "sale", "source": sale.id})
    rows = db.execute(select(ReturnLine, Return).join(Return, Return.id == ReturnLine.return_id)
                      .where(Return.created_at >= low, Return.created_at < high).order_by(Return.sequence))
    cache: dict = {}
    for line, note in rows:
        if not wanted(note.branch_id):
            continue
        sale = db.get(Sale, note.sale_id)
        figures = cache.setdefault(sale.id, _lines(sale))
        quantity, _, _, net, tax, total = figures[line.line]
        share = line.amount * net / total if total else line.amount
        unit = Decimal(1).scaleb(-sale.payload["options"]["minor_units"])
        net_back = share.quantize(unit)
        out.append(dimensions(sale, sale.payload["lines"][line.line], note.created_at) | {m: ZERO for m in MEASURES} | {
            "quantity": -line.quantity, "returns": line.amount, "return_net": net_back,
            "tax": -(line.amount - net_back), "line": line.line, "kind": "return", "source": note.id})
    return out
