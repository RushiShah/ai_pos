import io
import zipfile
from datetime import datetime, timedelta, timezone

from app.core.ids import new_id
from tests.pos_helpers import API, enrol, pay, product, sale, set_till_pin, submit

TODAY = datetime.now(timezone.utc).date()
RANGE = {"start": str(TODAY - timedelta(days=3)), "end": str(TODAY + timedelta(days=3))}


def setup(signup, app):
    owner = signup()
    set_till_pin(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    return owner, enrol(owner, app), branch


def post(c, path, body, status=201):
    r = c.post(f"{API}{path}", json=body)
    assert r.status_code == status, r.text
    return r.json()


def report(c, key, **params):
    r = c.get(f"{API}/reports/{key}", params={**RANGE, **params})
    assert r.status_code == 200, r.text
    return r.json()


def trade(owner, till):
    """Two sales of goods costing 40 each, one item returned."""
    item = product(owner, cost="40", track_stock=True)
    first = sale(till, owner, item, quantity="2")
    assert submit(till, first).status_code == 200
    assert submit(till, sale(till, owner, item)).status_code == 200
    r = till.post(f"{API}/pos/returns", json={
        "id": str(new_id()), "sale_id": first["id"], "cashier_id": owner.user["id"], "reason": "Broken",
        "lines": [{"line": 0, "quantity": "1"}], "refunds": [{"method": "cash", "amount": "100.00"}],
        "approval": {"approver_id": owner.user["id"], "pin": "482913"}})
    assert r.status_code == 200, r.text
    return item


def expense(owner, branch, amount="30", **extra):
    category = post(owner, "/expense-categories", {"name": f"Rent {new_id()}"})["id"]
    return post(owner, "/expenses", {"id": str(new_id()), "branch_id": branch, "category_id": category,
                                     "amount": amount, "spent_on": str(TODAY), "note": "Desk", **extra})


def test_profit_and_loss_counts_returns_costs_and_expenses(signup, app):
    owner, till, branch = setup(signup, app)
    trade(owner, till)
    expense(owner, branch)
    lines = {r["line"]: r["amount"] for r in report(owner, "profit_loss")["rows"]}
    assert lines["Sales"] == "300.00" and lines["Returns"] == "-100.00" and lines["Cost of goods sold"] == "-80.00"
    assert lines["Gross profit"] == "120.00" and lines["Net profit"] == "90.00"


def test_an_expense_is_reversed_not_edited_and_keeps_its_attachment(signup, app, member):
    owner, _, branch = setup(signup, app)
    row = expense(owner, branch, attachment={"name": "r.txt", "data_url": "data:text/plain;base64,aGk="})
    got = owner.get(f"{API}/expenses/{row['id']}/attachment")
    assert got.status_code == 200 and got.content == b"hi" and "attachment" in got.headers["content-disposition"]
    post(owner, f"/expenses/{row['id']}/reverse", {"reason": "Wrong amount"}, 200)
    post(owner, f"/expenses/{row['id']}/reverse", {"reason": "Again"}, 409)
    amounts = sorted(e["amount"] for e in owner.get(f"{API}/expenses", params=RANGE).json())
    assert amounts == ["-30.00", "30.00"]
    assert report(owner, "expenses")["totals"]["amount"] == "0.00"
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/expenses", params=RANGE).status_code == 403


def test_closing_the_books_stops_backdated_entries(signup, app):
    owner, _, branch = setup(signup, app)
    post(owner, "/periods/close", {"through": str(TODAY)}, 200)
    category = post(owner, "/expense-categories", {"name": "Power"})["id"]
    body = {"id": str(new_id()), "branch_id": branch, "category_id": category, "amount": "1", "spent_on": str(TODAY)}
    assert post(owner, "/expenses", body, 422)["error"]["code"] == "period_closed"
    post(owner, "/timesheets/corrections", {"user_id": owner.user["id"], "branch_id": branch, "day": str(TODAY),
                                            "worked_minutes": 1, "reason": "x"}, 422)


def test_accounts_move_with_expenses_transfers_and_settlements(signup, app):
    owner, till, branch = setup(signup, app)
    bank = post(owner, "/money-accounts", {"name": "Bank", "kind": "bank", "opening_balance": "1000"})["id"]
    till_box = post(owner, "/money-accounts", {"name": "Petty", "kind": "cash"})["id"]
    expense(owner, branch, account_id=bank)
    post(owner, "/transfers-of-money", {"id": str(new_id()), "from_id": bank, "to_id": till_box, "amount": "100",
                                        "on": str(TODAY)})
    item = product(owner, track_stock=False)
    submit(till, sale(till, owner, item, payments=[pay("card", "100.00")], tendered="0"))
    got = post(owner, "/settlements", {"id": str(new_id()), "method": "card", "account_id": bank,
                                       "received": "98", "on": str(TODAY), **RANGE})
    assert got["expected"] == "100.00" and got["difference"] == "-2.00"
    balances = {a["name"]: a["balance"] for a in owner.get(f"{API}/money-accounts").json()}
    assert balances == {"Bank": "968.00", "Petty": "100.00"}


def test_the_journal_balances(signup, app):
    owner, till, branch = setup(signup, app)
    trade(owner, till)
    expense(owner, branch)
    r = owner.get(f"{API}/journal.csv", params=RANGE)
    assert r.status_code == 200, r.text
    header, *rows = [line.split(",") for line in r.text.strip().split("\r\n")]
    debit, credit = header.index("debit"), header.index("credit")
    assert sum(float(x[debit] or 0) for x in rows) == sum(float(x[credit] or 0) for x in rows) > 0
    by_entry = {}
    for x in rows:
        by_entry[x[1]] = by_entry.get(x[1], 0) + float(x[debit] or 0) - float(x[credit] or 0)
    assert all(abs(v) < 0.001 for v in by_entry.values()), by_entry


def test_reports_group_compare_export_and_respect_permissions(signup, app, member):
    owner, till, _ = setup(signup, app)
    item = trade(owner, till)
    catalogue = {r["key"] for r in owner.get(f"{API}/reports").json()}
    for key in catalogue:  # every report runs
        report(owner, key)
    by_product = report(owner, "sales", group="product")
    assert by_product["rows"][0]["group"] == item["name"] and by_product["rows"][0]["total"] == "300.00"
    drill = by_product["rows"][0]["drill"]
    assert report(owner, "transactions", **drill)["totals"]["total"] == "300.00"
    assert report(owner, "sales", compare="1")["previous"]["total"] == "0.00"
    csv = owner.get(f"{API}/reports/sales", params={**RANGE, "format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv") and "300.00" in csv.text
    xlsx = owner.get(f"{API}/reports/sales", params={**RANGE, "format": "xlsx"})
    assert b"300" in zipfile.ZipFile(io.BytesIO(xlsx.content)).read("xl/worksheets/sheet1.xml")
    stock_clerk = member(owner, "i@a.com", role="Inventory Manager")
    assert stock_clerk.get(f"{API}/reports/profit_loss", params=RANGE).status_code == 403
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/reports/sales", params=RANGE).status_code == 403


def test_dashboard_saved_views_and_scheduled_reports(signup, app):
    owner, till, _ = setup(signup, app)
    trade(owner, till)
    tiles = {t["key"]: t for t in owner.get(f"{API}/dashboard", params=RANGE).json()["kpis"]}
    assert tiles["net_sales"]["value"] == "200.00" and tiles["net_sales"]["previous"] == "0.00"
    assert all(t["definition"] for t in tiles.values())
    view = post(owner, "/report-views", {"report": "sales", "name": "By product", "params": {"group": "product"}})
    assert [v["name"] for v in owner.get(f"{API}/report-views").json()] == ["By product"]
    post(owner, "/report-schedules", {"report": "sales", "name": "Daily", "frequency": "daily",
                                      "email": owner.user["email"], "params": view["params"]})
    from app.jobs import run

    assert run(TODAY + timedelta(days=1)) == 1 and run(TODAY + timedelta(days=1)) == 0
    mail = owner.get(f"{API}/dev/outbox").json()
    assert any(m["subject"] == "Daily" for m in mail)
