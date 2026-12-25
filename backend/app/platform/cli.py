"""Operator accounts and data removal.

python -m app.platform.cli admin <email>        make or reset an operator (password asked for)
python -m app.platform.cli purge <tenant_id>    remove a business closed at least 30 days ago
"""
import getpass
import os
import sys
from datetime import timedelta
from uuid import UUID

from sqlalchemy import create_engine, select, text

from app.auth import passwords
from app.core.db import session_scope
from app.core.model import now
from app.platform.models import Admin, PlatformEvent

KEEP_DAYS = 30


def create_admin(email: str, password: str) -> None:
    if len(password) < 14:
        raise SystemExit("Use at least 14 characters for an operator account")
    email = email.strip().lower()
    with session_scope() as db:
        admin = db.scalar(select(Admin).where(Admin.email == email))
        if admin is None:
            admin = Admin(email=email, password_hash="")
            db.add(admin)
        admin.password_hash, admin.disabled = passwords.hash_password(password), False


def purge(tenant_id: str, days: int = KEEP_DAYS) -> None:
    """Erase every record of a closed business. Runs as the database owner: the app itself may not delete."""
    tenant = UUID(tenant_id)
    owner = create_engine(os.environ.get("OWNER_DATABASE_URL",
                                         "postgresql+psycopg://pos_owner:pos_owner_dev@127.0.0.1:5439/pos"))
    with owner.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
        closed = c.execute(text(
            "SELECT max(a.created_at) FROM tenants t JOIN audit_events a ON a.tenant_id = t.id "
            "WHERE t.id = :t AND t.status = 'closed' AND a.action = 'tenant.close'"), {"t": tenant}).scalar()
        if closed is None or now() - closed < timedelta(days=days):
            raise SystemExit(f"Only a business closed at least {days} days ago can be removed")
        remaining = c.execute(text(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'tenant_id'")).scalars().all()
        # children before parents: keep sweeping until every table will let its rows go
        while remaining:
            blocked = []
            for table in remaining:
                try:
                    with c.begin_nested():
                        c.execute(text(f'DELETE FROM "{table}" WHERE tenant_id = :t'), {"t": tenant})
                except Exception:
                    blocked.append(table)
            if len(blocked) == len(remaining):
                raise SystemExit(f"Could not remove rows from: {', '.join(blocked)}")
            remaining = blocked
        c.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tenant})
    with session_scope() as db:
        db.add(PlatformEvent(admin_id=None, action="tenant.purge", tenant=tenant, detail={}))
    owner.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("admin", "purge"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "admin":
        create_admin(sys.argv[2], os.environ.get("OPERATOR_PASSWORD") or getpass.getpass("Password: "))
    else:
        purge(sys.argv[2])
    print("Done")
