from alembic import op

from app.core.rls import enable_rls

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("ALTER TABLE identities ADD COLUMN pin_hash text")
    op.execute("""
        CREATE TABLE approvals (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            requester_id uuid NOT NULL,
            action text NOT NULL,
            permission text NOT NULL,
            scope_type text NOT NULL,
            scope_id uuid,
            payload jsonb NOT NULL,
            status text NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'consumed')),
            approver_id uuid,
            decided_at timestamptz,
            expires_at timestamptz NOT NULL,
            CHECK (approver_id IS DISTINCT FROM requester_id),
            FOREIGN KEY (tenant_id, requester_id) REFERENCES users (tenant_id, id)
        )
    """)
    enable_rls(op, "approvals")
