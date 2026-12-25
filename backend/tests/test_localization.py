from tests.pos_helpers import API


def get(c, path):
    r = c.get(f"{API}{path}")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_country_pack_sets_up_taxes_and_invoice_words(signup):
    owner = signup(country="IN", currency="INR")
    packs = {p["code"]: p for p in get(owner, "/country-packs")}
    assert set(packs) == {"IN", "US", "GB", "AE", "CA", "AU", "KE"}
    assert packs["IN"]["suggested"] and "specialist" in packs["IN"]["warning"]
    done = owner.post(f"{API}/country-packs/IN/apply")
    assert done.status_code == 200, done.text
    [standard] = [c for c in get(owner, "/tax-categories") if c["name"] == "GST 18%"]
    assert [(c["name"], c["rate"]) for c in standard["rates"][0]["components"]] == [("CGST", "9"), ("SGST", "9")]
    values = {v["key"]: v["value"] for v in get(owner, "/settings")["values"]}
    assert values["tax.number_label"] == "GSTIN" and values["invoice.title"] == "Tax Invoice"
    assert values["tax.prices_include_tax"] is True
    again = owner.post(f"{API}/country-packs/IN/apply")
    assert again.status_code == 200 and again.json()["added"] == 0


def test_only_those_who_manage_taxes_may_apply_a_pack(signup, member):
    owner = signup()
    assert member(owner, "c@a.com").post(f"{API}/country-packs/KE/apply").status_code == 403
    assert owner.post(f"{API}/country-packs/ZZ/apply").status_code == 404
