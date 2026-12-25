from alembic import op

from app.core.rls import enable_rls

revision = "0029"
down_revision = "0028"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TENANT_TABLES = {
    "subscriptions": ("plan text NOT NULL, cycle text NOT NULL, status text NOT NULL, period_start date NOT NULL, "
                      "period_end date NOT NULL, cancel boolean NOT NULL, payment_reference text NOT NULL, "
                      "UNIQUE (tenant_id)", "SELECT, INSERT, UPDATE"),
    "subscription_invoices": ("number text NOT NULL, plan text NOT NULL, cycle text NOT NULL, "
                              "amount numeric(19,4) NOT NULL, currency text NOT NULL, status text NOT NULL, "
                              "period_start date NOT NULL, period_end date NOT NULL", "SELECT, INSERT"),
    "support_grants": ("granted_by uuid NOT NULL, reason text NOT NULL, expires_at timestamptz NOT NULL, "
                       "revoked_at timestamptz", "SELECT, INSERT, UPDATE"),
}
# belong to the platform operator, not to any one business
PLATFORM_TABLES = [
    "CREATE TABLE platform_admins (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, email text NOT NULL UNIQUE, "
    "password_hash text NOT NULL, disabled boolean NOT NULL)",
    "CREATE TABLE platform_sessions (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, "
    "admin_id uuid NOT NULL REFERENCES platform_admins(id) ON DELETE CASCADE, token_hash text NOT NULL UNIQUE, "
    "csrf_token text NOT NULL, expires_at timestamptz NOT NULL)",
    "CREATE TABLE platform_audit (id uuid PRIMARY KEY, created_at timestamptz NOT NULL, admin_id uuid, "
    "action text NOT NULL, tenant uuid, detail jsonb NOT NULL)",
    "CREATE TABLE plan_overrides (key text PRIMARY KEY, data jsonb NOT NULL)",
    "CREATE TABLE feature_flags (key text PRIMARY KEY, enabled boolean NOT NULL)",
]


def upgrade():
    for table, (columns, grants) in TENANT_TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("ALTER TABLE products ADD COLUMN image_bytes integer NOT NULL DEFAULT 0")
    for statement in PLATFORM_TABLES:
        op.execute(statement)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON platform_admins, platform_sessions, plan_overrides, "
               "feature_flags TO pos_app")
    op.execute("GRANT SELECT, INSERT ON platform_audit TO pos_app")


def downgrade():
    for table in [*TENANT_TABLES, "platform_sessions", "platform_admins", "platform_audit", "plan_overrides",
                  "feature_flags"]:
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE products DROP COLUMN image_bytes")
