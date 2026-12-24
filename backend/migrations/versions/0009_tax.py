from alembic import op

from app.core.rls import enable_rls

revision = "0009"
down_revision = "0008"


def upgrade():
    op.execute("""
        CREATE TABLE tax_categories (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id), name text NOT NULL,
            UNIQUE (tenant_id, name), UNIQUE (tenant_id, id)
        )
    """)
    enable_rls(op, "tax_categories")
    op.execute("""
        CREATE TABLE tax_rate_sets (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id), category_id uuid NOT NULL,
            effective_from date NOT NULL, components jsonb NOT NULL,
            UNIQUE (tenant_id, category_id, effective_from),
            FOREIGN KEY (tenant_id, category_id) REFERENCES tax_categories (tenant_id, id)
        )
    """)
    enable_rls(op, "tax_rate_sets", grants="SELECT, INSERT")
