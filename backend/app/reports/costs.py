"""What the goods in each sale or return fact cost, from the stock movements they caused."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.stock.models import StockMovement

ZERO = Decimal(0)


def add(db: Session, facts: list[dict]) -> list[dict]:
    sources = {f["source"] for f in facts}
    moved: dict = {}  # source -> product -> cost that left (positive) or came back (negative)
    if sources:
        for source, product, quantity, unit in db.execute(select(
                StockMovement.source_id, StockMovement.product_id, StockMovement.quantity, StockMovement.unit_cost)
                .where(StockMovement.source_id.in_(sources))):
            by = moved.setdefault(source, {})
            by[str(product)] = by.get(str(product), ZERO) - quantity * (unit or ZERO)
    grouped: dict = {}
    for f in facts:
        grouped.setdefault(f["source"], []).append(f)
    for source, own in grouped.items():
        costs = dict(moved.get(source, {}))
        unmatched = []
        for product in {f["product"] for f in own}:
            lines = [f for f in own if f["product"] == product]
            total = sum((abs(f["quantity"]) for f in lines), ZERO)
            if product in costs and total:
                cost = costs.pop(product)
                for f in lines:
                    f["cost"] = cost * abs(f["quantity"]) / total
            else:
                unmatched += lines
        # bundles move their parts, not themselves
        for f in unmatched or own:
            f["cost"] += sum(costs.values(), ZERO) / len(unmatched or own)
    return facts
