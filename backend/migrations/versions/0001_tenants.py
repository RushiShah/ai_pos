from alembic import op

from app.core.rls import enable_rls

revision = "0001"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE tenants (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            name text NOT NULL,
            status text NOT NULL CHECK (status IN ('active', 'suspended', 'closed')),
            country char(2) NOT NULL,
            currency char(3) NOT NULL,
            locale text NOT NULL,
            timezone text NOT NULL,
            business_type text NOT NULL,
            plan text NOT NULL,
            profile jsonb NOT NULL DEFAULT '{}',
            branding jsonb NOT NULL DEFAULT '{}'
        )
    """)
    enable_rls(op, "tenants", column="id")
