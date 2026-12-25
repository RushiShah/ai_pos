"""Totals and tax for a basket. Pure; the till repeats it, checked by shared/tax-examples.json."""
from dataclasses import dataclass
from fractions import Fraction
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

MODES = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN}
ZERO = Decimal(0)
ROUND_DOWN = "down"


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


def _round(value: Fraction, unit: Decimal, mode: str) -> Decimal:
    """Round an exact fraction to a multiple of unit. Dividing in Decimal first would lose exact ties."""
    scaled = value / Fraction(unit)
    down, rest = divmod(scaled.numerator, scaled.denominator)
    twice = 2 * rest
    if mode != ROUND_DOWN and (twice > scaled.denominator or
                               (twice == scaled.denominator and (mode == ROUND_HALF_UP or down % 2))):
        down += 1
    return down * unit


def _fractions(components) -> list[tuple[str, Fraction]]:
    """Each tax as a fraction of the untaxed amount; a compound tax also taxes those before it."""
    out, before = [], Fraction(0)
    for c in components:
        fraction = Fraction(Decimal(c["rate"])) / 100
        if c.get("compound"):
            fraction *= 1 + before
        before += fraction
        out.append((c["name"], fraction))
    return out


def share(amount: Decimal, weights: list[Decimal], unit: Decimal) -> list[Decimal]:
    """Split an amount in proportion to the weights so the parts add up exactly."""
    total = sum(weights)
    if not total:
        return [ZERO for _ in weights]
    exact = [Fraction(amount) * Fraction(w) / Fraction(total) for w in weights]
    parts = [_round(e, unit, ROUND_DOWN) for e in exact]
    by_remainder = sorted(range(len(parts)), key=lambda i: (Fraction(parts[i]) - exact[i], i))
    for i in by_remainder[: int((amount - sum(parts)) / unit)]:
        parts[i] += unit
    return parts


def calculate(lines, *, inclusive: bool, rounding: str, level: str, minor_units: int,
              order_discount: Decimal = ZERO, cash_step: Decimal = ZERO) -> Totals:
    unit = Decimal(1).scaleb(-minor_units)
    mode = MODES[rounding]

    def money(value: Decimal | Fraction) -> Decimal:
        return _round(Fraction(value), unit, mode)

    amounts = []
    for line in lines:
        amount = money(Decimal(line["quantity"]) * Decimal(line["unit_price"])) - money(Decimal(line.get("discount", 0)))
        if amount < 0:
            raise ValueError("A discount cannot be larger than its line")
        amounts.append(amount)
    order_discount = money(order_discount)
    if order_discount > sum(amounts):
        raise ValueError("The discount cannot be larger than the sale")
    amounts = [a - d for a, d in zip(amounts, share(order_discount, amounts, unit))]

    out, exact_taxes = [], {}
    for line, amount in zip(lines, amounts):
        fractions = _fractions(line["components"])
        base = Fraction(amount) / (1 + sum((f for _, f in fractions), Fraction(0))) if inclusive else Fraction(amount)
        taxes = {}
        for name, fraction in fractions:
            exact_taxes[name] = exact_taxes.get(name, Fraction(0)) + base * fraction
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
    payable = money(_round(Fraction(total) / Fraction(cash_step), Decimal(1), mode) * cash_step) if cash_step else total
    return Totals(out, net, taxes, total, payable - total, payable)


def for_buyer(components: list, *, exempt: bool, reverse_charge: bool, home: str, region: str) -> list:
    """The taxes this buyer is charged. Under reverse charge they account for the tax themselves. A buyer in another
    state pays one integrated tax in place of the central and state halves."""
    if exempt or reverse_charge:
        return []
    names = {c["name"] for c in components}
    if home and region and home.strip().upper() != region.strip().upper() and names == {"CGST", "SGST"}:
        total = sum((Decimal(c["rate"]) for c in components), ZERO)
        return [{"name": "IGST", "rate": f"{total.normalize():f}", "compound": False}]
    return components
