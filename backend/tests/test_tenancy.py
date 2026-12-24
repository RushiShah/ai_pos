import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import session_scope
from app.core.ids import new_id
from app.core.rls import rls_statements

A, B = new_id(), new_id()


@pytest.fixture(autouse=True)
def notes(owner_engine, db_reset):
    with owner_engine.begin() as c:
        c.execute(text("CREATE TABLE rls_note (id serial PRIMARY KEY, tenant_id uuid NOT NULL, body text)"))
        c.execute(text("GRANT USAGE ON SEQUENCE rls_note_id_seq TO pos_app"))
        for sql in rls_statements("rls_note"):
            c.execute(text(sql))
    with session_scope(B) as db:
        db.execute(text("INSERT INTO rls_note (tenant_id, body) VALUES (:t, 'b secret')"), {"t": B})
    yield
    with owner_engine.begin() as c:
        c.execute(text("DROP TABLE rls_note"))


def count(tenant):
    with session_scope(tenant) as db:
        return db.execute(text("SELECT count(*) FROM rls_note")).scalar_one()


@pytest.mark.parametrize("sql", ["UPDATE rls_note SET body='x'", "DELETE FROM rls_note"])
def test_other_tenant_cannot_change_rows(sql):
    with session_scope(A) as db:
        assert db.execute(text(sql)).rowcount == 0
    assert count(B) == 1


def test_other_tenant_and_no_context_see_nothing():
    assert count(A) == 0
    assert count(None) == 0


def test_cannot_insert_for_another_tenant():
    with pytest.raises(ProgrammingError):
        with session_scope(A) as db:
            db.execute(text("INSERT INTO rls_note (tenant_id, body) VALUES (:t, 'x')"), {"t": B})


def test_pooled_connection_forgets_the_tenant():
    assert count(B) == 1
    assert count(None) == 0


def test_app_role_cannot_bypass_rls():
    with session_scope() as db:
        row = db.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    assert tuple(row) == (False, False)
