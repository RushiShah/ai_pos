"""Appointments and packages, memberships and classes, repair jobs."""
from datetime import date, datetime, timedelta, timezone

from app import jobs
from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit

TOMORROW = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)


def post(c, path, body=None, status=200):
    r = c.post(f"{API}{path}", json=body or {})
    assert r.status_code == status, r.text
    return r.json()


def get(c, path, **params):
    r = c.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def setup(signup, app, *modules):
    owner = signup()
    set_till_pin(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    till = enrol(owner, app)
    for module in modules:
        post(owner, f"/modules/{module}/activate")
    customer = post(owner, "/customers", {"name": "Asha", "phone": "0700000001"}, 201)
    return owner, till, branch, customer


def pay_bill(till, owner, document_id, customer):
    """Take a waiting bill to the till and pay it in full."""
    [doc] = [d for d in till.get(f"{API}/pos/documents").json() if d["id"] == document_id]
    lines, total = [], 0
    for line in doc["lines"]:
        item = {"id": line["product_id"], "name": line["name"], "sku": None, "price": line["unit_price"]}
        lines += sale(till, owner, item, quantity=line["quantity"])["lines"]
        total += float(line["quantity"]) * float(line["unit_price"])
    body = sale(till, owner, item, document_id=document_id, customer={"id": customer["id"]})
    body["lines"], paid = lines, f"{total:.2f}"
    body["totals"] = {"net": paid, "taxes": {}, "total": paid, "payable": paid}
    body["tendered"] = paid
    r = submit(till, body)
    assert r.status_code == 200 and r.json()["flags"] == [], r.text
    return r.json()


def salon(signup, app, deposit="0"):
    owner, till, branch, customer = setup(signup, app, "salon")
    cut = product(owner, "Haircut", "800", type="service")
    owner.put(f"{API}/salon/services/{cut['id']}", json={"duration_minutes": 60, "deposit": deposit})
    body = {"branch_id": branch, "customer_id": customer["id"], "product_id": cut["id"],
            "staff_id": owner.user["id"], "starts_at": TOMORROW.isoformat()}
    return owner, till, branch, customer, cut, body


def test_appointments_do_not_clash_and_completing_raises_the_bill(signup, app):
    owner, till, branch, customer, cut, body = salon(signup, app)
    [made] = post(owner, "/salon/appointments", body, 201)
    assert made["ends_at"].startswith((TOMORROW + timedelta(hours=1)).isoformat()[:16])
    later = {**body, "starts_at": (TOMORROW + timedelta(minutes=30)).isoformat()}
    assert post(owner, "/salon/appointments", later, 409)["error"]["code"] == "conflict"
    post(owner, f"/salon/appointments/{made['id']}/reschedule",
         {"starts_at": (TOMORROW + timedelta(hours=3)).isoformat()})
    post(owner, "/salon/appointments", later, 201)

    done = post(owner, f"/salon/appointments/{made['id']}/status", {"status": "completed"})
    assert done["bill"]["total"] == "800.00"
    pay_bill(till, owner, done["bill"]["document_id"], customer)
    history = get(owner, f"/salon/customers/{customer['id']}/history")
    assert {(a["status"], a["payment"]) for a in history} == {("completed", "paid"), ("booked", "")}
    post(owner, f"/salon/appointments/{made['id']}/status", {"status": "cancelled"}, 409)


def test_a_series_repeats_and_only_skilled_staff_are_booked(signup, app, member):
    owner, _, _, _, cut, body = salon(signup, app)
    other = member(owner, "s@a.com", role="Sales Associate")
    owner.put(f"{API}/salon/services/{cut['id']}",
              json={"duration_minutes": 30, "staff_ids": [other.user["id"]], "deposit": "0"})
    post(owner, "/salon/appointments", body, 422)
    made = post(owner, "/salon/appointments", {**body, "staff_id": other.user["id"], "repeat_weeks": 2, "times": 3}, 201)
    days = [a["starts_at"][:10] for a in made]
    assert days == [(TOMORROW + timedelta(weeks=2 * n)).date().isoformat() for n in range(3)]


def test_a_no_show_keeps_the_deposit_as_a_fee(signup, app):
    owner, till, _, customer, _, body = salon(signup, app, deposit="200")
    [made] = post(owner, "/salon/appointments", body, 201)
    assert made["bill"]["total"] == "800.00" and made["deposit_due"] == "200.00"
    post_deposit = till.post(f"{API}/pos/documents/{made['bill']['document_id']}/deposit",
                             json={"id": str(new_id()), "method": "cash", "amount": "200", "cashier_id": owner.user["id"]})
    assert post_deposit.status_code == 200, post_deposit.text
    missed = post(owner, f"/salon/appointments/{made['id']}/status", {"status": "no_show"})
    assert missed["bill"]["total"] == "200.00"
    [doc] = till.get(f"{API}/pos/documents").json()
    assert [line["name"] for line in doc["lines"]] == ["No-show fee"] and doc["deposit"] == "200.00"


def test_a_package_is_bought_once_and_used_up(signup, app):
    owner, till, _, customer, cut, body = salon(signup, app)
    pack = product(owner, "Three cuts", "2000", type="service")
    post(owner, "/salon/packages", {"product_id": pack["id"], "service_id": cut["id"], "sessions": 2,
                                    "valid_days": 90}, 201)
    bought = sale(till, owner, pack, customer={"id": customer["id"]})
    assert submit(till, bought).status_code == 200
    [left] = get(owner, f"/salon/customers/{customer['id']}/packages")
    assert (left["sessions"], left["used"], left["left"]) == (2, 0, 2)
    for hours in (0, 2, 4):
        [made] = post(owner, "/salon/appointments", {**body, "starts_at": (TOMORROW + timedelta(hours=hours)).isoformat()},
                      201)
        finish = {"status": "completed", "use_package": True}
        if hours < 4:
            assert post(owner, f"/salon/appointments/{made['id']}/status", finish)["bill"] is None
        else:
            post(owner, f"/salon/appointments/{made['id']}/status", finish, 409)


def test_reminders_are_sent_once(signup, app):
    owner, _, _, _, _, body = salon(signup, app)
    soon = datetime.now(timezone.utc) + timedelta(hours=5)
    post(owner, "/salon/appointments", {**body, "starts_at": soon.isoformat()}, 201)
    jobs.run()
    jobs.run()
    texts = [m for m in owner.get(f"{API}/dev/outbox").json() if m["to"] == "0700000001"]
    assert len(texts) == 1 and "Haircut" in texts[0]["body"]


def gym(signup, app):
    owner, till, branch, customer = setup(signup, app, "gym")
    plan = post(owner, "/gym/plans", {"name": "Monthly", "price": "3000", "period_days": 30, "grace_days": 3}, 201)
    made = post(owner, "/gym/memberships", {"customer_id": customer["id"], "plan_id": plan["id"], "branch_id": branch,
                                            "auto_renew": True}, 201)
    return owner, till, branch, customer, made


def checkin(owner, branch, code):
    return post(owner, "/gym/checkin", {"branch_id": branch, "code": code})


def test_a_member_gets_in_once_the_fee_is_paid(signup, app):
    owner, till, branch, customer, member = gym(signup, app)
    assert member["state"] == "unpaid" and member["bill"]["total"] == "3000.00"
    refused = checkin(owner, branch, member["code"])
    assert not refused["allowed"] and refused["reason"] == "The fee is not paid"
    pay_bill(till, owner, member["bill"]["document_id"], customer)
    admitted = checkin(owner, branch, "0700000001")  # the phone number works too
    assert admitted["allowed"] and admitted["name"] == "Asha" and admitted["door"] == "simulated"
    assert [c["allowed"] for c in get(owner, f"/gym/memberships/{member['id']}")["checkins"]] == [True, False]


def test_freeze_renew_and_cancel(signup, app):
    owner, till, branch, customer, member = gym(signup, app)
    path = f"/gym/memberships/{member['id']}"
    post(owner, f"{path}/renew", status=409)  # one unpaid period at a time
    pay_bill(till, owner, member["bill"]["document_id"], customer)
    ends = get(owner, path)["ends"]
    assert post(owner, f"{path}/freeze", {"days": 10})["ends"] == (
        date.fromisoformat(ends) + timedelta(days=10)).isoformat()
    renewed = post(owner, f"{path}/renew")
    assert renewed["bill"]["total"] == "3000.00" and renewed["state"] == "active"
    assert post(owner, f"{path}/cancel", {"reason": "Moving away"})["state"] == "cancelled"
    assert not till.get(f"{API}/pos/documents").json()  # the unpaid renewal went with it
    assert not checkin(owner, branch, member["code"])["allowed"]


def test_classes_have_a_capacity_and_attendance(signup, app):
    owner, till, branch, customer, member = gym(signup, app)
    pay_bill(till, owner, member["bill"]["document_id"], customer)
    spin = post(owner, "/gym/classes", {"branch_id": branch, "name": "Spin", "starts_at": TOMORROW.isoformat(),
                                        "minutes": 45, "capacity": 1}, 201)
    booking = post(owner, f"/gym/classes/{spin['id']}/book", {"membership_id": member["id"]}, 201)
    post(owner, f"/gym/classes/{spin['id']}/book", {"membership_id": member["id"]}, 409)
    post(owner, f"/gym/bookings/{booking['id']}/attended")
    [listed] = get(owner, "/gym/classes", branch_id=branch)
    assert listed["booked"] == 1 and listed["bookings"][0]["status"] == "attended"


def test_a_renewal_is_raised_and_reminded_by_the_daily_job(signup, app):
    owner, till, _, customer, member = gym(signup, app)
    pay_bill(till, owner, member["bill"]["document_id"], customer)
    almost = date.fromisoformat(get(owner, f"/gym/memberships/{member['id']}")["ends"]) - timedelta(days=2)
    jobs.run(today=almost)
    jobs.run(today=almost)
    assert len(till.get(f"{API}/pos/documents").json()) == 1
    assert any("Monthly" in m["body"] for m in owner.get(f"{API}/dev/outbox").json() if m["to"] == "0700000001")


def test_a_repair_goes_from_intake_to_collection_under_warranty(signup, app):
    owner, till, branch, customer = setup(signup, app, "repair")
    screen = product(owner, "Screen", "4000", type="service")
    labour = product(owner, "Labour", "1000", type="service")
    intake = {"branch_id": branch, "customer_id": customer["id"], "device": "Phone X", "serial": "IMEI123",
              "problem": "Cracked screen"}
    job = post(owner, "/repairs", intake, 201)
    path = f"/repairs/{job['id']}"
    assert job["status"] == "received" and not job["under_warranty"]
    post(owner, f"{path}/status", {"status": "in_repair"}, 409)  # nothing has been approved
    lines = [{"product_id": screen["id"], "quantity": "1"}, {"product_id": labour["id"], "quantity": "1"}]
    quoted = post(owner, f"{path}/estimate", {"diagnosis": "Replace screen", "lines": lines})
    assert quoted["status"] == "awaiting_approval" and quoted["estimate_total"] == "5000.00"
    post(owner, f"{path}/status", {"status": "approved", "note": "Agreed by phone"})
    post(owner, f"{path}/status", {"status": "in_repair"})
    ready = post(owner, f"{path}/status", {"status": "ready", "warranty_days": 90})
    assert ready["bill"]["total"] == "5000.00"
    post(owner, f"{path}/status", {"status": "collected"}, 409)  # not paid yet
    pay_bill(till, owner, ready["bill"]["document_id"], customer)
    collected = post(owner, f"{path}/status", {"status": "collected"})
    assert collected["warranty_until"] == (date.today() + timedelta(days=90)).isoformat()
    assert [e["status"] for e in collected["events"]] == ["received", "awaiting_approval", "approved", "in_repair",
                                                          "ready", "collected"]
    again = post(owner, "/repairs", intake, 201)
    assert again["under_warranty"] and [h["number"] for h in again["history"]] == [job["number"]]
