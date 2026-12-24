import base64
import hashlib

from tests.pos_helpers import API, enrol, product, set_till_pin


def test_enrolled_till_gets_what_it_needs_and_no_secrets_or_cost(signup, member, app):
    owner = signup()
    product(owner, cost="60", barcodes=["123"])
    set_till_pin(owner)
    cashier = member(owner, "c@a.com")
    set_till_pin(cashier, "111222")
    member(owner, "no-pin@a.com")
    auditor = member(owner, "au@a.com", "Auditor")
    set_till_pin(auditor, "999888")
    data = enrol(owner, app).get(f"{API}/pos/bootstrap").json()
    assert data["tenant"]["currency"] == "KES" and data["register"]["code"] == "T1"
    assert data["device"]["number"] == 1
    assert data["products"][0]["barcodes"] == ["123"] and "cost" not in data["products"][0]
    assert {s["name"] for s in data["staff"]} == {"Olive Owner", "c"}
    staff = next(s for s in data["staff"] if s["name"] == "c")
    assert staff["can_discount"] is False
    v = staff["verifier"]
    derived = hashlib.pbkdf2_hmac("sha256", b"111222", base64.b64decode(v["salt"]), v["iterations"])
    assert base64.b64encode(derived).decode() == v["hash"]
    assert "password" not in str(data) and "argon2" not in str(data)
    assert data["limits"] == {"offline_max_hours": 72, "offline_max_sales": 500}


def test_till_pin_needs_six_digits_and_the_password(signup):
    owner = signup()
    assert owner.put(f"{API}/me/till-pin", json={"pin": "12345", "password": "x"}).status_code == 422
    assert owner.put(f"{API}/me/till-pin", json={"pin": "123456", "password": "wrong one"}).status_code == 403


def test_only_device_managers_enrol_and_bad_tokens_fail(signup, member, app, client):
    owner = signup()
    till = enrol(owner, app)
    cashier = member(owner, "c@a.com")
    register = owner.get(f"{API}/registers").json()[0]["id"]
    assert cashier.post(f"{API}/pos/devices", json={"register_id": register, "name": "x"}).status_code == 403
    assert client.get(f"{API}/pos/bootstrap").status_code == 401
    for token in ["nonsense", till.device["token"][:-2] + "zz"]:
        assert client.get(f"{API}/pos/bootstrap", headers={"X-Device-Token": token}).status_code == 401
    assert enrol(owner, app, "Second").get(f"{API}/pos/bootstrap").json()["device"]["number"] == 2


def test_revoked_device_gets_no_data(signup, app):
    owner = signup()
    till = enrol(owner, app)
    assert owner.post(f"{API}/pos/devices/{till.device['id']}/revoke").status_code == 200
    assert till.get(f"{API}/pos/bootstrap").status_code == 401
