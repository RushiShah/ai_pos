"""Wording and reading that a person checks before using. The mock writes from fixed patterns."""
import re
from decimal import Decimal

from sqlalchemy import func, select

from app.catalog.models import Category, Product

LINE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[x×]\s*(.+?)\s*@\s*(\d+(?:\.\d+)?)\s*$", re.I | re.M)
NUMBER = re.compile(r"invoice\s*(?:no\.?|number|#)\s*[:#]?\s*([\w/-]+)", re.I)
TOTAL = re.compile(r"^\s*(?:grand\s+)?total\s*[:=]?\s*([\d,]+(?:\.\d+)?)", re.I | re.M)


def description(db, product: Product) -> str:
    category = product.category_id and db.get(Category, product.category_id)
    kind = f" from our {category.name.lower()} range" if category else ""
    return f"{product.name}{kind}. Ask in store or order online."


def category(db, name: str) -> str | None:
    """The category whose products share the most words with this name."""
    words = set(re.findall(r"\w{3,}", name.lower()))
    scores: dict = {}
    for category_name, product_name in db.execute(
            select(Category.name, Product.name).outerjoin(Product, Product.category_id == Category.id)):
        shared = words & set(re.findall(r"\w{3,}", f"{category_name} {product_name or ''}".lower()))
        scores[category_name] = scores.get(category_name, 0) + len(shared)
    best = max(scores, key=scores.get, default=None)
    if best is not None and scores[best]:
        return best
    # a juice is a drink even before any juice has been filed
    if words & {"juice", "soda", "water", "tea", "coffee"}:
        return next((c for c in scores if "drink" in c.lower() or "beverage" in c.lower()), None)
    return None


def invoice(db, text: str) -> dict:
    lines = []
    for quantity, name, cost in LINE.findall(text):
        product = db.scalar(select(Product.id).where(func.lower(Product.name) == name.lower(),
                                                     Product.archived_at.is_(None)))
        lines.append({"name": name, "quantity": quantity, "unit_cost": cost, "product_id": product and str(product)})
    number, total = NUMBER.search(text), TOTAL.search(text)
    added = sum((Decimal(l["quantity"]) * Decimal(l["unit_cost"]) for l in lines), Decimal(0))
    stated = total and total[1].replace(",", "")
    return {"number": number and number[1], "total": stated, "lines": lines,
            "adds_up": bool(stated) and added == Decimal(stated)}


def campaign(business: str, goal: str) -> str:
    return f"{business}: {goal.rstrip('.')}. Visit us or reply to this message. Reply STOP to opt out."


def message(name: str, about: str) -> str:
    return f"Dear {name}, about {about.rstrip('.')}: please get in touch when convenient. Thank you."


def summary(text: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(text.split()))
    return " ".join(sentences[:2])[:400]
