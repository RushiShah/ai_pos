from alembic import op

from app.core.rls import enable_rls

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("""
        CREATE TABLE price_lists (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id), name text NOT NULL, branch_id uuid,
            customer_group text, starts_at timestamptz, ends_at timestamptz,
            UNIQUE (tenant_id, id), UNIQUE (tenant_id, name),
            FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id)
        )
    """)
    enable_rls(op, "price_lists")
    op.execute("""
        CREATE TABLE price_entries (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id), list_id uuid NOT NULL, product_id uuid NOT NULL,
            min_quantity numeric(12,3) NOT NULL, price numeric(19,4) NOT NULL CHECK (price >= 0),
            UNIQUE (tenant_id, list_id, product_id, min_quantity),
            FOREIGN KEY (tenant_id, list_id) REFERENCES price_lists (tenant_id, id),
            FOREIGN KEY (tenant_id, product_id) REFERENCES products (tenant_id, id)
        )
    """)
    enable_rls(op, "price_entries")
    op.execute("CREATE INDEX ON price_entries (tenant_id, product_id)")
