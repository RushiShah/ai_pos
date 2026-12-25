from alembic import op

from app.core.rls import enable_rls

revision = "0024"
down_revision = "0023"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "dining_tables": ("branch_id uuid NOT NULL, area text NOT NULL, name text NOT NULL, seats integer NOT NULL, "
                      "archived boolean NOT NULL DEFAULT false", "SELECT, INSERT, UPDATE"),
    "modifier_groups": ("name text NOT NULL, min_select integer NOT NULL, max_select integer NOT NULL, "
                        "option_ids uuid[] NOT NULL, product_ids uuid[] NOT NULL", "SELECT, INSERT, DELETE"),
    "kitchen_stations": ("branch_id uuid NOT NULL, name text NOT NULL, category_ids uuid[] NOT NULL",
                         "SELECT, INSERT, DELETE"),
    "tickets": ("branch_id uuid NOT NULL, number text NOT NULL, order_type text NOT NULL, table_id uuid, "
                "server_id uuid NOT NULL, customer_id uuid, customer_name text NOT NULL, phone text NOT NULL, "
                "guests integer NOT NULL, cancelled boolean NOT NULL DEFAULT false, simulated boolean NOT NULL",
                "SELECT, INSERT, UPDATE"),
    "ticket_items": ("ticket_id uuid NOT NULL, product_id uuid NOT NULL, name text NOT NULL, "
                     "quantity numeric(12,3) NOT NULL, unit_price numeric(19,4) NOT NULL, modifiers jsonb NOT NULL, "
                     "parent_item_id uuid, note text NOT NULL, station_id uuid, status text NOT NULL, "
                     "sent_at timestamptz, ready_at timestamptz, reason text NOT NULL DEFAULT '', document_id uuid",
                     "SELECT, INSERT, UPDATE"),
    "reservations": ("branch_id uuid NOT NULL, table_id uuid NOT NULL, name text NOT NULL, phone text NOT NULL, "
                     "covers integer NOT NULL, at timestamptz NOT NULL, ends_at timestamptz NOT NULL, "
                     "status text NOT NULL", "SELECT, INSERT, UPDATE"),
}


def upgrade():
    op.execute("ALTER TABLE sales_documents ADD COLUMN salesperson_id uuid")
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE INDEX ON tickets (tenant_id, branch_id, created_at)")
    op.execute("CREATE INDEX ON ticket_items (tenant_id, ticket_id)")
    op.execute("CREATE INDEX ON ticket_items (tenant_id, status)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE sales_documents DROP COLUMN salesperson_id")
