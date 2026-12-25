import re

from tests.pos_helpers import API
from tests.test_restaurant import get, post


def test_a_customer_is_written_to_in_their_language(signup):
    from app.core.db import session_scope
    from app.notify import service

    owner = signup()
    post(owner, "/customers", {"name": "Ana", "phone": "+34600000001", "language": "es"}, 201)

    def written(phone, **values):
        with session_scope(owner.tenant["id"]) as db:
            service.customer(db, owner.tenant["id"], "order.ready", phone=phone, business="Acme", number="7", **values)
        return get(owner, "/messages")[0]["body"]

    assert written("+34600000001") == "Acme: su pedido 7 está listo."
    assert written("+254700000000") == "Acme: order 7 is ready."
    owner.put(f"{API}/settings/messages.language", json={"value": "fr"})
    assert written("+254700000000") == "Acme : la commande 7 est prête."
    owner.put(f"{API}/message-templates/order.ready", params={"language": "es"},
              json={"subject": "Listo", "body": "Pedido {number} listo"})
    assert written("+34600000001") == "Pedido 7 listo"
    assert written("+254700000000") == "Acme : la commande 7 est prête."


def test_staff_who_ask_for_push_get_one(signup):
    from app.core.db import session_scope
    from app.notify import service

    owner = signup()
    r = owner.put(f"{API}/notifications/preferences", json={"stock": {"app": False, "email": False, "push": True}})
    assert r.status_code == 200, r.text
    with session_scope(owner.tenant["id"]) as db:
        service.staff(db, owner.tenant["id"], "inventory.view", "stock", "Low stock", "Flour is low")
    [message] = get(owner, "/messages")
    assert message["channel"] == "push" and message["status"] == "sent"


def test_a_sign_in_link_works_once_and_only_when_the_business_allows_it(signup, client):
    owner = signup()

    def asked():
        assert client.post(f"{API}/auth/email-link", json={"email": "owner@a.com"}).status_code == 202
        mail = [m for m in client.get(f"{API}/dev/outbox").json()
                if m["to"] == "owner@a.com" and "sign-in" in m["body"]]
        return mail and re.search(r"token=(\S+)", mail[0]["body"]).group(1)

    assert not asked()  # switched off until the business turns it on
    assert owner.put(f"{API}/settings/security.email_sign_in", json={"value": True}).status_code == 200
    token = asked()
    r = client.post(f"{API}/auth/email-link/use", json={"token": token})
    assert r.status_code == 200 and r.json()["user"]["email"] == "owner@a.com"
    assert client.get(f"{API}/auth/me").status_code == 200
    assert client.post(f"{API}/auth/email-link/use", json={"token": token}).status_code == 400
