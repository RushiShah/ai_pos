from tests.conftest import PASSWORD

API = "/api/v1"


def test_scoped_manager_cannot_inspect_people_outside_their_scope(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    mine = member(owner, "c@a.com", "Cashier", "branch", o["b1"])
    for path in ["effective-access", "assignments"]:
        assert manager.get(f"{API}/users/{owner.user['id']}/{path}").status_code == 404
        assert manager.get(f"{API}/users/{mine.user['id']}/{path}").status_code == 200
        assert mine.get(f"{API}/users/{mine.user['id']}/effective-access").status_code == 200


def test_scoped_manager_sees_no_security_rules_or_other_branches_settings(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    owner.put(f"{API}/settings/security.idle_minutes", json={"value": 60})
    for branch in ["b1", "b2"]:
        r = owner.put(f"{API}/settings/test.receipt_copies",
                      json={"value": 2, "scope_type": "branch", "scope_id": o[branch]})
        assert r.status_code == 200
    body = manager.get(f"{API}/settings").json()
    assert [v["scope_id"] for v in body["values"]] == [o["b1"]]
    assert not [d for d in body["definitions"] if d["key"].startswith("security.")]


def test_read_only_and_branch_roles_do_not_get_tenant_wide_powers(signup, member, org):
    owner = signup()
    o = org(owner)
    auditor = member(owner, "au@a.com", "Auditor")
    assert auditor.post(f"{API}/tenant/export").status_code == 403
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    held = {r["permission"] for r in manager.get(f"{API}/users/{manager.user['id']}/effective-access").json()}
    assert "audit.view" not in held  # the audit log covers the whole business


def test_one_business_cannot_lock_another_managers_pin(signup, member):
    a, b = signup(), signup("owner@b.com")
    a.put(f"{API}/me/pin", json={"pin": "4321", "password": PASSWORD})

    def attempt(user, pin):
        body = {"action": "x.y", "permission": "sales.refund", "payload": {}}
        approval = user.post(f"{API}/approvals", json=body).json()["id"]
        return user.post(f"{API}/approvals/{approval}/decide",
                         json={"decision": "approve", "approver_email": "owner@a.com", "pin": pin})

    for _ in range(6):
        attempt(b, "0000")
    assert attempt(member(a, "c@a.com"), "4321").status_code == 200


def test_nothing_can_be_added_under_an_archived_parent(signup, org):
    owner = signup()
    o = org(owner)
    assert owner.post(f"{API}/branches/{o['b2']}/archive").status_code == 200
    r = owner.post(f"{API}/registers", json={"branch_id": o["b2"], "name": "n", "code": "N"})
    assert r.status_code == 404
