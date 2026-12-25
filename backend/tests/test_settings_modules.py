import pytest

from app.modules import manifest
from app.settings_ import registry, service as settings
from app.core.db import session_scope

API = "/api/v1"
registry.define("test.receipt_copies", int, 1, ["tenant", "legal_entity", "branch", "register"])
for key, requires, plan in [("base_mod", [], "trial"), ("child_mod", ["base_mod"], "trial"),
                            ("big_mod", [], "enterprise")]:
    manifest.add(manifest.ModuleManifest(key=key, name=key, description="test", requires=requires,
                                         min_plan=plan, available=True))


def put(c, value, scope_type="tenant", scope_id=None):
    return c.put(f"{API}/settings/test.receipt_copies",
                 json={"value": value, "scope_type": scope_type, "scope_id": scope_id})


def test_most_specific_setting_wins(signup, org):
    owner = signup()
    o = org(owner)

    def read():
        with session_scope(owner.tenant["id"]) as db:
            return settings.get(db, "test.receipt_copies", register_id=o["r1"])

    assert read() == 1
    for value, level, scope in [(2, "tenant", None), (3, "legal_entity", o["legal_entity"]),
                                (4, "branch", o["b1"]), (5, "register", o["r1"])]:
        assert put(owner, value, level, scope).status_code == 200
        assert read() == value
    assert put(owner, 6).status_code == 200
    assert read() == 5


@pytest.mark.parametrize("value", ["two", True, 1.5, None])
def test_wrong_type_is_rejected(signup, value):
    assert put(signup(), value).status_code == 422


def test_branch_manager_cannot_change_tenant_settings(signup, member, org):
    owner = signup()
    o = org(owner)
    role = owner.post(f"{API}/roles", json={"name": "Tweaker", "permissions": ["settings.edit"]}).json()
    assert role["name"] == "Tweaker"
    user = member(owner, "t@a.com", "Tweaker", "branch", o["b1"])
    assert put(user, 2, "branch", o["b1"]).status_code == 200
    assert put(user, 2).status_code == 403
    assert put(user, 2, "branch", o["b2"]).status_code == 403


def test_a_module_that_is_not_built_cannot_be_turned_on(signup, monkeypatch):
    from app.modules import manifest

    monkeypatch.setitem(manifest.MODULES, "planned_mod", manifest.ModuleManifest(
        key="planned_mod", name="Planned", description="Not built yet"))
    owner = signup()
    listed = {m["key"]: m for m in owner.get(f"{API}/modules").json()}
    assert set(listed) >= {"retail", "restaurant", "hospitality", "salon", "pharmacy", "wholesale", "repair", "gym"}
    assert listed["restaurant"]["available"] and not listed["planned_mod"]["available"]
    r = owner.post(f"{API}/modules/planned_mod/activate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_available"


def test_dependencies_are_checked_both_ways(signup):
    owner = signup()
    r = owner.post(f"{API}/modules/child_mod/activate")
    assert r.status_code == 409 and r.json()["error"]["details"] == {"requires": ["base_mod"]}
    assert owner.post(f"{API}/modules/base_mod/activate").status_code == 200
    assert owner.post(f"{API}/modules/child_mod/activate").status_code == 200
    r = owner.post(f"{API}/modules/base_mod/deactivate")
    assert r.status_code == 409 and r.json()["error"]["details"] == {"required_by": ["child_mod"]}
    assert owner.post(f"{API}/modules/child_mod/deactivate").status_code == 200
    assert owner.post(f"{API}/modules/base_mod/deactivate").status_code == 200


def test_plan_limit_is_enforced(signup):
    r = signup().post(f"{API}/modules/big_mod/activate")
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_required"
