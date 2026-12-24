from alembic import op

from app.core.rls import enable_rls

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute("ALTER TABLE identities ADD COLUMN till_pin jsonb")
    op.execute("ALTER TABLE devices ADD COLUMN number integer, ADD COLUMN token_hash text")
    op.execute("CREATE INDEX ON devices (tenant_id, token_hash)")
    op.execute("""
        CREATE TABLE sales (
            id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id),
            number text NOT NULL, branch_id uuid NOT NULL, register_id uuid NOT NULL, device_id uuid NOT NULL,
            cashier_id uuid NOT NULL, sold_at timestamptz NOT NULL, currency char(3) NOT NULL,
            total numeric(19,4) NOT NULL, tendered numeric(19,4) NOT NULL, flags text[] NOT NULL,
            payload jsonb NOT NULL, payload_hash text NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
            FOREIGN KEY (tenant_id, cashier_id) REFERENCES users (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON sales (tenant_id, sold_at DESC)")
    op.execute("""
        CREATE TABLE sale_lines (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL,
            sale_id uuid NOT NULL, product_id uuid NOT NULL, name text NOT NULL, sku text,
            quantity numeric(12,3) NOT NULL, unit_price numeric(19,4) NOT NULL, discount numeric(19,4) NOT NULL,
            components jsonb NOT NULL,
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id),
            FOREIGN KEY (tenant_id, product_id) REFERENCES products (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE sale_notes (
            id uuid PRIMARY KEY, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL,
            sale_id uuid NOT NULL, kind text NOT NULL, actor_id uuid, detail jsonb NOT NULL,
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id)
        )
    """)
    for table in ("sales", "sale_lines", "sale_notes"):
        enable_rls(op, table, grants="SELECT, INSERT")
