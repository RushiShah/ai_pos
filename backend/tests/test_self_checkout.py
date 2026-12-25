from tests.pos_helpers import API, enrol, pay, product, sale, set_till_pin, submit, methods


def test_a_self_checkout_sale_is_flagged_if_it_does_what_only_staff_may(signup, app):
    owner = signup()
    set_till_pin(owner)
    till = enrol(owner, app)
    methods(owner, "cash", "card")
    item = product(owner, track_stock=False)
    fine = sale(till, owner, item, channel="self_checkout", payments=[pay("card")])
    assert submit(till, fine).json()["flags"] == []
    cash = sale(till, owner, item, channel="self_checkout", payments=[pay("cash")])
    assert submit(till, cash).json()["flags"] == ["self_checkout_rule"]
    reduced = sale(till, owner, item, discount="5", channel="self_checkout", payments=[pay("card", "95.00")])
    assert "self_checkout_rule" in submit(till, reduced).json()["flags"]
