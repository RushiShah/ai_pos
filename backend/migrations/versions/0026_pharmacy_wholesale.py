from alembic import op

from app.core.rls import enable_rls

revision = "0026"
down_revision = "0025"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
ALL = "SELECT, INSERT, UPDATE, DELETE"
TABLES = {
    "product_restrictions": ("product_id uuid NOT NULL, min_age integer NOT NULL, "
                             "prescription_required boolean NOT NULL, UNIQUE (tenant_id, product_id)", ALL),
    "recalls": ("batch_id uuid NOT NULL, reason text NOT NULL, recalled_by uuid NOT NULL, closed_at timestamptz, "
                "UNIQUE (tenant_id, batch_id)", "SELECT, INSERT, UPDATE"),
    "order_minimums": ("product_id uuid NOT NULL, customer_group text, min_quantity numeric(12,3) NOT NULL", ALL),
    "customer_terms": ("customer_id uuid NOT NULL, terms_days integer NOT NULL, UNIQUE (tenant_id, customer_id)",
                       ALL),
    "trade_orders": ("number text NOT NULL, branch_id uuid NOT NULL, customer_id uuid NOT NULL, "
                     "salesperson_id uuid NOT NULL, lines jsonb NOT NULL, status text NOT NULL, note text NOT NULL",
                     "SELECT, INSERT, UPDATE"),
    "delivery_notes": ("order_id uuid NOT NULL, number text NOT NULL, lines jsonb NOT NULL, "
                       "document_id uuid NOT NULL, text text NOT NULL", "SELECT, INSERT"),
}


def upgrade():
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE INDEX ON trade_orders (tenant_id, customer_id)")
    op.execute("CREATE INDEX ON delivery_notes (tenant_id, order_id)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
