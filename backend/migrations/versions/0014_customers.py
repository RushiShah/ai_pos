from alembic import op

from app.core.rls import enable_rls

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute("""
        CREATE TABLE customers (
            id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id),
            name text NOT NULL, phone text, email text, tax_number text, address text, price_group text,
            tax_exempt boolean NOT NULL, archived_at timestamptz,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute("CREATE UNIQUE INDEX ON customers (tenant_id, phone) WHERE phone <> '' AND archived_at IS NULL")
    enable_rls(op, "customers", grants="SELECT, INSERT, UPDATE")
    op.execute("ALTER TABLE sales ADD COLUMN customer_id uuid, "
               "ADD FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id)")
