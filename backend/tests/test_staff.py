from datetime import datetime, timedelta, timezone

from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit


def setup(signup, app):
    owner = signup()
    set_till_pin(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    return owner, enrol(owner, app), branch


def at(hour, minute=0, day=2):
    # Nairobi is three hours ahead of UTC
    return datetime(2026, 3, day, hour - 3, minute, tzinfo=timezone.utc).isoformat()


def clock(till, user, kind, when):
    r = till.post(f"{API}/pos/attendance", json={"id": str(new_id()), "user_id": user, "kind": kind, "at": when})
    assert r.status_code == 200, r.text


def timesheets(owner, **params):
    r = owner.get(f"{API}/timesheets", params={"start": "2026-03-01", "end": "2026-03-31", **params})
    assert r.status_code == 200, r.text
    return r.json()


def today():
    return datetime.now(timezone.utc).date()


def period():
    return {"start": str(today() - timedelta(days=2)), "end": str(today() + timedelta(days=2))}


def test_hours_leave_out_breaks_and_show_what_is_missing(signup, app):
    owner, till, _ = setup(signup, app)
    me = owner.user["id"]
    for kind, when in [("in", at(9)), ("break_start", at(12)), ("break_end", at(12, 30)), ("out", at(17)),
                       ("in", at(9, day=3))]:
        clock(till, me, kind, when)
    first, second = timesheets(owner)
    assert (first["day"], first["worked_minutes"], first["break_minutes"], first["problems"]) == (
        "2026-03-02", 450, 30, [])
    assert (second["day"], second["worked_minutes"], second["problems"]) == ("2026-03-03", 0, ["not_clocked_out"])


def test_a_correction_keeps_the_original_and_needs_a_manager(signup, app, member):
    owner, till, branch = setup(signup, app)
    cashier = member(owner, "c@a.com")
    me = cashier.user["id"]
    clock(till, me, "in", at(9))
    fix = {"user_id": me, "branch_id": branch, "day": "2026-03-02", "worked_minutes": 480, "reason": "Forgot"}
    assert cashier.post(f"{API}/timesheets/corrections", json=fix).status_code == 403
    assert cashier.get(f"{API}/timesheets", params={"start": "2026-03-01", "end": "2026-03-31"}).status_code == 403
    assert owner.post(f"{API}/timesheets/corrections", json=fix).status_code == 201
    row, = timesheets(owner, user_id=me)
    assert row["worked_minutes"] == 480 and row["corrected"] == "Forgot" and row["clocked_minutes"] == 0


def test_anyone_can_clock_themselves_in_from_the_back_office(signup, app, member):
    owner, _, branch = setup(signup, app)
    cashier = member(owner, "c@a.com")
    r = cashier.post(f"{API}/attendance/clock", json={"id": str(new_id()), "branch_id": branch, "kind": "in"})
    assert r.status_code == 200, r.text
    assert cashier.get(f"{API}/attendance/me").json()["last"]["kind"] == "in"
    assert owner.get(f"{API}/attendance/me").json()["last"] is None


def test_commission_follows_the_most_specific_rule_and_reverses_on_return(signup, app, member):
    owner, till, _ = setup(signup, app)
    helper = member(owner, "h@a.com")
    cola = product(owner, "Cola", track_stock=False)
    tea = product(owner, "Tea", track_stock=False)
    for body in [{"name": "All", "percent": "1"}, {"name": "Cola", "percent": "10", "product_id": cola["id"]}]:
        r = owner.post(f"{API}/commission-rules", json=body)
        assert r.status_code == 201, r.text
    first = sale(till, owner, cola, quantity="2", salesperson_id=helper.user["id"])
    assert submit(till, first).json()["flags"] == []
    assert submit(till, sale(till, owner, tea)).json()["flags"] == []
    rows = {r["user_id"]: r for r in owner.get(f"{API}/performance", params=period()).json()}
    assert rows[helper.user["id"]]["commission"] == "20.00" and rows[helper.user["id"]]["total"] == "200.00"
    assert rows[owner.user["id"]]["commission"] == "1.00" and rows[owner.user["id"]]["sales"] == 1
    r = till.post(f"{API}/pos/returns", json={
        "id": str(new_id()), "sale_id": first["id"], "cashier_id": owner.user["id"], "reason": "Broken",
        "lines": [{"line": 0, "quantity": "1"}], "refunds": [{"method": "cash", "amount": "100.00"}],
        "approval": {"approver_id": owner.user["id"], "pin": "482913"}})
    assert r.status_code == 200, r.text
    rows = {r["user_id"]: r for r in owner.get(f"{API}/performance", params=period()).json()}
    assert rows[helper.user["id"]]["commission"] == "10.00"


def test_payroll_export_adds_up_hours_commission_and_tips(signup, app):
    owner, till, _ = setup(signup, app)
    me = owner.user["id"]
    r = owner.put(f"{API}/employees/{me}", json={"job_title": "=Boss", "pay_reference": "P1", "hourly_rate": "100"})
    assert r.status_code == 200, r.text
    now = datetime.now(timezone.utc)
    clock(till, me, "in", (now - timedelta(hours=2)).isoformat())
    clock(till, me, "out", now.isoformat())
    tip = {"id": str(new_id()), "cashier_id": me, "user_id": me, "amount": "50", "method": "cash", "at": now.isoformat()}
    for _ in range(2):  # a resend changes nothing
        assert till.post(f"{API}/pos/tips", json=tip).status_code == 200
    r = owner.get(f"{API}/payroll.csv", params=period())
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    header, row = r.text.strip().split("\r\n")
    got = dict(zip(header.split(","), row.split(",")))
    assert got["hours"] == "2.00" and got["base_pay"] == "200.00" and got["tips"] == "50.00"
    assert got["job_title"] == "'=Boss"  # a spreadsheet must not run it


def test_rota_is_planned_per_day(signup, app):
    owner, _, branch = setup(signup, app)
    body = {"user_id": owner.user["id"], "branch_id": branch, "day": "2026-03-02", "starts": "09:00", "ends": "17:00"}
    r = owner.post(f"{API}/rota", json=body)
    assert r.status_code == 201, r.text
    assert owner.post(f"{API}/rota", json={**body, "ends": "08:00"}).status_code == 422
    rows = owner.get(f"{API}/rota", params={"start": "2026-03-01", "end": "2026-03-07"}).json()
    assert [x["starts"] for x in rows] == ["09:00"]
    assert owner.delete(f"{API}/rota/{r.json()['id']}").status_code == 200
    assert owner.get(f"{API}/rota", params={"start": "2026-03-01", "end": "2026-03-07"}).json() == []
