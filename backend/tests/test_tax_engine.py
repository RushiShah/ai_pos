import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.tax.engine import calculate

EXAMPLES = json.loads((Path(__file__).parents[2] / "shared" / "tax-examples.json").read_text())


def run(example):
    options = {"rounding": "half_up", "level": "line", **example["options"]}
    for key in ("order_discount", "cash_step"):
        if key in options:
            options[key] = Decimal(options[key])
    return calculate(example["lines"], **options)


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["name"])
def test_shared_example(example):
    got, want = run(example), example["expect"]
    assert str(got.net) == want["net"]
    assert {k: str(v) for k, v in got.taxes.items()} == want["taxes"]
    assert str(got.total) == want["total"]
    assert str(got.payable) == want["payable"]
    assert str(got.rounding) == want.get("rounding", str(got.payable - got.total))
    assert got.net + sum(got.taxes.values()) == got.total
    if example["options"].get("level") != "total":
        assert sum(line.gross for line in got.lines) == got.total


def test_discount_larger_than_the_line_is_refused():
    with pytest.raises(ValueError):
        calculate([{"quantity": "1", "unit_price": "5", "discount": "6", "components": []}],
                  inclusive=False, rounding="half_up", level="line", minor_units=2)
    with pytest.raises(ValueError):
        calculate([{"quantity": "1", "unit_price": "5", "components": []}], order_discount=Decimal("6"),
                  inclusive=False, rounding="half_up", level="line", minor_units=2)
