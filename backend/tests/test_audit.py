import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.audit import service as audit
from app.audit.models import AuditEvent
from app.core.db import session_scope
from app.core.ids import new_id

A, B = new_id(), new_id()


def write(**kw):
    with session_scope(A) as db:
        audit.record(db, tenant_id=A, actor_id=new_id(), action="branch.create",
                     entity_type="branch", entity_id=new_id(), **kw)


def events(tenant):
    with session_scope(tenant) as db:
        return db.scalars(select(AuditEvent)).all()


def test_event_is_stored_with_secrets_redacted():
    write(after={"name": "Main", "password_hash": "x", "nested": [{"pin": "1234"}]})
    [e] = events(A)
    assert e.action == "branch.create"
    assert e.after == {"name": "Main", "password_hash": "[redacted]", "nested": [{"pin": "[redacted]"}]}


@pytest.mark.parametrize("sql", ["UPDATE audit_events SET action='x'", "DELETE FROM audit_events"])
def test_events_cannot_be_changed(sql):
    write()
    with pytest.raises(ProgrammingError, match="permission denied"):
        with session_scope(A) as db:
            db.execute(text(sql))


def test_rolled_back_change_leaves_no_event():
    with pytest.raises(RuntimeError):
        with session_scope(A) as db:
            audit.record(db, tenant_id=A, actor_id=None, action="x.y", entity_type="x", entity_id=None)
            db.flush()
            raise RuntimeError
    assert events(A) == []


def test_other_tenant_cannot_read():
    write()
    assert events(B) == []
