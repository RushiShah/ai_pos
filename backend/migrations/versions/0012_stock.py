from alembic import op

from app.core.rls import enable_rls

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute("""
        CREATE TABLE stock_movements (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id), product_id uuid NOT NULL, warehouse_id uuid NOT NULL,
            kind text NOT NULL, quantity numeric(12,3) NOT NULL CHECK (quantity <> 0), reason text NOT NULL,
            source_type text, source_id uuid, actor_id uuid NOT NULL,
            FOREIGN KEY (tenant_id, product_id) REFERENCES products (tenant_id, id),
            FOREIGN KEY (tenant_id, warehouse_id) REFERENCES warehouses (tenant_id, id)
        )
    """)
    enable_rls(op, "stock_movements", grants="SELECT, INSERT")
    op.execute("CREATE INDEX ON stock_movements (tenant_id, product_id, warehouse_id)")
