"""Which offers a basket earns, as discounts on its lines. Pure; the till repeats it, checked by
shared/promotion-examples.json."""
from datetime import datetime
from decimal import Decimal
from fractions import Fraction

from app.tax.engine import MODES, ZERO, _round, share


def _instant(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _listed(wanted: list, value) -> bool:
    return not wanted or (value is not None and str(value) in [str(w) for w in wanted])


def _running(p: dict, ctx: dict) -> bool:
    at = _instant(ctx["at"])
    if p.get("remaining") == 0:
        return False
    if p.get("starts_at") and at < _instant(p["starts_at"]):
        return False
    if p.get("ends_at") and at >= _instant(p["ends_at"]):
        return False
    if p.get("weekdays") and ctx["weekday"] not in p["weekdays"]:
        return False
    if p.get("time_from") and ctx["time"] < p["time_from"]:
        return False
    if p.get("time_to") and ctx["time"] >= p["time_to"]:
        return False
    if p.get("code") and p["code"].upper() not in [c.upper() for c in ctx["codes"]]:
        return False
    return (_listed(p["branch_ids"], ctx["branch_id"]) and _listed(p["channels"], ctx["channel"])
            and _listed(p["customer_groups"], ctx["customer_group"]))


def _matches(p: dict, line: dict) -> bool:
    products, categories = p["product_ids"], p["category_ids"]
    if not products and not categories:
        return True
    return (str(line["product_id"]) in [str(i) for i in products]
            or (line.get("category_id") is not None and str(line["category_id"]) in [str(i) for i in categories]))


def apply(lines: list[dict], promotions: list[dict], ctx: dict) -> list[dict]:
    """[{line, id, name, amount}] in the order the offers were applied."""
    unit = Decimal(1).scaleb(-ctx["minor_units"])
    mode = MODES[ctx["rounding"]]

    def money(value) -> Decimal:
        return _round(Fraction(value), unit, mode)

    quantity = [Decimal(str(line["quantity"])) for line in lines]
    price = [Decimal(str(line["unit_price"])) for line in lines]
    left = [max(money(q * p) - money(Decimal(str(line.get("discount", 0)))), ZERO)
            for line, q, p in zip(lines, quantity, price)]
    order_total = sum(left, ZERO)
    offered, locked = set(), set()
    out = []

    for promo in sorted(promotions, key=lambda p: (p["priority"], str(p["id"]))):
        if not _running(promo, ctx) or order_total < Decimal(str(promo.get("min_total") or 0)):
            continue
        rows = [i for i, line in enumerate(lines) if not line.get("override") and i not in locked and left[i] > 0
                and (promo["stackable"] or i not in offered) and _matches(promo, line)]
        if not rows or sum((quantity[i] for i in rows), ZERO) < Decimal(str(promo.get("min_quantity") or 0)):
            continue
        value = Decimal(str(promo["value"]))
        off: dict[int, Decimal] = {}
        kind = promo["kind"]
        if kind == "percent":
            off = {i: money(Fraction(left[i]) * Fraction(value) / 100) for i in rows}
        elif kind == "amount" and promo.get("apply_to") != "order":
            off = {i: money(value * quantity[i]) for i in rows}
        elif kind == "amount":
            total = min(money(value), sum((left[i] for i in rows), ZERO))
            off = dict(zip(rows, share(total, [left[i] for i in rows], unit)))
        elif kind == "buy_get":
            units = {i: int(quantity[i]) for i in rows}
            free = sum(units.values()) // (promo["buy"] + promo["get"]) * promo["get"]
            for i in sorted(rows, key=lambda i: (price[i], i)):
                taken = min(free, units[i])
                if taken:
                    off[i] = money(Fraction(taken) * Fraction(price[i]) * Fraction(value) / 100)
                    free -= taken
        elif kind == "bundle":
            wanted = [str(i) for i in promo["product_ids"]]
            of = {w: [i for i in rows if str(lines[i]["product_id"]) == w] for w in wanted}
            sets = min((int(sum((quantity[i] for i in of[w]), ZERO)) for w in wanted), default=0)
            normal: dict[int, Decimal] = {}
            for w in wanted:
                need = Decimal(sets)
                for i in of[w]:
                    taken = min(need, quantity[i])
                    if taken > 0:
                        normal[i] = money(taken * price[i])
                        need -= taken
            saved = sum(normal.values(), ZERO) - money(sets * value)
            if sets and saved > 0:
                order = sorted(normal)
                off = dict(zip(order, share(saved, [normal[i] for i in order], unit)))
        for i in sorted(off):
            amount = min(off[i], left[i])
            if amount <= 0:
                continue
            left[i] -= amount
            offered.add(i)
            if not promo["stackable"]:
                locked.add(i)
            out.append({"line": i, "id": str(promo["id"]), "name": promo["name"], "amount": amount.quantize(unit)})
    return out
