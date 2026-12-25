from alembic import op

from app.core.rls import enable_rls

revision = "0018"
down_revision = "0017"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute("ALTER TABLE products ADD COLUMN returnable boolean NOT NULL DEFAULT true")
    op.execute("ALTER TABLE warehouses ADD COLUMN purpose text NOT NULL DEFAULT 'sellable'")
    op.execute(f"""
        CREATE TABLE returns ({BASE},
            branch_id uuid NOT NULL, register_id uuid NOT NULL, sale_id uuid NOT NULL,
            sequence integer NOT NULL, number text NOT NULL, cashier_id uuid NOT NULL, approved_by uuid,
            shift_id uuid, total numeric(19,4) NOT NULL CHECK (total >= 0), reason text NOT NULL,
            exchange_sale_id uuid,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, sequence),
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON returns (tenant_id, sale_id)")
    op.execute(f"""
        CREATE TABLE return_lines ({BASE},
            return_id uuid NOT NULL, line integer NOT NULL, product_id uuid NOT NULL, name text NOT NULL,
            quantity numeric(12,3) NOT NULL CHECK (quantity > 0), amount numeric(19,4) NOT NULL,
            disposition text NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, return_id) REFERENCES returns (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON return_lines (tenant_id, return_id)")
    op.execute(f"""
        CREATE TABLE refunds ({BASE},
            branch_id uuid NOT NULL, register_id uuid, shift_id uuid, made_by uuid NOT NULL, method text NOT NULL,
            amount numeric(19,4) NOT NULL CHECK (amount > 0), reference text NOT NULL,
            return_id uuid, document_id uuid, sale_id uuid,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON refunds (tenant_id, sale_id)")
    op.execute("CREATE INDEX ON refunds (tenant_id, shift_id)")
    for table in ("returns", "return_lines", "refunds"):
        enable_rls(op, table, grants="SELECT, INSERT")
