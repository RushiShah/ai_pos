from alembic import op

from app.core.rls import enable_rls

revision = "0027"
down_revision = "0026"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
ALL = "SELECT, INSERT, UPDATE, DELETE"
TABLES = {
    "sales_channels": ("name text NOT NULL, kind text NOT NULL, price_group text, active boolean NOT NULL DEFAULT true",
                       "SELECT, INSERT, UPDATE"),
    "online_orders": ("number text NOT NULL, channel_id uuid NOT NULL, branch_id uuid NOT NULL, external_id text, "
                      "body_hash text NOT NULL, fulfilment text NOT NULL, status text NOT NULL, customer_id uuid, "
                      "address text NOT NULL, carrier text NOT NULL DEFAULT '', tracking text NOT NULL DEFAULT '', "
                      "lines jsonb NOT NULL, total numeric(19,4) NOT NULL, document_id uuid, sale_id uuid, "
                      "short boolean NOT NULL, test boolean NOT NULL, refunded boolean NOT NULL DEFAULT false",
                      "SELECT, INSERT, UPDATE"),
    "api_keys": ("name text NOT NULL, prefix text NOT NULL, secret_hash text NOT NULL, scopes text[] NOT NULL, "
                 "sandbox boolean NOT NULL, created_by uuid NOT NULL, revoked_at timestamptz, "
                 "last_used_at timestamptz, calls bigint NOT NULL DEFAULT 0", "SELECT, INSERT, UPDATE"),
    "webhooks": ("url text NOT NULL, events text[] NOT NULL, secret text NOT NULL, active boolean NOT NULL", ALL),
    "webhook_deliveries": ("webhook_id uuid NOT NULL, event text NOT NULL, payload jsonb NOT NULL, "
                           "status text NOT NULL, attempts integer NOT NULL, next_at timestamptz NOT NULL, "
                           "response_code integer, error text NOT NULL", ALL),
    "notifications": ("user_id uuid NOT NULL, kind text NOT NULL, title text NOT NULL, body text NOT NULL, "
                      "link text NOT NULL, read_at timestamptz, dedupe text, UNIQUE (tenant_id, user_id, dedupe)",
                      ALL),
    "notification_preferences": ("user_id uuid NOT NULL, choices jsonb NOT NULL, UNIQUE (tenant_id, user_id)", ALL),
    "message_templates": ("key text NOT NULL, subject text NOT NULL, body text NOT NULL, UNIQUE (tenant_id, key)", ALL),
    "message_log": ("channel text NOT NULL, recipient text NOT NULL, subject text NOT NULL, body text NOT NULL, "
                    "status text NOT NULL, attempts integer NOT NULL, error text NOT NULL", "SELECT, INSERT, UPDATE"),
}


def upgrade():
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE UNIQUE INDEX ON online_orders (tenant_id, channel_id, external_id, test) "
               "WHERE external_id IS NOT NULL")
    op.execute("CREATE INDEX ON webhook_deliveries (tenant_id, status, next_at)")
    op.execute("CREATE INDEX ON notifications (tenant_id, user_id, created_at)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
