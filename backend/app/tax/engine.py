"""Totals and tax for a basket. Pure; the till repeats it, checked by shared/tax-examples.json."""
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

MODES = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN}
ZERO = Decimal(0)


@dataclass(frozen=True)
class Line:
    net: Decimal
    taxes: dict[str, Decimal]
    gross: Decimal


@dataclass(frozen=True)
class Totals:
    lines: list[Line]
    net: Decimal
    taxes: dict[str, Decimal]
    total: Decimal
    rounding: Decimal
    payable: Decimal


def _fractions(components) -> list[tuple[str, Decimal]]:
    """Each tax as a fraction of the untaxed amount; a compound tax also taxes those before it."""
    out, before = [], ZERO
    for c in components:
        fraction = Decimal(c["rate"]) / 100
        if c.get("compound"):
            fraction *= 1 + before
        before += fraction
        out.append((c["name"], fraction))
    return out


def _share(amount: Decimal, weights: list[Decimal], unit: Decimal) -> list[Decimal]:
    """Split an amount in proportion to the weights so the parts add up exactly."""
    total = sum(weights)
    if not total:
        return [ZERO for _ in weights]
    exact = [amount * w / total for w in weights]
    parts = [e.quantize(unit, ROUND_DOWN) for e in exact]
    by_remainder = sorted(range(len(parts)), key=lambda i: (parts[i] - exact[i], i))
    for i in by_remainder[: int((amount - sum(parts)) / unit)]:
        parts[i] += unit
    return parts


def calculate(lines, *, inclusive: bool, rounding: str, level: str, minor_units: int,
              order_discount: Decimal = ZERO, cash_step: Decimal = ZERO) -> Totals:
    unit = Decimal(1).scaleb(-minor_units)
    mode = MODES[rounding]

    def money(value: Decimal) -> Decimal:
        return value.quantize(unit, mode)

    amounts = []
    for line in lines:
        amount = money(Decimal(line["quantity"]) * Decimal(line["unit_price"])) - money(Decimal(line.get("discount", 0)))
        if amount < 0:
            raise ValueError("A discount cannot be larger than its line")
        amounts.append(amount)
    order_discount = money(order_discount)
    if order_discount > sum(amounts):
        raise ValueError("The discount cannot be larger than the sale")
    amounts = [a - d for a, d in zip(amounts, _share(order_discount, amounts, unit))]

    out, exact_taxes = [], {}
    for line, amount in zip(lines, amounts):
        fractions = _fractions(line["components"])
        base = amount / (1 + sum((f for _, f in fractions), ZERO)) if inclusive else amount
        taxes = {}
        for name, fraction in fractions:
            exact_taxes[name] = exact_taxes.get(name, ZERO) + base * fraction
            taxes[name] = taxes.get(name, ZERO) + money(base * fraction)
        tax = sum(taxes.values(), ZERO)
        net, gross = (amount - tax, amount) if inclusive else (amount, amount + tax)
        out.append(Line(net, taxes, gross))

    if level == "total":
        taxes = {name: money(value) for name, value in exact_taxes.items()}
    else:
        taxes = {name: sum((line.taxes.get(name, ZERO) for line in out), ZERO) for name in exact_taxes}
    subtotal = money(sum(amounts, ZERO))
    tax_total = sum(taxes.values(), ZERO)
    net, total = (subtotal - tax_total, subtotal) if inclusive else (subtotal, subtotal + tax_total)
    payable = money((total / cash_step).quantize(Decimal(1), mode) * cash_step) if cash_step else total
    return Totals(out, net, taxes, total, payable - total, payable)
