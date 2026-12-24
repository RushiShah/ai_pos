from alembic import op

from app.core.rls import enable_rls

revision = "0007"
down_revision = "0006"


def upgrade():
    op.execute("""
        CREATE TABLE setting_values (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            key text NOT NULL, scope_type text NOT NULL, scope_id uuid, value jsonb NOT NULL,
            UNIQUE NULLS NOT DISTINCT (tenant_id, key, scope_type, scope_id)
        )
    """)
    enable_rls(op, "setting_values")
    op.execute("""
        CREATE TABLE module_activations (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            module_key text NOT NULL, active boolean NOT NULL,
            UNIQUE (tenant_id, module_key)
        )
    """)
    enable_rls(op, "module_activations")
