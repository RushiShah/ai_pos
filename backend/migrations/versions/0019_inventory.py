from alembic import op

from app.core.rls import enable_rls

revision = "0019"
down_revision = "0018"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute("ALTER TABLE products ADD COLUMN tracking text NOT NULL DEFAULT 'none'")
    op.execute("ALTER TABLE stock_movements ADD COLUMN unit_cost numeric(19,4), ADD COLUMN batch_id uuid")
    op.execute(f"""
        CREATE TABLE batches ({BASE}, product_id uuid NOT NULL, code text NOT NULL, expiry date,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, product_id, code))
    """)
    op.execute("CREATE INDEX ON stock_movements (tenant_id, batch_id)")
    op.execute(f"""
        CREATE TABLE reorder_rules ({BASE}, product_id uuid NOT NULL, warehouse_id uuid NOT NULL,
            reorder_point numeric(12,3) NOT NULL, reorder_quantity numeric(12,3) NOT NULL,
            safety_stock numeric(12,3) NOT NULL, bin text NOT NULL,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, product_id, warehouse_id))
    """)
    op.execute(f"""
        CREATE TABLE stock_transfers ({BASE}, number text NOT NULL, from_warehouse_id uuid NOT NULL,
            to_warehouse_id uuid NOT NULL, status text NOT NULL, lines jsonb NOT NULL, note text NOT NULL,
            created_by uuid NOT NULL, dispatched_by uuid, received_by uuid,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, number))
    """)
    op.execute(f"""
        CREATE TABLE stock_counts ({BASE}, number text NOT NULL, warehouse_id uuid NOT NULL, status text NOT NULL,
            blind boolean NOT NULL, lines jsonb NOT NULL, created_by uuid NOT NULL, posted_by uuid,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, number))
    """)
    enable_rls(op, "batches", grants="SELECT, INSERT")
    enable_rls(op, "reorder_rules", grants="SELECT, INSERT, UPDATE, DELETE")
    enable_rls(op, "stock_transfers", grants="SELECT, INSERT, UPDATE")
    enable_rls(op, "stock_counts", grants="SELECT, INSERT, UPDATE")
