from alembic import op

from app.core.rls import enable_rls

revision = "0015"
down_revision = "0014"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute("ALTER TABLE products ADD COLUMN quick_key boolean NOT NULL DEFAULT false")
    op.execute(f"""
        CREATE TABLE cancellations ({BASE},
            branch_id uuid NOT NULL, device_id uuid NOT NULL, cashier_id uuid NOT NULL,
            cancelled_at timestamptz NOT NULL, reason text NOT NULL, total numeric(19,4) NOT NULL,
            lines jsonb NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, cashier_id) REFERENCES users (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE sales_documents ({BASE},
            kind text NOT NULL, sequence integer NOT NULL, number text NOT NULL, branch_id uuid NOT NULL,
            cashier_id uuid NOT NULL, customer_id uuid, status text NOT NULL, lines jsonb NOT NULL,
            total numeric(19,4) NOT NULL, note text NOT NULL, sale_id uuid,
            PRIMARY KEY (tenant_id, id),
            UNIQUE (tenant_id, kind, sequence),
            FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE invoices ({BASE},
            legal_entity_id uuid NOT NULL, sequence integer NOT NULL, number text NOT NULL, sale_id uuid NOT NULL,
            buyer jsonb NOT NULL, text text NOT NULL,
            PRIMARY KEY (tenant_id, id),
            UNIQUE (tenant_id, legal_entity_id, sequence),
            UNIQUE (tenant_id, sale_id),
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id)
        )
    """)
    enable_rls(op, "cancellations", grants="SELECT, INSERT")
    enable_rls(op, "sales_documents", grants="SELECT, INSERT, UPDATE")
    enable_rls(op, "invoices", grants="SELECT, INSERT")
