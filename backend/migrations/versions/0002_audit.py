from alembic import op

from app.core.rls import enable_rls

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("""
        CREATE TABLE audit_events (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL,
            actor_id uuid,
            action text NOT NULL,
            entity_type text NOT NULL,
            entity_id uuid,
            before jsonb,
            after jsonb,
            ip text
        )
    """)
    op.execute("CREATE INDEX ON audit_events (tenant_id, id DESC)")
    op.execute("CREATE INDEX ON audit_events (tenant_id, entity_type, entity_id)")
    enable_rls(op, "audit_events", grants="SELECT, INSERT")
