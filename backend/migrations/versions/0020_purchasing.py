from alembic import op

from app.core.rls import enable_rls

revision = "0020"
down_revision = "0019"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute(f"""
        CREATE TABLE suppliers ({BASE}, name text NOT NULL, contact text NOT NULL, email text NOT NULL,
            phone text NOT NULL, address text NOT NULL, tax_number text NOT NULL, terms_days integer NOT NULL,
            payment_details text NOT NULL, archived_at timestamptz, PRIMARY KEY (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE supplier_products ({BASE}, supplier_id uuid NOT NULL, product_id uuid NOT NULL,
            sku text NOT NULL, price numeric(19,4) NOT NULL, lead_days integer NOT NULL,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, supplier_id, product_id),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE purchase_orders ({BASE}, number text NOT NULL, supplier_id uuid NOT NULL,
            warehouse_id uuid NOT NULL, status text NOT NULL, expected_on date, note text NOT NULL,
            lines jsonb NOT NULL, created_by uuid NOT NULL, approved_by uuid, approved_at timestamptz,
            completed_at timestamptz, PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, number),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE goods_receipts ({BASE}, number text NOT NULL, supplier_id uuid NOT NULL,
            order_id uuid, warehouse_id uuid NOT NULL, lines jsonb NOT NULL, note text NOT NULL,
            received_by uuid NOT NULL, PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, number),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE supplier_invoices ({BASE}, supplier_id uuid NOT NULL, order_id uuid, number text NOT NULL,
            invoice_date date NOT NULL, due_date date NOT NULL, lines jsonb NOT NULL, total numeric(19,4) NOT NULL,
            status text NOT NULL, differences jsonb NOT NULL, approved_by uuid,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, supplier_id, number),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE supplier_payments ({BASE}, supplier_id uuid NOT NULL, amount numeric(19,4) NOT NULL,
            method text NOT NULL, reference text NOT NULL, paid_on date NOT NULL, made_by uuid NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    op.execute(f"""
        CREATE TABLE purchase_returns ({BASE}, number text NOT NULL, supplier_id uuid NOT NULL,
            warehouse_id uuid NOT NULL, lines jsonb NOT NULL, total numeric(19,4) NOT NULL, reason text NOT NULL,
            made_by uuid NOT NULL, PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, number),
            FOREIGN KEY (tenant_id, supplier_id) REFERENCES suppliers (tenant_id, id))
    """)
    for table in ("suppliers", "supplier_products", "purchase_orders", "supplier_invoices"):
        enable_rls(op, table, grants="SELECT, INSERT, UPDATE")
    for table in ("goods_receipts", "supplier_payments", "purchase_returns"):
        enable_rls(op, table, grants="SELECT, INSERT")  # records of what happened
