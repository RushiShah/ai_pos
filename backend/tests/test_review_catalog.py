API = "/api/v1"


def make(c, name, **extra):
    r = c.post(f"{API}/products", json={"name": name, "price": "1", **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def part(id, quantity, group=None):
    return {"product_id": id, "quantity": quantity, "group": group}


def receive(c, product, warehouse, quantity):
    r = c.post(f"{API}/stock/movements", json={"product_id": product, "warehouse_id": warehouse,
                                               "kind": "receive", "quantity": quantity, "reason": "x"})
    assert r.status_code == 201, r.text


def test_bundle_availability_follows_component_stock(signup):
    owner = signup()
    w = owner.get(f"{API}/warehouses").json()[0]["id"]
    bun, cola, juice = make(owner, "Bun"), make(owner, "Cola"), make(owner, "Juice")
    wrap = make(owner, "Gift wrap", type="service")
    meal = make(owner, "Meal", type="bundle", components=[
        part(bun, "2"), part(wrap, "1"), part(cola, "1", "drink"), part(juice, "1", "drink")])

    def available(id):
        return owner.get(f"{API}/stock/availability", params={"product_id": id, "warehouse_id": w}).json()

    assert available(meal) == {"available": "0"}
    receive(owner, bun, w, "7")
    receive(owner, cola, w, "1")
    receive(owner, juice, w, "1")
    assert available(meal) == {"available": "2"}  # 7 buns make 3, but only 2 drinks in the group
    assert available(bun) == {"available": "7"}
    assert available(wrap) == {"available": None}  # not stocked, so never runs out


def test_a_product_with_variants_cannot_be_in_a_bundle(signup):
    owner = signup()
    shirt = make(owner, "Shirt")
    make(owner, "Shirt S", parent_id=shirt)
    r = owner.post(f"{API}/products", json={"name": "Set", "type": "bundle", "components": [part(shirt, "1")]})
    assert r.status_code == 422


def test_removing_a_list_price_is_part_of_the_history(signup):
    owner = signup()
    p = make(owner, "Cola")
    id = owner.post(f"{API}/price-lists", json={"name": "Promo"}).json()["id"]
    owner.put(f"{API}/price-lists/{id}/prices", json=[{"product_id": p, "price": "0.5"}])
    owner.put(f"{API}/price-lists/{id}/prices", json=[])
    history = owner.get(f"{API}/products/{p}/price-history").json()
    assert [(h["source"], h["price"]) for h in history][:2] == [("Promo", None), ("Promo", "0.5000")]
