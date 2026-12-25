import json
from pathlib import Path

import pytest

from app.promotions.engine import apply

EXAMPLES = json.loads((Path(__file__).parents[2] / "shared" / "promotion-examples.json").read_text())


@pytest.mark.parametrize("case", EXAMPLES, ids=[c["name"] for c in EXAMPLES])
def test_example(case):
    got = apply(case["lines"], case["promotions"], case["context"])
    assert [{"line": a["line"], "id": a["id"], "amount": str(a["amount"])} for a in got] == case["expect"]
