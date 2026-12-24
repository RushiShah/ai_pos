"""Platform operator commands: python -m app.tenants.cli suspend|resume <tenant_id>"""
import sys
from uuid import UUID

from app.audit import service as audit
from app.core.db import session_scope
from app.tenants.models import Tenant


def set_status(tenant_id, status: str) -> None:
    tenant_id = UUID(str(tenant_id))
    with session_scope(tenant_id) as db:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None or tenant.status == "closed":
            raise SystemExit("No such open business")
        before, tenant.status = tenant.status, status
        audit.record(db, tenant_id=tenant_id, actor_id=None, action=f"tenant.{status}", entity_type="tenant",
                     entity_id=tenant_id, before={"status": before}, after={"status": status})


if __name__ == "__main__":
    commands = {"suspend": "suspended", "resume": "active"}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    set_status(sys.argv[2], commands[sys.argv[1]])
