from datetime import date
from uuid import UUID

import pytest

from app.core.db import session_scope
from app.tax import service as tax

API = "/api/v1"


def vat(rate):
    return [{"name": "VAT", "rate": rate}]


def category(c, name="Standard", rate="16", start="2020-01-01"):
    r = c.post(f"{API}/tax-categories", json={"name": name, "effective_from": start, "components": vat(rate)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_rates(c, id, start, rate):
    return c.post(f"{API}/tax-categories/{id}/rates", json={"effective_from": start, "components": vat(rate)})


def test_rate_in_force_on_the_date_applies(signup):
    owner = signup()
    id = category(owner)
    assert add_rates(owner, id, "2027-01-01", "18").status_code == 201
    with session_scope(owner.tenant["id"]) as db:
        def rate(on):
            found = tax.components_for(db, UUID(id), on)
            return found[0]["rate"] if found else None

        assert rate(date(2019, 1, 1)) is None
        assert rate(date(2026, 12, 31)) == "16"
        assert rate(date(2027, 1, 1)) == "18"
    listed = owner.get(f"{API}/tax-categories").json()[0]
    assert [r["effective_from"] for r in listed["rates"]] == ["2020-01-01", "2027-01-01"]


def test_a_second_rate_for_the_same_date_is_refused(signup):
    owner = signup()
    assert add_rates(owner, category(owner), "2020-01-01", "5").status_code == 409


@pytest.mark.parametrize("rate", ["-1", "100.01", "abc"])
def test_impossible_rates_are_refused(signup, rate):
    r = signup().post(f"{API}/tax-categories",
                      json={"name": "x", "effective_from": "2020-01-01", "components": vat(rate)})
    assert r.status_code == 422


def test_cashier_reads_but_cannot_change_and_other_business_sees_nothing(signup, member):
    owner, other = signup(), signup("owner@b.com")
    id = category(owner)
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/tax-categories").status_code == 200
    assert add_rates(cashier, id, "2028-01-01", "1").status_code == 403
    assert add_rates(other, id, "2028-01-01", "1").status_code == 404
    assert other.get(f"{API}/tax-categories").json() == []


@pytest.mark.parametrize("key,good,bad", [
    ("tax.prices_include_tax", True, "yes"), ("tax.rounding_mode", "half_even", "up"),
    ("tax.rounding_level", "total", "basket"), ("tax.cash_rounding_step", "0.05", "-1"),
])
def test_tax_settings(signup, key, good, bad):
    owner = signup()
    assert owner.put(f"{API}/settings/{key}", json={"value": good}).status_code == 200
    assert owner.put(f"{API}/settings/{key}", json={"value": bad}).status_code == 422
